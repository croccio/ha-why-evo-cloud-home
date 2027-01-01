"""Connection manager and data coordinator for Why Cloud."""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo
from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailed,
)

from .client import WhyCloudSession
from .const import DEFAULT_NAME, DOMAIN, MANUFACTURER, MODEL

_LOGGER = logging.getLogger(__name__)

# Like the official app, connections are opened on demand and closed after use.
EPHEMERAL_POLL_INTERVAL = timedelta(hours=6)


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
    """Open a BLE connection when needed and poll battery/status."""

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
            update_interval=EPHEMERAL_POLL_INTERVAL,
        )
        self.entry = entry
        self.address = address
        self.key = key
        self.device_name = device_name
        self._lock = asyncio.Lock()
        self._shutdown = False
        self._startup_task: asyncio.Task[Any] | None = None
        self._reachable = False

    @property
    def reachable(self) -> bool:
        """Return True if the remote answered the last connection attempt."""
        return self._reachable

    async def async_start(self) -> None:
        """Kick off the initial refresh without blocking setup."""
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
        """Stop background work."""
        self._shutdown = True
        if self._startup_task is not None:
            self._startup_task.cancel()
            self._startup_task = None
        if hasattr(super(), "async_shutdown"):
            await super().async_shutdown()

    async def _async_update_data(self) -> dict[str, Any]:
        async with self._lock:
            try:
                async with WhyCloudSession(
                    self.hass, self.address, self.device_name
                ) as session:
                    info = await session.read_system_info(self.key)
            except Exception as err:
                self._reachable = False
                raise UpdateFailed(
                    f"Unable to read data from {self.address}: {err}"
                ) from err
            self._reachable = True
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
        """Connect on demand, press an action, then disconnect."""
        info: dict[str, Any] | None = None
        async with self._lock:
            if self._shutdown:
                raise UpdateFailed("Integration is unloading")

            try:
                async with WhyCloudSession(
                    self.hass, self.address, self.device_name
                ) as session:
                    await session.press_action(self.key, action)
                    info = await self._safe_read_system_info(session)
            except Exception:
                self._reachable = False
                self.async_update_listeners()
                raise

        self._reachable = True
        if info is not None:
            self.async_set_updated_data(info)
        else:
            self.async_update_listeners()
