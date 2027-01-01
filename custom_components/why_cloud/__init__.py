"""The Why Cloud integration."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .const import CONF_ADDRESS, CONF_KEY, DEFAULT_NAME, DOMAIN
from .protocol import parse_key

PLATFORMS: list[Platform] = [Platform.BUTTON]


@dataclass
class WhyCloudRuntimeData:
    """Runtime data stored on the config entry."""

    address: str
    key: bytes
    name: str


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Why Cloud from a config entry."""
    address = entry.data[CONF_ADDRESS]
    key = parse_key(entry.data[CONF_KEY])
    name = entry.title or DEFAULT_NAME
    entry.runtime_data = WhyCloudRuntimeData(address=address, key=key, name=name)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a Why Cloud config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
