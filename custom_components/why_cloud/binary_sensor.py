"""Binary sensors for the Why Cloud integration."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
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
    """Set up Why Cloud binary sensors."""
    coordinator: WhyCloudCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([WhyCloudReachableBinarySensor(coordinator)])


class WhyCloudReachableBinarySensor(
    CoordinatorEntity[WhyCloudCoordinator], BinarySensorEntity
):
    """Whether the remote answered the last connection attempt."""

    _attr_has_entity_name = True
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_translation_key = "reachable"

    def __init__(self, coordinator: WhyCloudCoordinator) -> None:
        super().__init__(coordinator)
        # Keep the original unique_id so existing entity IDs are preserved.
        self._attr_unique_id = f"{coordinator.entry.entry_id}_connected"

    @property
    def device_info(self):
        """Return device information."""
        return build_device_info(self.coordinator)

    @property
    def available(self) -> bool:
        """Reachability should still be reported when the remote is unreachable."""
        return True

    @property
    def is_on(self) -> bool:
        """Return True if the remote answered the last attempt."""
        return self.coordinator.reachable
