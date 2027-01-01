"""Diagnostic sensors for the Why Cloud integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import WhyCloudCoordinator, build_device_info


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Why Cloud sensors."""
    coordinator: WhyCloudCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([WhyCloudFirmwareSensor(coordinator)])


class WhyCloudFirmwareSensor(
    CoordinatorEntity[WhyCloudCoordinator], SensorEntity
):
    """Firmware version reported by the remote."""

    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:chip"
    _attr_translation_key = "firmware"

    def __init__(self, coordinator: WhyCloudCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.entry.entry_id}_firmware"

    @property
    def device_info(self):
        """Return device information."""
        return build_device_info(self.coordinator)

    @property
    def native_value(self) -> str | None:
        data: dict[str, Any] = self.coordinator.data or {}
        value = data.get("version")
        return str(value) if value else None
