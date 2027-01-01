"""The Why Cloud integration."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .const import (
    CONF_ADDRESS,
    CONF_ALWAYS_CONNECTED,
    CONF_KEY,
    DEFAULT_NAME,
    DOMAIN,
)
from .coordinator import WhyCloudCoordinator
from .protocol import parse_key

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.SENSOR,
]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Why Cloud from a config entry."""
    address = entry.data[CONF_ADDRESS]
    key = parse_key(entry.data[CONF_KEY])
    name = entry.title or DEFAULT_NAME
    always_connected = bool(entry.options.get(CONF_ALWAYS_CONNECTED, False))

    coordinator = WhyCloudCoordinator(
        hass,
        entry,
        address=address,
        key=key,
        device_name=name,
        always_connected=always_connected,
    )
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    await coordinator.async_start()
    return True


async def _async_update_listener(
    hass: HomeAssistant, entry: ConfigEntry
) -> None:
    """Reload the entry when options change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a Why Cloud config entry."""
    coordinator: WhyCloudCoordinator | None = hass.data.get(DOMAIN, {}).get(
        entry.entry_id
    )
    unload_ok = await hass.config_entries.async_unload_platforms(
        entry, PLATFORMS
    )
    if unload_ok:
        if coordinator is not None:
            await coordinator.async_shutdown()
        hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
    return unload_ok
