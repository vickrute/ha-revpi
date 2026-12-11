"""Support for Revolution Pi sensors (analog inputs and diagnostics)."""
from __future__ import annotations

import logging
import os
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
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
    """Set up sensors from a config entry."""
    hub: RevPiHub = hass.data[DOMAIN][entry.entry_id]
    await _async_setup_entities(hub, async_add_entities)


async def async_setup_platform(
    hass: HomeAssistant,
    config: ConfigType,
    async_add_entities: AddEntitiesCallback,
    discovery_info: DiscoveryInfoType | None = None,
) -> None:
    """Set up sensors from legacy YAML."""
    hass.data.setdefault(DOMAIN, {})
    hub: RevPiHub | None = hass.data[DOMAIN].get("hub")
    if hub:
        await _async_setup_entities(hub, async_add_entities)


async def _async_setup_entities(
    hub: RevPiHub,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Discover analog and diagnostic inputs and add sensor entities."""
    import revpimodio2

    entities: list[SensorEntity] = []

    # 1. Hardware Diagnostic Sensors on Base Module
    base_dev = hub.base_device
    if base_dev:
        entities.append(RevPiCpuTempSensor(hub, base_dev))
        entities.append(RevPiTopologySensor(hub, base_dev))

    # 2. Module Inputs
    for dev in hub.get_target_devices():
        inv = hub.get_module_io_inventory(dev)
        for item in inv["sensors"]:
            io_name = item["io"].name
            name_lower = io_name.lower()
            if name_lower == "revpiiocycle":
                entities.append(RevPiIOCycleSensor(hub, dev, io_name))
            elif name_lower == "revpistatus":
                entities.append(RevPiStatusSensor(hub, dev, io_name))
            elif name_lower.startswith("status_"):
                entities.append(RevPiModuleStatusSensor(hub, dev, io_name))
            elif name_lower.startswith("counter_"):
                entities.append(RevPiCounterSensor(hub, dev, io_name))
            elif name_lower.startswith("ai_") or "analog" in name_lower:
                entities.append(RevPiAnalogSensor(hub, dev, io_name, item.get("meta")))
            else:
                entities.append(RevPiGeneralSensor(hub, dev, io_name, item.get("meta")))

    _LOGGER.info("Discovered %d RevPi sensors", len(entities))
    async_add_entities(entities)


class RevPiIOCycleSensor(SensorEntity):
    """Cycle time in ms of the RevPi process image."""

    _attr_should_poll = True
    _attr_has_entity_name = False
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = "ms"

    def __init__(self, hub: RevPiHub, device: Any, io_name: str) -> None:
        """Initialize the cycle time sensor."""
        self._hub = hub
        self._device = device
        self._io_name = io_name
        self._attr_unique_id = io_name
        self._attr_name = io_name
        self._attr_device_info = hub.get_device_info(device)
        self._attr_native_value = hub.read_io(io_name)

    def update(self) -> None:
        """Update cycle time."""
        self._attr_native_value = self._hub.read_io(self._io_name)


class RevPiStatusSensor(SensorEntity):
    """System status register of the RevPi Core/Connect."""

    _attr_should_poll = True
    _attr_has_entity_name = False
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, hub: RevPiHub, device: Any, io_name: str) -> None:
        """Initialize the status sensor."""
        self._hub = hub
        self._device = device
        self._io_name = io_name
        self._attr_unique_id = io_name
        self._attr_name = io_name
        self._attr_device_info = hub.get_device_info(device)
        self._attr_native_value = hub.read_io(io_name)

    def update(self) -> None:
        """Update status code."""
        self._attr_native_value = self._hub.read_io(self._io_name)


class RevPiModuleStatusSensor(SensorEntity):
    """Status register of an expansion module (e.g. Status_DIO01)."""

    _attr_should_poll = True
    _attr_has_entity_name = False
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, hub: RevPiHub, device: Any, io_name: str) -> None:
        """Initialize the module status sensor."""
        self._hub = hub
        self._device = device
        self._io_name = io_name
        self._attr_unique_id = io_name
        self._attr_name = io_name
        self._attr_device_info = hub.get_device_info(device)
        self._attr_native_value = hub.read_io(io_name)

    def update(self) -> None:
        """Update status code."""
        val = self._hub.read_io(self._io_name)
        self._attr_native_value = val
        if val is not None:
            self._attr_extra_state_attributes = {
                "raw_code": val,
                "power_supply_ok": not bool(val & 0x01),
                "temperature_ok": not bool(val & 0x02),
            }


class RevPiAnalogSensor(SensorEntity):
    """Analog input channel (0-10V in Volts)."""

    _attr_should_poll = True
    _attr_has_entity_name = False
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_device_class = SensorDeviceClass.VOLTAGE
    _attr_native_unit_of_measurement = "V"
    _attr_suggested_display_precision = 2

    def __init__(
        self,
        hub: RevPiHub,
        device: Any,
        io_name: str,
        extra_meta: dict[str, Any] | None = None,
    ) -> None:
        """Initialize the analog sensor in Volts."""
        self._hub = hub
        self._device = device
        self._io_name = io_name
        self._extra_meta = extra_meta or {}
        self._attr_unique_id = io_name
        self._attr_name = io_name
        self._attr_device_info = hub.get_device_info(device)
        raw_val = hub.read_io(io_name)
        self._attr_native_value = round(raw_val / 1000.0, 3) if raw_val is not None else None

    def update(self) -> None:
        """Update analog value in Volts."""
        raw_val = self._hub.read_io(self._io_name)
        self._attr_native_value = round(raw_val / 1000.0, 3) if raw_val is not None else None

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
            "channel_type": "analog_input_0_10v",
            "raw_millivolts": self._hub.read_io(self._io_name),
        }
        if self._extra_meta:
            attrs.update(self._extra_meta)
        return attrs


class RevPiCounterSensor(SensorEntity):
    """Pulse counter channel (e.g. Counter_1)."""

    _attr_should_poll = True
    _attr_has_entity_name = False
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_native_unit_of_measurement = "pulses"

    def __init__(self, hub: RevPiHub, device: Any, io_name: str) -> None:
        """Initialize the counter sensor."""
        self._hub = hub
        self._device = device
        self._io_name = io_name
        self._attr_unique_id = io_name
        self._attr_name = io_name
        self._attr_device_info = hub.get_device_info(device)
        self._attr_native_value = hub.read_io(io_name)

    def update(self) -> None:
        """Update counter value."""
        self._attr_native_value = self._hub.read_io(self._io_name)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return technical hardware attributes for the entity."""
        pt = getattr(self._device, "producttype", 0)
        pinfo = REVPI_PRODUCT_TYPES.get(pt, {})
        return {
            "module": getattr(self._device, "name", "unknown"),
            "module_type": pinfo.get("model", f"RevPi Type {pt}"),
            "module_position": getattr(self._device, "position", None),
            "io_name": self._io_name,
            "channel_type": "counter_input",
        }


class RevPiGeneralSensor(SensorEntity):
    """General integer input channel."""

    _attr_should_poll = True
    _attr_has_entity_name = False

    def __init__(self, hub: RevPiHub, device: Any, io_name: str) -> None:
        """Initialize the general sensor."""
        self._hub = hub
        self._device = device
        self._io_name = io_name
        self._attr_unique_id = io_name
        self._attr_name = io_name
        self._attr_device_info = hub.get_device_info(device)
        self._attr_native_value = hub.read_io(io_name)

    def update(self) -> None:
        """Update value."""
        self._attr_native_value = self._hub.read_io(self._io_name)


class RevPiCpuTempSensor(SensorEntity):
    """SoC Temperature of the Revolution Pi."""

    _attr_should_poll = True
    _attr_has_entity_name = False
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_native_unit_of_measurement = "°C"

    def __init__(self, hub: RevPiHub, device: Any) -> None:
        """Initialize CPU temperature sensor."""
        self._hub = hub
        self._device = device
        self._attr_unique_id = f"{hub.base_identifier}_cpu_temp"
        self._attr_name = "RevPi CPU Temperature"
        self._attr_device_info = hub.get_device_info(device)
        self._attr_native_value = self._read_temp()

    def _read_temp(self) -> float | None:
        """Read temperature from sysfs."""
        temp_path = "/sys/class/thermal/thermal_zone0/temp"
        if os.path.exists(temp_path):
            try:
                with open(temp_path, "r", encoding="utf-8") as fp:
                    return round(float(fp.read().strip()) / 1000.0, 1)
            except Exception:
                pass
        return None

    def update(self) -> None:
        """Update CPU temperature."""
        self._attr_native_value = self._read_temp()


class RevPiTopologySensor(SensorEntity):
    """Diagnostic sensor reporting detected module topology and channel distribution."""

    _attr_should_poll = False
    _attr_has_entity_name = False
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:developer-board"

    def __init__(self, hub: RevPiHub, base_device: Any) -> None:
        """Initialize system topology sensor."""
        self._hub = hub
        self._device = base_device
        self._attr_unique_id = f"{hub.base_identifier}_topology"
        self._attr_name = "RevPi System Topology"
        self._attr_device_info = hub.get_device_info(base_device)

    @property
    def native_value(self) -> str:
        """Return module count summary."""
        devs = self._hub.get_target_devices()
        return f"{len(devs)} módulos detectados"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return detailed hardware module tree."""
        modules = []
        for dev in self._hub.get_target_devices():
            pt = getattr(dev, "producttype", 0)
            pinfo = REVPI_PRODUCT_TYPES.get(pt, {})
            inputs = [inp.name for inp in dev.get_inputs(export=True)]
            outputs = [out.name for out in dev.get_outputs(export=True)]
            modules.append({
                "module": dev.name,
                "model": pinfo.get("model", f"RevPi Type {pt}"),
                "position": getattr(dev, "position", None),
                "hw_revision": getattr(dev, "hw_revision", None) or getattr(dev, "hw", None),
                "sw_revision": getattr(dev, "sw_revision", None) or getattr(dev, "sw", None),
                "digital_inputs": [i for i in inputs if i.lower().startswith(("i_", "di_"))],
                "analog_inputs": [i for i in inputs if i.lower().startswith("ai_") or "analog" in i.lower()],
                "digital_outputs": [o for o in outputs if o.lower().startswith(("o_", "do_"))],
                "analog_outputs": [o for o in outputs if o.lower().startswith("ao_") or "analog" in o.lower()],
                "pwm_outputs": [o for o in outputs if "pwm" in o.lower()],
            })

        return {
            "base_device": getattr(self._device, "name", "cpu"),
            "module_count": len(modules),
            "modules": modules,
        }
