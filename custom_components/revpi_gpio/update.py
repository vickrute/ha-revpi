"""Support for Revolution Pi module firmware updates."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.update import (
    UpdateDeviceClass,
    UpdateEntity,
    UpdateEntityFeature,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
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
    """Set up update entities from a config entry."""
    hub: RevPiHub = hass.data[DOMAIN][entry.entry_id]
    await _async_setup_entities(hub, async_add_entities)


async def async_setup_platform(
    hass: HomeAssistant,
    config: ConfigType,
    async_add_entities: AddEntitiesCallback,
    discovery_info: DiscoveryInfoType | None = None,
) -> None:
    """Set up update entities from legacy YAML."""
    hass.data.setdefault(DOMAIN, {})
    hub: RevPiHub | None = hass.data[DOMAIN].get("hub")
    if hub is not None:
        await _async_setup_entities(hub, async_add_entities)


async def _async_setup_entities(
    hub: RevPiHub,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Discover connected expansion modules and add update entities."""
    entities: list[RevPiModuleUpdateEntity] = []

    for dev in hub.get_target_devices():
        pt = getattr(dev, "producttype", None) or getattr(dev, "type", 0)
        pinfo = REVPI_PRODUCT_TYPES.get(pt, {})
        position = getattr(dev, "position", 0)

        # Firmware updates apply to physical expansion IO modules on PiBridge
        if pinfo.get("category") == "io" and position > 0:
            hw_info = hub.get_hardware_device_by_address(position) or {}
            entities.append(RevPiModuleUpdateEntity(hub, dev, position, pt, hw_info))

    _LOGGER.info("Discovered %d RevPi module update entities", len(entities))
    async_add_entities(entities)


class RevPiModuleUpdateEntity(UpdateEntity):
    """Representation of a Revolution Pi module firmware update entity."""

    _attr_has_entity_name = True
    _attr_device_class = UpdateDeviceClass.FIRMWARE
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_supported_features = (
        UpdateEntityFeature.INSTALL | UpdateEntityFeature.PROGRESS
    )

    def __init__(
        self,
        hub: RevPiHub,
        device: Any,
        address: int,
        product_type: int,
        hw_info: dict[str, Any],
    ) -> None:
        """Initialize the update entity."""
        self._hub = hub
        self._device = device
        self._address = address
        self._product_type = product_type
        self._hw_info = hw_info

        self._attr_unique_id = f"revpi_{device.name}_firmware"
        self._attr_name = "Firmware"
        self._attr_device_info = hub.get_device_info(device)

        sw_ver = hw_info.get("sw_version")
        self._attr_installed_version = sw_ver if sw_ver else None
        hw_rev = hw_info.get("hw_rev", 1)
        self._attr_latest_version = hub.get_latest_firmware_version(product_type, hw_rev)
        self._attr_release_summary = (
            f"Firmware oficial KUNBUS para módulo {device.name.upper()} (Dirección PiBridge {address})"
        )

    async def async_update(self) -> None:
        """Refresh installed and available firmware versions."""
        await self.hass.async_add_executor_job(self._hub.refresh_hardware_devices)
        hw_info = self._hub.get_hardware_device_by_address(self._address)
        if hw_info:
            self._hw_info = hw_info
            self._attr_installed_version = hw_info.get("sw_version")
            hw_rev = hw_info.get("hw_rev", 1)
            self._attr_latest_version = self._hub.get_latest_firmware_version(
                self._product_type, hw_rev
            )

    async def async_install(
        self, version: str | None, backup: bool, **kwargs: Any
    ) -> None:
        """Install firmware update on the hardware module via PiBridge ioctl."""
        _LOGGER.warning(
            "Flasheando firmware del módulo RevPi %s (Dirección %d)...",
            self._device.name,
            self._address,
        )
        self._attr_in_progress = True
        self.async_write_ha_state()

        try:
            ret = await self.hass.async_add_executor_job(
                self._hub.update_device_firmware, self._address
            )
            if ret < 0:
                raise HomeAssistantError(
                    f"Fallo durante la actualización de firmware del módulo {self._device.name} (código {ret})"
                )

            # Refresh hardware status
            await self.async_update()
            _LOGGER.info("Firmware de %s actualizado correctamente", self._device.name)
        except Exception as err:
            _LOGGER.error("Error al actualizar firmware de %s: %s", self._device.name, err)
            raise HomeAssistantError(str(err)) from err
        finally:
            self._attr_in_progress = False
            self.async_write_ha_state()

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return technical hardware attributes."""
        attrs: dict[str, Any] = {
            "pibridge_address": self._address,
            "product_type": self._product_type,
            "module_name": self._device.name,
        }
        if self._hw_info:
            attrs["hardware_revision"] = self._hw_info.get("hw_rev")
            attrs["serial_number"] = self._hw_info.get("serial")
            attrs["hardware_active"] = self._hw_info.get("active")
        return attrs
