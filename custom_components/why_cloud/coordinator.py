"""Connection manager and data coordinator for Why Cloud."""

from __future__ import annotations

import asyncio
import logging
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

ALWAYS_CONNECTED_INTERVAL = timedelta(seconds=10)
RECONNECT_BACKOFF_INTERVAL = timedelta(seconds=60)
SYSTEM_INFO_INTERVAL = 300.0
EPHEMERAL_POLL_INTERVAL = timedelta(hours=6)
RECONNECT_DELAY = 3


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
    """Keep the optional always-on connection and poll battery/status."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        address: str,
        key: bytes,
        device_name: str,
        always_connected: bool,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_{entry.entry_id}",
            update_interval=(
                ALWAYS_CONNECTED_INTERVAL
                if always_connected
                else EPHEMERAL_POLL_INTERVAL
            ),
        )
        self.entry = entry
        self.address = address
        self.key = key
        self.device_name = device_name
        self.always_connected = always_connected
        self._lock = asyncio.Lock()
        self._session: WhyCloudSession | None = None
        self._shutdown = False
        self._startup_task: asyncio.Task[Any] | None = None
        self._refresh_scheduled = False
        self._last_system_info: float | None = None
        self._cancel_bt_callback = None

    @property
    def connected(self) -> bool:
        """Return True if a BLE connection is currently open."""
        return (
            not self._shutdown
            and self._session is not None
            and self._session.is_connected()
        )

    async def async_start(self) -> None:
        """Kick off the initial refresh without blocking setup."""
        if self.always_connected:
            self._cancel_bt_callback = async_register_callback(
                self.hass,
                self._handle_bluetooth_event,
                BluetoothCallbackMatcher(address=self.address),
                BluetoothScanningMode.PASSIVE,
            )
        self._startup_task = self.hass.async_create_task(
            self._async_initial_refresh()
        )

    async def _async_initial_refresh(self) -> None:
        try:
            await self.async_refresh()
        except Exception:  # noqa: BLE001
            _LOGGER.debug(
                "Initial refresh for %s failed", self.address, exc_info=True
            )

    async def async_shutdown(self) -> None:
        """Close the session and stop background work."""
        self._shutdown = True
        if self._cancel_bt_callback is not None:
            self._cancel_bt_callback()
            self._cancel_bt_callback = None
        if self._startup_task is not None:
            self._startup_task.cancel()
            self._startup_task = None
        async with self._lock:
            await self._drop_session()
        if hasattr(super(), "async_shutdown"):
            await super().async_shutdown()

    async def _drop_session(self) -> None:
        session = self._session
        self._session = None
        if session is not None:
            await session.disconnect()

    def _handle_disconnect(self) -> None:
        if self._shutdown:
            return
        self.async_update_listeners()
        if self.always_connected:
            self._schedule_reconnect(RECONNECT_DELAY)

    @callback
    def _handle_bluetooth_event(
        self, service_info: BluetoothServiceInfoBleak, change: BluetoothChange
    ) -> None:
        """Reconnect promptly as soon as the remote advertises again."""
        if self._shutdown or not self.always_connected or self.connected:
            return
        self._schedule_reconnect(1)

    def _schedule_reconnect(self, delay: float) -> None:
        if self._shutdown or not self.always_connected or self._refresh_scheduled:
            return
        self._refresh_scheduled = True
        self.hass.async_create_task(self._async_delayed_reconnect(delay))

    async def _async_delayed_reconnect(self, delay: float) -> None:
        try:
            await asyncio.sleep(delay)
            if not self._shutdown and not self.connected:
                await self.async_request_refresh()
        finally:
            self._refresh_scheduled = False

    async def _ensure_connected(self) -> WhyCloudSession:
        """Return the persistent session, opening it if needed."""
        session = self._session
        if session is not None and session.is_connected():
            return session
        await self._drop_session()
        session = WhyCloudSession(
            self.hass,
            self.address,
            self.device_name,
            disconnected_callback=self._handle_disconnect,
        )
        await session.connect()
        self._session = session
        return session

    async def _async_update_data(self) -> dict[str, Any]:
        async with self._lock:
            try:
                if self.always_connected:
                    session = await self._ensure_connected()
                    loop = asyncio.get_running_loop()
                    now = loop.time()
                    if (
                        self.data is None
                        or self._last_system_info is None
                        or now - self._last_system_info >= SYSTEM_INFO_INTERVAL
                    ):
                        info = await session.read_system_info(self.key)
                        self._last_system_info = now
                    else:
                        # Keep the idle link alive between full system-info reads.
                        await session.ping(self.key)
                        info = dict(self.data)
                    self.update_interval = ALWAYS_CONNECTED_INTERVAL
                    return info

                async with WhyCloudSession(
                    self.hass, self.address, self.device_name
                ) as session:
                    return await session.read_system_info(self.key)
            except Exception as err:
                if self.always_connected:
                    await self._drop_session()
                    self.update_interval = RECONNECT_BACKOFF_INTERVAL
                raise UpdateFailed(
                    f"Unable to read data from {self.address}: {err}"
                ) from err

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
        """Press an action, reusing the persistent connection if enabled."""
        info: dict[str, Any] | None = None
        async with self._lock:
            if self._shutdown:
                raise UpdateFailed("Integration is unloading")

            if self.always_connected:
                try:
                    session = await self._ensure_connected()
                    await session.press_action(self.key, action)
                    info = await self._safe_read_system_info(session)
                except Exception:
                    await self._drop_session()
                    raise
            else:
                async with WhyCloudSession(
                    self.hass, self.address, self.device_name
                ) as session:
                    await session.press_action(self.key, action)
                    info = await self._safe_read_system_info(session)

        if info is not None:
            if self.always_connected:
                self.update_interval = ALWAYS_CONNECTED_INTERVAL
            self.async_set_updated_data(info)
        else:
            # Still notify connectivity listeners after an ephemeral press.
            self.async_update_listeners()
