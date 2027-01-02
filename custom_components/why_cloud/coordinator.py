"""Connection manager and data coordinator for Why Cloud."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from datetime import timedelta
from typing import Any

from homeassistant.components.bluetooth import (
    BluetoothCallbackMatcher,
    BluetoothChange,
    BluetoothScanningMode,
    BluetoothServiceInfoBleak,
    async_register_callback,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo
from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailed,
)

from .client import WhyCloudSession
from .const import DEFAULT_NAME, DOMAIN, MANUFACTURER, MODEL

_LOGGER = logging.getLogger(__name__)

# The official app keeps the GATT connection open while Android Auto is active.
# Do not send extra keepalive pings: refresh system info every 5 minutes and
# reconnect promptly after a disconnection or when advertisements are seen.
RECONNECT_INTERVAL = timedelta(seconds=3)
SYSTEM_INFO_INTERVAL = 300.0  # seconds


def build_device_info(coordinator: "WhyCloudCoordinator") -> DeviceInfo:
    """Build device information for all entities of a remote."""
    return DeviceInfo(
        identifiers={(DOMAIN, coordinator.entry.entry_id)},
        connections={(CONNECTION_BLUETOOTH, coordinator.address)},
        name=coordinator.entry.title or DEFAULT_NAME,
        manufacturer=MANUFACTURER,
        model=MODEL,
    )


class WhyCloudCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Keep a persistent BLE connection to the remote and keep it alive."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        address: str,
        key: bytes,
        device_name: str,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_{entry.entry_id}",
            update_interval=None,
        )
        self.entry = entry
        self.address = address
        self.key = key
        self.device_name = device_name
        self._lock = asyncio.Lock()
        self._shutdown = False
        self._session: WhyCloudSession | None = None
        self._connection_task: asyncio.Task[Any] | None = None
        self._cancel_bt_callback: Callable[[], None] | None = None
        self._wake_event = asyncio.Event()
        self._reconnect_not_before = 0.0
        self._last_system_info: float | None = None
        self._reachable = False

    @property
    def reachable(self) -> bool:
        """Return True if the remote is currently connected."""
        return self._reachable

    async def async_start(self) -> None:
        """Register for advertisements and start the background connection."""
        self._cancel_bt_callback = async_register_callback(
            self.hass,
            self._handle_bluetooth_event,
            BluetoothCallbackMatcher(address=self.address, connectable=True),
            BluetoothScanningMode.PASSIVE,
        )
        # Long-running loop: must be a background task so it does not block
        # Home Assistant startup (async_block_till_done waits for normal tasks).
        self._connection_task = self.hass.async_create_background_task(
            self._async_connection_loop(),
            f"{DOMAIN}_{self.entry.entry_id}_connection",
        )

    async def async_shutdown(self) -> None:
        """Close the session and stop background work."""
        self._shutdown = True
        if self._cancel_bt_callback is not None:
            self._cancel_bt_callback()
            self._cancel_bt_callback = None
        task = self._connection_task
        self._connection_task = None
        if task is not None:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            except Exception:  # noqa: BLE001
                _LOGGER.debug(
                    "Error stopping connection task for %s",
                    self.address,
                    exc_info=True,
                )
        self._wake_event.set()
        async with self._lock:
            await self._drop_session_locked()
        if hasattr(super(), "async_shutdown"):
            await super().async_shutdown()

    def _handle_disconnect(self) -> None:
        if self._shutdown:
            return
        _LOGGER.debug("Disconnected from %s", self.address)
        self._reachable = False
        self._last_system_info = None
        self.async_update_listeners()
        self._reconnect_not_before = 0.0
        self._wake_event.set()

    @callback
    def _handle_bluetooth_event(
        self,
        service_info: BluetoothServiceInfoBleak,
        change: BluetoothChange,
    ) -> None:
        """Try to reconnect as soon as the remote advertises again."""
        if self._shutdown:
            return
        if self._session is not None and self._session.is_connected():
            return
        if asyncio.get_running_loop().time() < self._reconnect_not_before:
            return
        self._wake_event.set()

    async def _drop_session_locked(self) -> None:
        session = self._session
        self._session = None
        if session is not None:
            await session.disconnect()

    async def _ensure_connected_locked(self) -> WhyCloudSession:
        session = self._session
        if session is not None and session.is_connected():
            return session
        await self._drop_session_locked()
        session = WhyCloudSession(
            self.hass,
            self.address,
            self.device_name,
            disconnected_callback=self._handle_disconnect,
        )
        try:
            await session.connect()
        except BaseException:
            await session.disconnect()
            raise
        self._session = session
        return session

    async def _async_connection_loop(self) -> None:
        """Keep the BLE link open and reconnect if needed."""
        loop = asyncio.get_running_loop()
        while not self._shutdown:
            # Clear before working, so disconnection events arriving during
            # the operation are not lost and wake the next wait immediately.
            self._wake_event.clear()
            info: dict[str, Any] | None = None
            ok = False
            try:
                async with self._lock:
                    if self._shutdown:
                        return
                    session = await self._ensure_connected_locked()
                    now = loop.time()
                    if (
                        self._last_system_info is None
                        or now - self._last_system_info >= SYSTEM_INFO_INTERVAL
                    ):
                        info = await session.read_system_info(self.key)
                        self._last_system_info = now
                    self._reachable = True
                    ok = True
            except asyncio.CancelledError:
                raise
            except Exception as err:  # noqa: BLE001 - BLE / protocol errors
                _LOGGER.debug(
                    "Connection to %s failed: %s", self.address, err
                )
                async with self._lock:
                    await self._drop_session_locked()
                self._reachable = False
                self._last_system_info = None
                self.async_update_listeners()

            if ok:
                self._reconnect_not_before = 0.0
                if info is not None:
                    self.async_set_updated_data(info)
                else:
                    self.async_update_listeners()
                elapsed = loop.time() - (
                    self._last_system_info or loop.time()
                )
                wait = max(1.0, SYSTEM_INFO_INTERVAL - elapsed)
            else:
                wait = RECONNECT_INTERVAL.total_seconds()
                self._reconnect_not_before = loop.time() + wait

            if self._shutdown:
                return
            try:
                await asyncio.wait_for(self._wake_event.wait(), wait)
            except asyncio.TimeoutError:
                pass

    async def _async_update_data(self) -> dict[str, Any]:
        """Refresh full system information on the persistent connection."""
        async with self._lock:
            try:
                session = await self._ensure_connected_locked()
                info = await session.read_system_info(self.key)
            except Exception as err:
                self._reachable = False
                self._last_system_info = None
                await self._drop_session_locked()
                self._wake_event.set()
                raise UpdateFailed(
                    f"Unable to read data from {self.address}: {err}"
                ) from err
            self._reachable = True
            self._last_system_info = asyncio.get_running_loop().time()
            return info

    async def _safe_read_system_info(
        self, session: WhyCloudSession
    ) -> dict[str, Any] | None:
        try:
            return await session.read_system_info(self.key)
        except Exception:  # noqa: BLE001
            _LOGGER.debug(
                "Unable to refresh system info from %s",
                self.address,
                exc_info=True,
            )
            return None

    async def async_press(self, action: int) -> None:
        """Press an action, reusing the persistent connection."""
        info: dict[str, Any] | None = None
        async with self._lock:
            if self._shutdown:
                raise UpdateFailed("Integration is unloading")

            try:
                session = await self._ensure_connected_locked()
                await session.press_action(self.key, action)
                self._reachable = True
                info = await self._safe_read_system_info(session)
                if info is not None:
                    self._last_system_info = asyncio.get_running_loop().time()
            except Exception:
                self._reachable = False
                self._last_system_info = None
                await self._drop_session_locked()
                self._reconnect_not_before = 0.0
                self._wake_event.set()
                self.async_update_listeners()
                raise

        if info is not None:
            self.async_set_updated_data(info)
        else:
            self.async_update_listeners()
