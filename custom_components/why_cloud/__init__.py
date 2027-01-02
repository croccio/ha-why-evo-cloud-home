"""The Why Cloud integration."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .const import CONF_ADDRESS, CONF_KEY, DEFAULT_NAME, DOMAIN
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

    coordinator = WhyCloudCoordinator(
        hass,
        entry,
        address=address,
        key=key,
        device_name=name,
        always_connected=True,
    )
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await coordinator.async_start()
    return True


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
