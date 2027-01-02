"""Bluetooth transport for the Why Cloud integration."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from homeassistant.core import HomeAssistant, callback

if TYPE_CHECKING:
    from bleak import BleakClient

from .const import (
    ADVERTISEMENT_WAIT_TIMEOUT,
    CONNECT_ATTEMPTS,
    CONNECT_ATTEMPT_TIMEOUT,
    CONNECT_RETRY_DELAY,
    CONNECT_TOTAL_TIMEOUT,
    NOTIFY_CHAR_UUID,
    RESPONSE_TIMEOUT,
    WRITE_CHAR_UUID,
)
from .protocol import (
    CMD_PING,
    CMD_PRESS_ACTION,
    RAW_COMMAND_ID,
    REQUEST_ID,
    REQUEST_ID_SYSTEM_INFO,
    DeviceError,
    FrameAssembler,
    InvalidKeyError,
    InvalidPinError,
    ProtocolError,
    encode_frames,
    encode_raw_get_key,
    encode_system_info,
    encrypt_command,
    parse_encrypted_response,
    parse_raw_key_response,
    parse_system_info,
)

_LOGGER = logging.getLogger(__name__)


class WhyCloudError(Exception):
    """Base error raised by this integration."""


class DeviceNotFoundError(WhyCloudError):
    """The remote has not been seen by Home Assistant Bluetooth."""


class CannotConnectError(WhyCloudError):
    """Unable to connect or talk to the remote."""


class WhyCloudSession:
    """A BLE connection to a Why Cloud remote, usable as a context manager."""

    def __init__(
        self,
        hass: HomeAssistant,
        address: str,
        name: str,
        disconnected_callback: Callable[[], None] | None = None,
    ) -> None:
        self._hass = hass
        self._address = address
        self._name = name
        self._disconnected_callback = disconnected_callback
        self._client: BleakClient | None = None
        self._assembler = FrameAssembler()
        self._responses: asyncio.Queue[bytes] = asyncio.Queue()

    def is_connected(self) -> bool:
        """Return True if the BLE link is currently up."""
        return self._client is not None and self._client.is_connected

    async def _async_find_device(
        self, *, wait_for_fresh: bool = False
    ) -> Any | None:
        """Return the latest connectable BLEDevice for the remote.

        Wait up to ADVERTISEMENT_WAIT_TIMEOUT for an advertisement when the
        device is not cached yet, or when retrying after a failed attempt.
        """
        from homeassistant.components.bluetooth import (
            BluetoothCallbackMatcher,
            BluetoothScanningMode,
            async_ble_device_from_address,
            async_register_callback,
        )

        device = async_ble_device_from_address(
            self._hass, self._address, connectable=True
        )
        if device is not None and not wait_for_fresh:
            return device

        loop = asyncio.get_running_loop()
        future: asyncio.Future[None] = loop.create_future()
        registering = True

        @callback
        def _on_advertisement(_service_info: object, _change: object) -> None:
            # Home Assistant replays the cached advertisement synchronously
            # when a callback is registered: ignore it and wait for a new one.
            if registering:
                return
            if not future.done():
                future.set_result(None)

        cancel = async_register_callback(
            self._hass,
            _on_advertisement,
            BluetoothCallbackMatcher(address=self._address, connectable=True),
            BluetoothScanningMode.PASSIVE,
        )
        registering = False
        received = False
        try:
            await asyncio.wait_for(future, ADVERTISEMENT_WAIT_TIMEOUT)
            received = True
        except TimeoutError:
            pass
        finally:
            cancel()

        if not received:
            # Do not fall back to a possibly stale cached device: the remote
            # may be asleep and a connection attempt would just time out.
            return None
        return (
            async_ble_device_from_address(
                self._hass, self._address, connectable=True
            )
            or device
        )

    async def connect(self) -> None:
        """Open the GATT connection and subscribe to indications."""
        from bleak_retry_connector import (
            BleakClientWithServiceCache,
            establish_connection,
        )

        if self.is_connected():
            return

        loop = asyncio.get_running_loop()
        deadline = loop.time() + CONNECT_TOTAL_TIMEOUT
        last_error: Exception | None = None

        for attempt in range(CONNECT_ATTEMPTS):
            if attempt > 0:
                remaining = deadline - loop.time()
                if remaining <= 0:
                    break
                await asyncio.sleep(min(CONNECT_RETRY_DELAY, remaining))

            ble_device = await self._async_find_device(
                wait_for_fresh=attempt > 0
            )
            if ble_device is None:
                last_error = DeviceNotFoundError(
                    f"Device {self._address} not found in Bluetooth cache"
                )
                continue

            remaining = deadline - loop.time()
            if remaining <= 0:
                break

            def _on_disconnect(_client: object) -> None:
                _LOGGER.debug("Disconnected from %s", self._address)
                if self._disconnected_callback is not None:
                    self._disconnected_callback()

            try:
                client = await asyncio.wait_for(
                    establish_connection(
                        BleakClientWithServiceCache,
                        ble_device,
                        self._name or self._address,
                        disconnected_callback=_on_disconnect,
                        max_attempts=1,
                    ),
                    timeout=min(CONNECT_ATTEMPT_TIMEOUT, remaining),
                )
            except Exception as err:  # noqa: BLE001 - bleak / retry errors
                last_error = err
                _LOGGER.debug(
                    "Connection attempt %s/%s to %s failed: %s",
                    attempt + 1,
                    CONNECT_ATTEMPTS,
                    self._address,
                    err,
                )
                continue
            _LOGGER.debug(
                "Connected to %s on attempt %s/%s",
                self._address,
                attempt + 1,
                CONNECT_ATTEMPTS,
            )

            self._client = client
            self._assembler = FrameAssembler()
            try:
                await asyncio.wait_for(
                    client.start_notify(
                        NOTIFY_CHAR_UUID, self._handle_notification
                    ),
                    timeout=min(
                        CONNECT_ATTEMPT_TIMEOUT,
                        max(deadline - loop.time(), 0.1),
                    ),
                )
            except Exception as err:  # noqa: BLE001
                await self.disconnect()
                last_error = err
                _LOGGER.debug(
                    "Unable to enable notifications on %s (attempt %s/%s): %s",
                    self._address,
                    attempt + 1,
                    CONNECT_ATTEMPTS,
                    err,
                )
                continue
            return

        if isinstance(last_error, DeviceNotFoundError):
            raise last_error
        if last_error is None:
            last_error = CannotConnectError("Connection timed out")
        raise CannotConnectError(f"Connection failed: {last_error}") from last_error

    async def disconnect(self) -> None:
        """Close the GATT connection."""
        client = self._client
        self._client = None
        if client is not None:
            try:
                await client.disconnect()
            except Exception:  # noqa: BLE001 - best effort cleanup
                _LOGGER.debug("Error while disconnecting", exc_info=True)

    async def __aenter__(self) -> WhyCloudSession:
        await self.connect()
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.disconnect()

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

    async def request_encrypted(
        self,
        key: bytes,
        plaintext: bytes,
        request_id: int = REQUEST_ID,
    ) -> bytes:
        """Send an encrypted command and return its data (status checked)."""
        payload = encrypt_command(key, plaintext, request_id=request_id)
        response = await self._request(payload, payload[0])
        status, data = parse_encrypted_response(
            key, response, request_id=request_id
        )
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

    async def ping(self, key: bytes) -> None:
        """Send a lightweight keepalive command."""
        await self.request_encrypted(key, bytes([CMD_PING]))

    async def read_system_info(self, key: bytes) -> dict[str, object]:
        """Read battery, firmware, serial and other system information."""
        payload = encode_system_info(key)
        response = await self._request(payload, payload[0])
        status, data = parse_encrypted_response(
            key, response, request_id=REQUEST_ID_SYSTEM_INFO
        )
        if status != 0:
            raise DeviceError(status)
        _LOGGER.debug("System info from %s: %s", self._address, data.hex())
        return parse_system_info(data)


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
