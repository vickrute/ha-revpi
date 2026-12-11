"""Config flow for Revolution Pi GPIO & Modules integration."""
from __future__ import annotations

import logging
import os
from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import HomeAssistant

from .const import (
    DOMAIN,
    CONF_CONFIG_RSC,
    CONF_DEVICE_NAMES,
    DEFAULT_CONFIG_RSC,
    FALLBACK_CONFIG_RSC,
    REVPI_PRODUCT_TYPES,
)

_LOGGER = logging.getLogger(__name__)


def _find_default_config_rsc() -> str:
    """Find available default config.rsc path."""
    if os.path.isfile(DEFAULT_CONFIG_RSC):
        return DEFAULT_CONFIG_RSC
    if os.path.isfile(FALLBACK_CONFIG_RSC):
        return FALLBACK_CONFIG_RSC
    return DEFAULT_CONFIG_RSC


async def validate_connection(hass: HomeAssistant, data: dict[str, Any]) -> str:
    """Validate connection and return hardware summary title."""
    import revpimodio2

    config_rsc = data.get(CONF_CONFIG_RSC)
    if config_rsc and not os.path.isfile(config_rsc):
        raise FileNotFoundError(f"Config file not found: {config_rsc}")

    def _test() -> str:
        kwargs: dict[str, Any] = {"autorefresh": False}
        if config_rsc:
            kwargs["configrsc"] = config_rsc
        rpi = revpimodio2.RevPiModIO(**kwargs)
        base_title = "Revolution Pi"
        for dev in rpi.device:
            pt = getattr(dev, "producttype", 0)
            pinfo = REVPI_PRODUCT_TYPES.get(pt, {})
            if pinfo.get("category") == "base":
                base_title = pinfo.get("name", "Revolution Pi")
                break
        rpi.exit()
        return base_title

    return await hass.async_add_executor_job(_test)


class RevPiConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Revolution Pi GPIO."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> config_entries.FlowResult:
        """Handle the initial user step."""
        errors: dict[str, str] = {}

        if user_input is not None:
            try:
                base_title = await validate_connection(self.hass, user_input)
            except FileNotFoundError:
                errors["base"] = "file_not_found"
            except Exception as err:
                _LOGGER.exception("Cannot connect to Revolution Pi: %s", err)
                errors["base"] = "cannot_connect"
            else:
                # Ensure single entry per config
                await self.async_set_unique_id(user_input.get(CONF_CONFIG_RSC, "default"))
                self._abort_if_unique_id_configured()

                dev_filter = user_input.get(CONF_DEVICE_NAMES)
                title = f"{base_title} ({dev_filter})" if dev_filter else f"{base_title} (Autodiscovery)"

                return self.async_create_entry(title=title, data=user_input)

        default_rsc = _find_default_config_rsc()
        schema = vol.Schema(
            {
                vol.Required(CONF_CONFIG_RSC, default=default_rsc): str,
                vol.Optional(CONF_DEVICE_NAMES, description={"suggested_value": ""}): str,
            }
        )

        return self.async_show_form(
            step_id="user",
            data_schema=schema,
            errors=errors,
        )
