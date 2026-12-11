"""Support for Revolution Pi switches (digital outputs)."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.switch import (
    SwitchEntity,
    PLATFORM_SCHEMA,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.typing import ConfigType, DiscoveryInfoType
import voluptuous as vol
import homeassistant.helpers.config_validation as cv

from .const import DOMAIN, CONF_DEVICE_NAMES, REVPI_PRODUCT_TYPES
from .hub import RevPiHub

_LOGGER = logging.getLogger(__name__)

PLATFORM_SCHEMA = PLATFORM_SCHEMA.extend(
    {
        vol.Optional(CONF_DEVICE_NAMES): cv.string,
    }
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up switches from a config entry."""
    hub: RevPiHub = hass.data[DOMAIN][entry.entry_id]
    await _async_setup_entities(hub, async_add_entities)


async def async_setup_platform(
    hass: HomeAssistant,
    config: ConfigType,
    async_add_entities: AddEntitiesCallback,
    discovery_info: DiscoveryInfoType | None = None,
) -> None:
    """Set up switches from legacy YAML."""
    hass.data.setdefault(DOMAIN, {})
    hub: RevPiHub | None = hass.data[DOMAIN].get("hub")

    if hub is None:
        device_names_raw = config.get(CONF_DEVICE_NAMES)
        device_names = [d.strip() for d in device_names_raw.split(",")] if device_names_raw else None
        hub = RevPiHub(hass, device_names=device_names, entry_id="legacy_yaml")
        try:
            await hass.async_add_executor_job(hub.setup_sync)
            hass.data[DOMAIN]["hub"] = hub
        except Exception as err:
            _LOGGER.error("Failed to initialize RevPi hub for switches: %s", err)
            return

    await _async_setup_entities(hub, async_add_entities)


async def _async_setup_entities(
    hub: RevPiHub,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Discover digital outputs and add switch entities."""
    entities: list[RevPiSwitch] = []

    for dev in hub.get_target_devices():
        inv = hub.get_module_io_inventory(dev)
        for item in inv["switches"]:
            entities.append(RevPiSwitch(hub, dev, item["io"].name, item.get("meta")))

    _LOGGER.info("Discovered %d RevPi switches", len(entities))
    async_add_entities(entities)


class RevPiSwitch(SwitchEntity):
    """Representation of a Revolution Pi digital output switch."""

    _attr_should_poll = False
    _attr_has_entity_name = False

    def __init__(
        self,
        hub: RevPiHub,
        device: Any,
        io_name: str,
        extra_meta: dict[str, Any] | None = None,
    ) -> None:
        """Initialize the switch."""
        self._hub = hub
        self._device = device
        self._io_name = io_name
        self._extra_meta = extra_meta or {}

        # Exact backward compatibility: unique_id and name match existing registry
        self._attr_unique_id = io_name
        self._attr_name = io_name
        self._attr_device_info = hub.get_device_info(device)

        # READ INITIAL HARDWARE VALUE ONLY:
        # DO NOT write to hardware during initialization to avoid glitching contactors/valves
        initial_val = hub.read_io(io_name)
        self._attr_is_on = bool(initial_val) if initial_val is not None else False

    async def async_added_to_hass(self) -> None:
        """Register hardware event callbacks for bidirectional state updates."""
        # Refresh current state safely
        current_val = self._hub.read_io(self._io_name)
        if current_val is not None:
            self._attr_is_on = bool(current_val)

        self._hub.register_io_callback(self._io_name, self._async_handle_hardware_event)

    async def async_will_remove_from_hass(self) -> None:
        """Unregister hardware callbacks."""
        self._hub.unregister_io_callback(self._io_name, self._async_handle_hardware_event)

    def _async_handle_hardware_event(self, value: Any) -> None:
        """Handle hardware state change on HA main event loop."""
        self._attr_is_on = bool(value)
        self.async_write_ha_state()

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the switch on."""
        self._hub.write_io(self._io_name, True)
        self._attr_is_on = True
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the switch off."""
        self._hub.write_io(self._io_name, False)
        self._attr_is_on = False
        self.async_write_ha_state()

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return technical hardware attributes for the entity."""
        pt = getattr(self._device, "producttype", 0)
        pinfo = REVPI_PRODUCT_TYPES.get(pt, {})
        attrs: dict[str, Any] = {
            "module": getattr(self._device, "name", "unknown"),
            "module_type": pinfo.get("model", f"RevPi Type {pt}"),
            "module_position": getattr(self._device, "position", None),
            "io_name": self._io_name,
            "channel_type": "digital_output",
        }
        if self._extra_meta:
            attrs.update(self._extra_meta)
        return attrs
