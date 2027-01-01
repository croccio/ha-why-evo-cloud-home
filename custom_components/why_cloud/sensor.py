"""Battery and diagnostic sensors for the Why Cloud integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, EntityCategory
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
    async_add_entities(
        [
            WhyCloudBatterySensor(coordinator),
            WhyCloudBatteryVoltageSensor(coordinator),
            WhyCloudFirmwareSensor(coordinator),
        ]
    )


class WhyCloudBaseSensor(CoordinatorEntity[WhyCloudCoordinator], SensorEntity):
    """Base class for Why Cloud sensors."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: WhyCloudCoordinator, key: str) -> None:
        super().__init__(coordinator)
        self._attr_translation_key = key
        self._attr_unique_id = f"{coordinator.entry.entry_id}_{key}"

    @property
    def device_info(self):
        """Return device information."""
        return build_device_info(self.coordinator)


class WhyCloudBatterySensor(WhyCloudBaseSensor):
    """Approximate battery percentage of the remote."""

    _attr_device_class = SensorDeviceClass.BATTERY
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = PERCENTAGE

    def __init__(self, coordinator: WhyCloudCoordinator) -> None:
        super().__init__(coordinator, "battery")

    @property
    def native_value(self) -> int | None:
        data: dict[str, Any] = self.coordinator.data or {}
        value = data.get("battery_percent")
        return int(value) if value is not None else None


class WhyCloudBatteryVoltageSensor(WhyCloudBaseSensor):
    """Raw battery voltage reported by the remote."""

    _attr_device_class = SensorDeviceClass.VOLTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = "V"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: WhyCloudCoordinator) -> None:
        super().__init__(coordinator, "battery_voltage")

    @property
    def native_value(self) -> float | None:
        data: dict[str, Any] = self.coordinator.data or {}
        value = data.get("battery_mv")
        if value is None:
            return None
        return round(int(value) / 1000, 3)


class WhyCloudFirmwareSensor(WhyCloudBaseSensor):
    """Firmware version reported by the remote."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:chip"

    def __init__(self, coordinator: WhyCloudCoordinator) -> None:
        super().__init__(coordinator, "firmware")

    @property
    def native_value(self) -> str | None:
        data: dict[str, Any] = self.coordinator.data or {}
        value = data.get("version")
        return str(value) if value else None
