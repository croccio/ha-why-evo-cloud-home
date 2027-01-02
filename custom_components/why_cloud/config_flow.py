"""Config flow for the Why Cloud integration."""

from __future__ import annotations

import logging
import re
from typing import TYPE_CHECKING, Any

import voluptuous as vol

from homeassistant.components.bluetooth import (
    async_ble_device_from_address,
    async_discovered_service_info,
)
from homeassistant.config_entries import ConfigEntry, ConfigFlow, OptionsFlow

if TYPE_CHECKING:
    from homeassistant.components.bluetooth import BluetoothServiceInfoBleak

ConfigFlowResult = dict[str, Any]
from homeassistant.helpers.selector import (
    BooleanSelector,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .client import (
    CannotConnectError,
    DeviceNotFoundError,
    InvalidKeyError,
    InvalidPinError,
    ProtocolError,
    async_fetch_key_with_pin,
    async_validate_key,
)
from .const import (
    AUTH_METHOD_KEY,
    AUTH_METHOD_PIN,
    CONF_ADDRESS,
    CONF_ALWAYS_CONNECTED,
    CONF_AUTH_METHOD,
    CONF_KEY,
    CONF_PIN,
    DEFAULT_NAME,
    DOMAIN,
    SERVICE_UUID,
)
from .protocol import parse_key

_LOGGER = logging.getLogger(__name__)

MANUAL_ADDRESS = "__manual__"
MAC_RE = re.compile(r"^([0-9A-F]{2}:){5}[0-9A-F]{2}$")
PIN_RE = re.compile(r"^\d{8}$")

# Why Cloud / Why Evo advertising uses manufacturer data with company ID
# 0x3F1C (on air as little-endian bytes 0x1C 0x3F).  Home Assistant stores
# manufacturer_data as {company_id: payload}, where the payload does not
# include the two company ID bytes.
WHY_MANUFACTURER_ID = int.from_bytes(b"\x1c\x3f", "little")
WHY_MANUFACTURER_PREFIX = b"\x1c\x3f"


def _is_why_remote(info: BluetoothServiceInfoBleak) -> bool:
    """Return True if the advertisement looks like a Why Cloud remote."""
    if SERVICE_UUID.lower() in {uuid.lower() for uuid in info.service_uuids}:
        return True
    if WHY_MANUFACTURER_ID in info.manufacturer_data:
        return True
    name = (info.name or "").lower()
    if "why" in name or "evo" in name or "1control" in name:
        return True
    if info.rssi <= -95:
        return False
    return any(
        len(data) >= 10 and data.startswith(WHY_MANUFACTURER_PREFIX)
        for data in info.manufacturer_data.values()
    )


class WhyCloudConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Why Cloud."""

    VERSION = 1

    def __init__(self) -> None:
        self._address: str | None = None
        self._device_name: str = DEFAULT_NAME
        self._discovered: dict[str, str] = {}
        self._key: bytes | None = None

    async def async_step_bluetooth(
        self, discovery_info: BluetoothServiceInfoBleak
    ) -> ConfigFlowResult:
        """Handle a discovery started by Home Assistant Bluetooth."""
        address = discovery_info.address.upper()
        await self.async_set_unique_id(address)
        self._abort_if_unique_id_configured()

        self._address = address
        self._device_name = discovery_info.name or DEFAULT_NAME
        self.context["title_placeholders"] = {"name": self._device_name}
        return await self.async_step_auth()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Select a discovered remote or enter a MAC address manually."""
        if user_input is not None:
            address = user_input[CONF_ADDRESS]
            if address == MANUAL_ADDRESS:
                return await self.async_step_manual()

            address = address.upper()
            self._address = address
            self._device_name = self._discovered.get(address) or DEFAULT_NAME
            await self.async_set_unique_id(address)
            self._abort_if_unique_id_configured()
            return await self.async_step_auth()

        configured = {
            entry.unique_id for entry in self._async_current_entries()
        }
        options: list[dict[str, str]] = []
        self._discovered = {}
        seen: set[str] = set()

        for info in sorted(
            async_discovered_service_info(self.hass, connectable=True),
            key=lambda item: ((item.name or "").lower(), item.address),
        ):
            if not _is_why_remote(info):
                continue
            address = info.address.upper()
            if address in configured or address in seen:
                continue
            seen.add(address)
            name = info.name or "Dispositivo BLE"
            self._discovered[address] = info.name or ""
            options.append(
                {"value": address, "label": f"{name} — {address}"}
            )

        options.append(
            {"value": MANUAL_ADDRESS, "label": "Inserisci indirizzo MAC manualmente"}
        )

        schema = vol.Schema(
            {
                vol.Required(CONF_ADDRESS): SelectSelector(
                    SelectSelectorConfig(
                        options=options,
                        mode=SelectSelectorMode.DROPDOWN,
                    )
                )
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema)

    async def async_step_manual(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Enter the remote MAC address manually."""
        errors: dict[str, str] = {}

        if user_input is not None:
            address = str(user_input[CONF_ADDRESS]).strip().upper()
            if not MAC_RE.fullmatch(address):
                errors[CONF_ADDRESS] = "invalid_address"
            else:
                ble_device = async_ble_device_from_address(
                    self.hass, address, connectable=True
                )
                if ble_device is None:
                    errors["base"] = "device_not_found"
                else:
                    await self.async_set_unique_id(address)
                    self._abort_if_unique_id_configured()
                    self._address = address
                    self._device_name = ble_device.name or DEFAULT_NAME
                    return await self.async_step_auth()

        schema = vol.Schema(
            {
                vol.Required(CONF_ADDRESS): TextSelector(
                    TextSelectorConfig(autocomplete="off")
                )
            }
        )
        return self.async_show_form(
            step_id="manual", data_schema=schema, errors=errors
        )

    async def async_step_auth(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose how to authenticate to the remote."""
        if user_input is not None:
            if user_input[CONF_AUTH_METHOD] == AUTH_METHOD_KEY:
                return await self.async_step_key()
            return await self.async_step_pin()

        schema = vol.Schema(
            {
                vol.Required(
                    CONF_AUTH_METHOD, default=AUTH_METHOD_PIN
                ): SelectSelector(
                    SelectSelectorConfig(
                        options=[
                            {
                                "value": AUTH_METHOD_PIN,
                                "label": "PIN a 8 cifre del telecomando",
                            },
                            {
                                "value": AUTH_METHOD_KEY,
                                "label": "Chiave AES di 32 caratteri esadecimali",
                            },
                        ],
                        mode=SelectSelectorMode.LIST,
                    )
                )
            }
        )
        return self.async_show_form(
            step_id="auth",
            data_schema=schema,
            description_placeholders={"address": self._address or ""},
        )

    async def async_step_pin(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Retrieve the AES key from the remote using its PIN."""
        errors: dict[str, str] = {}

        if user_input is not None:
            pin = str(user_input[CONF_PIN]).strip()
            if not PIN_RE.fullmatch(pin):
                errors[CONF_PIN] = "invalid_pin_format"
            else:
                try:
                    key = await async_fetch_key_with_pin(
                        self.hass,
                        self._address or "",
                        self._device_name,
                        pin,
                    )
                except InvalidPinError:
                    errors["base"] = "invalid_pin"
                except DeviceNotFoundError:
                    errors["base"] = "device_not_found"
                except InvalidKeyError:
                    errors["base"] = "invalid_key"
                except CannotConnectError:
                    errors["base"] = "cannot_connect"
                except ProtocolError:
                    errors["base"] = "protocol_error"
                except Exception:  # noqa: BLE001
                    _LOGGER.exception("Unexpected error during PIN setup")
                    errors["base"] = "unknown"
                else:
                    self._key = key
                    return await self.async_step_always_connected()

        schema = vol.Schema(
            {
                vol.Required(CONF_PIN): TextSelector(
                    TextSelectorConfig(
                        type=TextSelectorType.PASSWORD,
                        autocomplete="off",
                    )
                )
            }
        )
        return self.async_show_form(
            step_id="pin",
            data_schema=schema,
            errors=errors,
            description_placeholders={"address": self._address or ""},
        )

    async def async_step_key(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Validate and store an AES key entered manually."""
        errors: dict[str, str] = {}

        if user_input is not None:
            try:
                key = parse_key(str(user_input[CONF_KEY]))
            except ValueError:
                errors[CONF_KEY] = "invalid_key_format"
            else:
                try:
                    await async_validate_key(
                        self.hass,
                        self._address or "",
                        self._device_name,
                        key,
                    )
                except InvalidKeyError:
                    errors["base"] = "invalid_key"
                except DeviceNotFoundError:
                    errors["base"] = "device_not_found"
                except CannotConnectError:
                    errors["base"] = "cannot_connect"
                except ProtocolError:
                    errors["base"] = "protocol_error"
                except Exception:  # noqa: BLE001
                    _LOGGER.exception("Unexpected error during key validation")
                    errors["base"] = "unknown"
                else:
                    self._key = key
                    return await self.async_step_always_connected()

        schema = vol.Schema(
            {
                vol.Required(CONF_KEY): TextSelector(
                    TextSelectorConfig(autocomplete="off")
                )
            }
        )
        return self.async_show_form(
            step_id="key",
            data_schema=schema,
            errors=errors,
            description_placeholders={"address": self._address or ""},
        )

    async def async_step_always_connected(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose whether to keep the BLE connection always open."""
        if user_input is not None:
            return self.async_create_entry(
                title=self._device_name or DEFAULT_NAME,
                data={
                    CONF_ADDRESS: self._address or "",
                    CONF_KEY: (self._key or b"").hex(),
                },
                options={
                    CONF_ALWAYS_CONNECTED: bool(
                        user_input.get(CONF_ALWAYS_CONNECTED, False)
                    )
                },
            )

        schema = vol.Schema(
            {
                vol.Optional(
                    CONF_ALWAYS_CONNECTED, default=False
                ): BooleanSelector()
            }
        )
        return self.async_show_form(
            step_id="always_connected", data_schema=schema
        )

    @staticmethod
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return WhyCloudOptionsFlow(config_entry)


class WhyCloudOptionsFlow(OptionsFlow):
    """Options flow for Why Cloud Home."""

    def __init__(self, config_entry: ConfigEntry) -> None:
        self._entry = config_entry

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(
                title="",
                data={
                    CONF_ALWAYS_CONNECTED: bool(
                        user_input.get(CONF_ALWAYS_CONNECTED, False)
                    )
                },
            )

        current = bool(
            self._entry.options.get(CONF_ALWAYS_CONNECTED, False)
        )
        schema = vol.Schema(
            {
                vol.Optional(
                    CONF_ALWAYS_CONNECTED, default=current
                ): BooleanSelector()
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
