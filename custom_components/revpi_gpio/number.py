"""Support for Revolution Pi number entities (analog outputs, PWM, and LEDs)."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.number import (
    NumberEntity,
    NumberMode,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.typing import ConfigType, DiscoveryInfoType

from .const import DOMAIN, REVPI_PRODUCT_TYPES
from .hub import RevPiHub

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up number entities from a config entry."""
    hub: RevPiHub = hass.data[DOMAIN][entry.entry_id]
    await _async_setup_entities(hub, async_add_entities)


async def async_setup_platform(
    hass: HomeAssistant,
    config: ConfigType,
    async_add_entities: AddEntitiesCallback,
    discovery_info: DiscoveryInfoType | None = None,
) -> None:
    """Set up number entities from legacy YAML."""
    hass.data.setdefault(DOMAIN, {})
    hub: RevPiHub | None = hass.data[DOMAIN].get("hub")
    if hub:
        await _async_setup_entities(hub, async_add_entities)


async def _async_setup_entities(
    hub: RevPiHub,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Discover analog and PWM outputs and add number entities."""
    entities: list[NumberEntity] = []

    for dev in hub.get_target_devices():
        inv = hub.get_module_io_inventory(dev)
        for item in inv["numbers"]:
            io_name = item["io"].name
            name_lower = io_name.lower()
            if "pwm" in name_lower:
                entities.append(RevPiPwmNumber(hub, dev, io_name, item.get("meta")))
            elif name_lower.startswith("ao_") or "analog" in name_lower:
                entities.append(RevPiAnalogOutputNumber(hub, dev, io_name, item.get("meta")))
            elif name_lower == "revpiled":
                entities.append(RevPiLedNumber(hub, dev, io_name))
            else:
                entities.append(RevPiGeneralNumber(hub, dev, io_name, item.get("meta")))

        # Always offer RevPiLED for the base CPU module if available in hardware
        if dev == hub.base_device and hasattr(hub.rpi.io, "RevPiLED"):
            if not any(e._io_name == "RevPiLED" for e in entities):
                entities.append(RevPiLedNumber(hub, dev, "RevPiLED"))

    _LOGGER.info("Discovered %d RevPi number entities", len(entities))
    async_add_entities(entities)


class RevPiPwmNumber(NumberEntity):
    """PWM duty cycle control (0 - 100%)."""

    _attr_should_poll = False
    _attr_has_entity_name = False
    _attr_native_min_value = 0.0
    _attr_native_max_value = 100.0
    _attr_native_step = 1.0
    _attr_native_unit_of_measurement = "%"
    _attr_mode = NumberMode.SLIDER

    def __init__(
        self,
        hub: RevPiHub,
        device: Any,
        io_name: str,
        extra_meta: dict[str, Any] | None = None,
    ) -> None:
        """Initialize the PWM number entity."""
        self._hub = hub
        self._device = device
        self._io_name = io_name
        self._extra_meta = extra_meta or {}
        self._attr_unique_id = io_name
        self._attr_name = io_name
        self._attr_device_info = hub.get_device_info(device)
        self._attr_native_value = hub.read_io(io_name) or 0.0

    async def async_set_native_value(self, value: float) -> None:
        """Set new PWM duty cycle."""
        int_val = int(round(value))
        self._hub.write_io(self._io_name, int_val)
        self._attr_native_value = float(int_val)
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
            "channel_type": "pwm_output",
        }
        if self._extra_meta:
            attrs.update(self._extra_meta)
        return attrs


class RevPiAnalogOutputNumber(NumberEntity):
    """Analog output control (0 - 10V in mV)."""

    _attr_should_poll = False
    _attr_has_entity_name = False
    _attr_native_min_value = 0.0
    _attr_native_max_value = 10000.0
    _attr_native_step = 10.0
    _attr_native_unit_of_measurement = "mV"
    _attr_mode = NumberMode.BOX

    def __init__(
        self,
        hub: RevPiHub,
        device: Any,
        io_name: str,
        extra_meta: dict[str, Any] | None = None,
    ) -> None:
        """Initialize the analog output entity."""
        self._hub = hub
        self._device = device
        self._io_name = io_name
        self._extra_meta = extra_meta or {}
        self._attr_unique_id = io_name
        self._attr_name = io_name
        self._attr_device_info = hub.get_device_info(device)
        self._attr_native_value = hub.read_io(io_name) or 0.0

    async def async_set_native_value(self, value: float) -> None:
        """Set new analog output voltage."""
        int_val = int(round(value))
        self._hub.write_io(self._io_name, int_val)
        self._attr_native_value = float(int_val)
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
            "channel_type": "analog_output_0_10v",
        }
        if self._extra_meta:
            attrs.update(self._extra_meta)
        return attrs


class RevPiLedNumber(NumberEntity):
    """Onboard LED bitmask control."""

    _attr_should_poll = False
    _attr_has_entity_name = False
    _attr_native_min_value = 0.0
    _attr_native_max_value = 255.0
    _attr_native_step = 1.0
    _attr_mode = NumberMode.BOX

    def __init__(self, hub: RevPiHub, device: Any, io_name: str) -> None:
        """Initialize LED control entity."""
        self._hub = hub
        self._device = device
        self._io_name = io_name
        self._attr_unique_id = io_name
        self._attr_name = io_name
        self._attr_device_info = hub.get_device_info(device)
        self._attr_native_value = hub.read_io(io_name) or 0.0

    async def async_set_native_value(self, value: float) -> None:
        """Set LED register value."""
        int_val = int(round(value))
        self._hub.write_io(self._io_name, int_val)
        self._attr_native_value = float(int_val)
        self.async_write_ha_state()


class RevPiGeneralNumber(NumberEntity):
    """General integer output register."""

    _attr_should_poll = False
    _attr_has_entity_name = False
    _attr_native_min_value = 0.0
    _attr_native_max_value = 65535.0
    _attr_native_step = 1.0

    def __init__(
        self,
        hub: RevPiHub,
        device: Any,
        io_name: str,
        extra_meta: dict[str, Any] | None = None,
    ) -> None:
        """Initialize general number entity."""
        self._hub = hub
        self._device = device
        self._io_name = io_name
        self._extra_meta = extra_meta or {}
        self._attr_unique_id = io_name
        self._attr_name = io_name
        self._attr_device_info = hub.get_device_info(device)
        self._attr_native_value = hub.read_io(io_name) or 0.0

    async def async_set_native_value(self, value: float) -> None:
        """Set register value."""
        int_val = int(round(value))
        self._hub.write_io(self._io_name, int_val)
        self._attr_native_value = float(int_val)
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
            "channel_type": "general_output",
        }
        if self._extra_meta:
            attrs.update(self._extra_meta)
        return attrs
