"""Button platform for the Why Cloud integration."""

from __future__ import annotations

import logging

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .client import (
    DeviceNotFoundError,
    InvalidKeyError,
    ProtocolError,
    WhyCloudError,
    async_press_action,
)
from .const import BUTTON_COUNT, DEFAULT_NAME, DOMAIN, MANUFACTURER, MODEL

_LOGGER = logging.getLogger(__name__)

# Virtual remote actions exposed by the device (0..3).
ACTIONS = range(BUTTON_COUNT)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the Why Cloud buttons."""
    async_add_entities(WhyCloudButton(entry, action) for action in ACTIONS)


class WhyCloudButton(ButtonEntity):
    """A button that presses one action on the Why Cloud remote."""

    _attr_has_entity_name = True

    def __init__(self, entry: ConfigEntry, action: int) -> None:
        self._entry = entry
        self._action = action
        self._attr_translation_key = f"action_{action + 1}"
        self._attr_unique_id = f"{entry.entry_id}_action_{action + 1}"

    @property
    def device_info(self) -> DeviceInfo:
        """Return device information."""
        data = self.hass.data[DOMAIN][self._entry.entry_id]
        return DeviceInfo(
            identifiers={(DOMAIN, self._entry.entry_id)},
            connections={(CONNECTION_BLUETOOTH, data.address)},
            name=self._entry.title or DEFAULT_NAME,
            manufacturer=MANUFACTURER,
            model=MODEL,
        )

    async def async_press(self) -> None:
        """Press the action on the remote."""
        data = self.hass.data[DOMAIN][self._entry.entry_id]
        try:
            await async_press_action(
                self.hass, data.address, data.name, data.key, self._action
            )
        except InvalidKeyError as err:
            _LOGGER.warning(
                "Remote %s refused the key while pressing action %s: %s",
                data.address,
                self._action + 1,
                err,
            )
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="invalid_key",
            ) from err
        except (DeviceNotFoundError, WhyCloudError, ProtocolError) as err:
            _LOGGER.warning(
                "Unable to press action %s on %s: %s",
                self._action + 1,
                data.address,
                err,
            )
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="press_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        except Exception as err:  # noqa: BLE001
            _LOGGER.exception(
                "Unexpected error pressing action %s on %s",
                self._action + 1,
                data.address,
            )
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="press_failed",
                translation_placeholders={"error": str(err)},
            ) from err
