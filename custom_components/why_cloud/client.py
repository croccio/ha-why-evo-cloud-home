"""Bluetooth transport for the Why Cloud integration."""

from __future__ import annotations

import asyncio
import logging

from typing import TYPE_CHECKING

from homeassistant.core import HomeAssistant

if TYPE_CHECKING:
    from bleak import BleakClient

from .const import (
    CONNECT_TIMEOUT,
    NOTIFY_CHAR_UUID,
    RESPONSE_TIMEOUT,
    WRITE_CHAR_UUID,
)
from .protocol import (
    CMD_PING,
    CMD_PRESS_ACTION,
    RAW_COMMAND_ID,
    DeviceError,
    FrameAssembler,
    InvalidKeyError,
    InvalidPinError,
    ProtocolError,
    encode_frames,
    encode_raw_get_key,
    encrypt_command,
    parse_encrypted_response,
    parse_raw_key_response,
)

_LOGGER = logging.getLogger(__name__)


class WhyCloudError(Exception):
    """Base error raised by this integration."""


class DeviceNotFoundError(WhyCloudError):
    """The remote has not been seen by Home Assistant Bluetooth."""


class CannotConnectError(WhyCloudError):
    """Unable to connect or talk to the remote."""


class WhyCloudSession:
    """An ephemeral BLE connection to a Why Cloud remote."""

    def __init__(self, hass: HomeAssistant, address: str, name: str) -> None:
        self._hass = hass
        self._address = address
        self._name = name
        self._client: BleakClient | None = None
        self._assembler = FrameAssembler()
        self._responses: asyncio.Queue[bytes] = asyncio.Queue()

    async def __aenter__(self) -> WhyCloudSession:
        from bleak import BleakClient, BleakError
        from bleak_retry_connector import establish_connection
        from homeassistant.components.bluetooth import async_ble_device_from_address

        ble_device = async_ble_device_from_address(
            self._hass, self._address, connectable=True
        )
        if ble_device is None:
            raise DeviceNotFoundError(
                f"Device {self._address} not found in Bluetooth cache"
            )

        try:
            client = await asyncio.wait_for(
                establish_connection(
                    BleakClient,
                    ble_device,
                    self._name or self._address,
                    max_attempts=2,
                ),
                timeout=CONNECT_TIMEOUT,
            )
        except (BleakError, TimeoutError, OSError) as err:
            raise CannotConnectError(f"Connection failed: {err}") from err
        except Exception as err:  # noqa: BLE001 - bleak_retry_connector errors
            raise CannotConnectError(f"Connection failed: {err}") from err

        self._client = client
        try:
            await client.start_notify(NOTIFY_CHAR_UUID, self._handle_notification)
        except Exception as err:  # noqa: BLE001
            await self._disconnect()
            raise CannotConnectError(
                f"Unable to enable notifications: {err}"
            ) from err

        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self._disconnect()

    async def _disconnect(self) -> None:
        client = self._client
        self._client = None
        if client is not None:
            try:
                await client.disconnect()
            except Exception:  # noqa: BLE001 - best effort cleanup
                _LOGGER.debug("Error while disconnecting", exc_info=True)

    def _handle_notification(self, sender, data: bytearray) -> None:
        try:
            payloads = self._assembler.feed(bytes(data))
        except Exception:  # noqa: BLE001
            _LOGGER.debug("Unable to parse notification %s", data.hex())
            return
        for payload in payloads:
            self._responses.put_nowait(payload)

    def _drain_responses(self) -> None:
        while True:
            try:
                self._responses.get_nowait()
            except asyncio.QueueEmpty:
                return

    async def _write_payload(self, payload: bytes) -> None:
        if self._client is None:
            raise CannotConnectError("Not connected")
        try:
            for frame in encode_frames(payload):
                await self._client.write_gatt_char(
                    WRITE_CHAR_UUID, frame, response=True
                )
        except Exception as err:  # noqa: BLE001
            raise CannotConnectError(f"Write failed: {err}") from err

    async def _request(
        self, payload: bytes, first_byte: int, timeout: float = RESPONSE_TIMEOUT
    ) -> bytes:
        self._drain_responses()
        await self._write_payload(payload)

        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout

        while True:
            remaining = deadline - loop.time()
            if remaining <= 0:
                raise ProtocolError("Timed out waiting for response")
            try:
                response = await asyncio.wait_for(
                    self._responses.get(), timeout=remaining
                )
            except TimeoutError as err:
                raise ProtocolError("Timed out waiting for response") from err
            if not response:
                continue
            if response[0] != first_byte:
                # Ignore unrelated notifications (e.g. physical button events).
                continue
            return response

    async def request_raw(self, payload: bytes) -> bytes:
        """Send a raw (unencrypted) 0x90 command and return its payload."""
        return await self._request(payload, RAW_COMMAND_ID)

    async def request_encrypted(self, key: bytes, plaintext: bytes) -> bytes:
        """Send an encrypted command and return its data (status checked)."""
        payload = encrypt_command(key, plaintext)
        response = await self._request(payload, payload[0])
        status, data = parse_encrypted_response(key, response)
        if status != 0:
            raise DeviceError(status)
        return data

    async def fetch_key(self, pin: str) -> bytes:
        """Ask the remote for its AES key using the PIN."""
        response = await self.request_raw(encode_raw_get_key(pin))
        key = parse_raw_key_response(response)
        # Verify the returned key with a harmless encrypted ping.
        await self.request_encrypted(key, bytes([CMD_PING]))
        return key

    async def press_action(self, key: bytes, action: int) -> None:
        """Press action 0..3 on the remote."""
        await self.request_encrypted(key, bytes([CMD_PRESS_ACTION, action]))


async def async_fetch_key_with_pin(
    hass: HomeAssistant, address: str, name: str, pin: str
) -> bytes:
    """Connect to the remote and retrieve its AES key using the PIN."""
    async with WhyCloudSession(hass, address, name) as session:
        return await session.fetch_key(pin)


async def async_validate_key(
    hass: HomeAssistant, address: str, name: str, key: bytes
) -> None:
    """Validate an AES key by sending a harmless encrypted ping."""
    async with WhyCloudSession(hass, address, name) as session:
        await session.request_encrypted(key, bytes([CMD_PING]))


async def async_press_action(
    hass: HomeAssistant, address: str, name: str, key: bytes, action: int
) -> None:
    """Press one action on the remote."""
    async with WhyCloudSession(hass, address, name) as session:
        await session.press_action(key, action)


__all__ = [
    "CannotConnectError",
    "DeviceNotFoundError",
    "InvalidKeyError",
    "InvalidPinError",
    "ProtocolError",
    "WhyCloudError",
    "async_fetch_key_with_pin",
    "async_press_action",
    "async_validate_key",
]
