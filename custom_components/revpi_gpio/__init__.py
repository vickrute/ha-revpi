"""Support for Kunbus Revolution Pi GPIO and expansion modules."""
from __future__ import annotations

import logging
import os
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import HomeAssistant
from homeassistant.helpers.typing import ConfigType

from .const import (
    DOMAIN,
    PLATFORMS,
    CONF_CONFIG_RSC,
    CONF_PROCIMG,
    CONF_DEVICE_NAMES,
)
from .hub import RevPiHub

_LOGGER = logging.getLogger(__name__)


def _register_static_assets(hass: HomeAssistant) -> None:
    """Register static path for Kunbus hardware images and inject frontend helper."""
    if hass.data[DOMAIN].get("static_registered"):
        return
    hass.data[DOMAIN]["static_registered"] = True

    static_dir = os.path.join(os.path.dirname(__file__), "static")
    if os.path.isdir(static_dir):
        try:
            from homeassistant.components import frontend
            hass.http.register_static_path("/revpi_static", static_dir, cache_headers=True)
            frontend.add_extra_js_url(hass, "/revpi_static/revpi_brand.js")
            _LOGGER.info("Registered RevPi static assets and frontend brand helper")
        except Exception as err:
            _LOGGER.warning("Could not register RevPi frontend static assets: %s", err)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up the RevPi GPIO component from legacy YAML (if present)."""
    hass.data.setdefault(DOMAIN, {})
    _register_static_assets(hass)

    if DOMAIN in config:
        conf = config[DOMAIN]
        hub = RevPiHub(
            hass,
            config_rsc=conf.get(CONF_CONFIG_RSC),
            procimg=conf.get(CONF_PROCIMG),
            device_names=conf.get(CONF_DEVICE_NAMES),
            entry_id="yaml",
        )
        try:
            await hass.async_add_executor_job(hub.setup_sync)
        except Exception as err:
            _LOGGER.error("Failed to set up RevPi GPIO from YAML: %s", err)
            return False

        hass.data[DOMAIN]["hub"] = hub

        async def _async_shutdown(event: Any) -> None:
            await hass.async_add_executor_job(hub.stop)

        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, _async_shutdown)

    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up RevPi GPIO from a ConfigEntry."""
    hass.data.setdefault(DOMAIN, {})
    _register_static_assets(hass)

    hub = RevPiHub(
        hass,
        config_rsc=entry.data.get(CONF_CONFIG_RSC),
        procimg=entry.data.get(CONF_PROCIMG),
        device_names=entry.data.get(CONF_DEVICE_NAMES),
        entry_id=entry.entry_id,
    )

    try:
        await hass.async_add_executor_job(hub.setup_sync)
    except Exception as err:
        _LOGGER.error("Failed to initialize RevPi hardware: %s", err)
        return False

    hass.data[DOMAIN][entry.entry_id] = hub

    # Register clean shutdown listener
    async def _async_shutdown(event: Any) -> None:
        await hass.async_add_executor_job(hub.stop)

    entry.async_on_unload(
        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, _async_shutdown)
    )

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a RevPi GPIO config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hub: RevPiHub = hass.data[DOMAIN].pop(entry.entry_id, None)
        if hub:
            await hass.async_add_executor_job(hub.stop)
    return unload_ok
