"""Hub and coordinator for Kunbus Revolution Pi hardware."""
from __future__ import annotations

import logging
import os
from typing import Any, Callable

import inspect
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo

try:
    from homeassistant.helpers.device_registry import DeviceRegistry
    _SUPPORTS_SERIAL_NUMBER = "serial_number" in inspect.signature(DeviceRegistry.async_get_or_create).parameters
except Exception:
    _SUPPORTS_SERIAL_NUMBER = False

from .const import (
    DOMAIN,
    MANUFACTURER,
    REVPI_PRODUCT_TYPES,
    DEFAULT_CONFIG_RSC,
    FALLBACK_CONFIG_RSC,
)

import ctypes
import fcntl
from pathlib import Path

_LOGGER = logging.getLogger(__name__)

KB_GET_DEVICE_INFO_LIST = (ord("K") << 8) | 13
KB_UPDATE_DEVICE_FIRMWARE = (ord("K") << 8) | 19


class SDeviceInfo(ctypes.Structure):
    """C structure matching Revolution Pi kernel driver SDeviceInfoStr."""

    _fields_ = [
        ("i8uAddress", ctypes.c_uint8),
        ("padding1", ctypes.c_uint8 * 3),
        ("i32uSerialnumber", ctypes.c_uint32),
        ("i16uModuleType", ctypes.c_uint16),
        ("i16uHW_Revision", ctypes.c_uint16),
        ("i16uSW_Major", ctypes.c_uint16),
        ("i16uSW_Minor", ctypes.c_uint16),
        ("i32uSVN_Revision", ctypes.c_uint32),
        ("i16uInputLength", ctypes.c_uint16),
        ("i16uOutputLength", ctypes.c_uint16),
        ("i16uConfigLength", ctypes.c_uint16),
        ("i16uBaseOffset", ctypes.c_uint16),
        ("i16uInputOffset", ctypes.c_uint16),
        ("i16uOutputOffset", ctypes.c_uint16),
        ("i16uConfigOffset", ctypes.c_uint16),
        ("i16uFirstEntry", ctypes.c_uint16),
        ("i16uEntries", ctypes.c_uint16),
        ("i8uModuleState", ctypes.c_uint8),
        ("i8uActive", ctypes.c_uint8),
        ("i8uReserve", ctypes.c_uint8 * 30),
    ]


def _resolve_config_rsc(requested_path: str | None) -> str | None:
    """Resolve config.rsc path, falling back to standard paths if available."""
    if requested_path and os.path.isfile(requested_path):
        return requested_path
    if os.path.isfile(DEFAULT_CONFIG_RSC):
        return DEFAULT_CONFIG_RSC
    if os.path.isfile(FALLBACK_CONFIG_RSC):
        return FALLBACK_CONFIG_RSC
    return requested_path


class RevPiHub:
    """Manages the RevPiModIO instance, lifecycle, and device topology."""

    def __init__(
        self,
        hass: HomeAssistant,
        config_rsc: str | None = None,
        procimg: str | None = None,
        device_names: list[str] | None = None,
        entry_id: str | None = None,
    ) -> None:
        """Initialize the RevPi Hub."""
        self.hass = hass
        self.config_rsc = _resolve_config_rsc(config_rsc)
        self.procimg = procimg
        self.device_names = [d.strip() for d in device_names] if device_names else None
        self.entry_id = entry_id or "yaml"
        self.rpi = None
        self._base_device = None
        self._devices_map: dict[str, Any] = {}
        self._callbacks: dict[str, list[Callable]] = {}
        self._hardware_devices: dict[int, dict[str, Any]] = {}

    def setup_sync(self) -> None:
        """Synchronously initialize revpimodio2 (to be run in executor)."""
        import revpimodio2

        kwargs: dict[str, Any] = {
            "autorefresh": True,
            "shared_procimg": True,
        }
        if self.config_rsc:
            kwargs["configrsc"] = self.config_rsc
        if self.procimg:
            kwargs["procimg"] = self.procimg

        _LOGGER.info(
            "Initializing RevPiModIO with config_rsc=%s, procimg=%s",
            self.config_rsc,
            self.procimg,
        )

        try:
            self.rpi = revpimodio2.RevPiModIO(**kwargs)
        except Exception as err:
            _LOGGER.error("Failed to initialize RevPiModIO: %s", err)
            raise

        # Start non-blocking worker thread
        self.rpi.mainloop(blocking=False)
        self._discover_devices()

    def _discover_devices(self) -> None:
        """Analyze devices and build module topology."""
        self._devices_map.clear()
        self.refresh_hardware_devices()
        base_dev = None

        for dev in self.rpi.device:
            name = dev.name
            self._devices_map[name] = dev

            pt = getattr(dev, "producttype", None) or getattr(dev, "type", 0)
            pinfo = REVPI_PRODUCT_TYPES.get(pt, {})

            # Check if this is the base CPU module (Connect, Core, Flat, Compact)
            dev_type_str = str(getattr(dev, "type", "")).upper()
            if pinfo.get("category") == "base" or "BASE" in dev_type_str or name == "cpu":
                if base_dev is None:
                    base_dev = dev

        if base_dev is None and len(self.rpi.device) > 0:
            base_dev = self.rpi.device[0]

        self._base_device = base_dev
        _LOGGER.info(
            "Discovered %d RevPi devices. Base module: %s (Type: %s)",
            len(self._devices_map),
            getattr(base_dev, "name", "unknown"),
            getattr(base_dev, "producttype", "unknown"),
        )

    @property
    def base_device(self) -> Any | None:
        """Return the base CPU module."""
        return self._base_device

    @property
    def base_identifier(self) -> str:
        """Return a persistent unique identifier for the base unit."""
        if self._base_device:
            sn = getattr(self._base_device, "serial", None)
            if sn:
                return f"revpi_{sn}"
            guid = getattr(self._base_device, "guid", None)
            if guid:
                return f"revpi_{guid[:8]}"
            return f"revpi_{self._base_device.name}"
        return f"revpi_{self.entry_id}"

    def get_target_devices(self) -> list[Any]:
        """Return the list of devices matching the filter, or all physical modules."""
        if self.device_names:
            target = []
            for name in self.device_names:
                if name in self._devices_map:
                    target.append(self._devices_map[name])
                else:
                    _LOGGER.warning("Configured device '%s' not found in PiCtory", name)
            return target

        # Return all non-virtual devices
        result = []
        for dev in self.rpi.device:
            pt = getattr(dev, "producttype", 0)
            pinfo = REVPI_PRODUCT_TYPES.get(pt, {})
            if pinfo.get("category") != "virtual":
                result.append(dev)
        return result

    def get_module_io_inventory(self, dev: Any) -> dict[str, list[dict[str, Any]]]:
        """Discover and classify all exported IOs for a device.

        Categorizes IOs into 'switches', 'binary_sensors', 'sensors', and 'numbers',
        taking into account PiCtory Export flags and MIO configurable DIO modes.
        """
        import revpimodio2

        result: dict[str, list[dict[str, Any]]] = {
            "switches": [],
            "binary_sensors": [],
            "sensors": [],
            "numbers": [],
        }

        if not self.rpi:
            return result

        pt = getattr(dev, "producttype", 0)
        is_mio = (pt == 118)

        mio_modes: dict[int, int] = {}
        mio_mode_names = {
            0: "digitalIn",
            1: "pulseIn",
            2: "pwmIn",
            3: "digitalOut",
            4: "pulseOut",
            5: "pwmOut",
        }

        if is_mio:
            for ch in range(1, 5):
                mode_io = getattr(self.rpi.io, f"IO_Mode_{ch}", None)
                mio_modes[ch] = mode_io.value if mode_io is not None else 0

        # Gather all candidate IO objects for this device
        candidate_ios: list[Any] = []
        seen: set[str] = set()

        # 1. Direct attributes on rpi.io
        for name, io in self.rpi.io.__dict__.items():
            if isinstance(io, revpimodio2.io.IOBase) and getattr(io, "_parentdevice", None) == dev:
                if not name.startswith("Reserved") and not name.startswith("__"):
                    if io.name not in seen:
                        seen.add(io.name)
                        candidate_ios.append(io)

        # 2. Device IO list fallback
        for io in dev.get_allios():
            if io.name not in seen and not io.name.startswith("Reserved"):
                seen.add(io.name)
                candidate_ios.append(io)

        for io in candidate_ios:
            if not getattr(io, "export", False):
                continue

            io_type = io.type  # 300=input, 301=output, 302=mem
            is_int = isinstance(io, revpimodio2.io.IntIO)

            # Check if this IO belongs to MIO configurable DIO channels 1-4
            dio_ch = None
            if is_mio:
                for ch in range(1, 5):
                    if io.name in (f"DO_{ch}", f"PwmDutycycle_{ch}", f"ReservedDO_{ch}") or (
                        getattr(io, "address", -1) == 0 and getattr(io, "_bitaddress", -1) == ch - 1
                    ):
                        dio_ch = ch
                        break

            if is_mio and dio_ch is not None:
                mode = mio_modes.get(dio_ch, 0)
                mode_str = mio_mode_names.get(mode, str(mode))
                meta = {
                    "dio_channel": dio_ch,
                    "hardware_mode": mode_str,
                }

                if io_type == 301:  # Output
                    if mode == 3 and not is_int:  # digitalOut
                        result["switches"].append({"io": io, "meta": meta})
                    elif mode == 5 and is_int:  # pwmOut
                        result["numbers"].append({"io": io, "meta": meta})
                    else:
                        _LOGGER.debug(
                            "Skipping MIO output %s: channel %d mode is %s",
                            io.name,
                            dio_ch,
                            mode_str,
                        )
                elif io_type == 300:  # Input
                    if mode in (0, 1) and not is_int:  # digitalIn / pulseIn
                        result["binary_sensors"].append({"io": io, "meta": meta})
                    else:
                        _LOGGER.debug(
                            "Skipping MIO input %s: channel %d mode is %s",
                            io.name,
                            dio_ch,
                            mode_str,
                        )
                continue

            # Standard IOs or fixed channels on MIO / DIO / DO / DI / AIO
            meta = {}
            if io_type == 301:  # Output
                if is_int:
                    result["numbers"].append({"io": io, "meta": meta})
                else:
                    result["switches"].append({"io": io, "meta": meta})
            elif io_type == 300:  # Input
                if is_int:
                    result["sensors"].append({"io": io, "meta": meta})
                else:
                    result["binary_sensors"].append({"io": io, "meta": meta})

        return result

    def get_device_info(self, dev: Any) -> DeviceInfo:
        """Generate Home Assistant DeviceInfo for a given module."""
        is_base = (dev == self._base_device)
        pt = getattr(dev, "producttype", 0)
        pinfo = REVPI_PRODUCT_TYPES.get(pt, {})
        model_name = pinfo.get("model", f"RevPi Type {pt}")

        position = getattr(dev, "position", None)
        hw_info = self._hardware_devices.get(position, {}) if position is not None else {}

        hw_rev = hw_info.get("hw_rev") or getattr(dev, "hw_revision", None) or getattr(dev, "hw", None)
        sw_rev = hw_info.get("sw_version") or getattr(dev, "sw_revision", None) or getattr(dev, "sw", None)
        serial = hw_info.get("serial") or getattr(dev, "serial", None)

        if is_base:
            device_ident = f"{self.base_identifier}_base"
            dev_name = f"{model_name} ({dev.name})"
            via_device = None
            suggested_area = "RevPi CPU"
        else:
            device_ident = f"{self.base_identifier}_{dev.name}"
            dev_name = f"{model_name} ({dev.name})"
            via_device = (DOMAIN, f"{self.base_identifier}_base")
            suggested_area = f"RevPi {dev.name.upper()}"

        info = DeviceInfo(
            identifiers={(DOMAIN, device_ident)},
            name=dev_name,
            manufacturer=MANUFACTURER,
            model=f"{model_name} (Pos: {position})" if position else model_name,
            hw_version=str(hw_rev) if hw_rev else None,
            sw_version=str(sw_rev) if sw_rev else None,
            via_device=via_device,
            suggested_area=suggested_area,
        )
        if _SUPPORTS_SERIAL_NUMBER and serial:
            info["serial_number"] = str(serial)

        return info

    def register_io_callback(self, io_name: str, callback: Callable[[Any], None]) -> None:
        """Register an event callback for an IO pin, dispatched to HA event loop."""
        if io_name not in self._callbacks:
            self._callbacks[io_name] = []

            def _thread_event_handler(name: str, value: Any) -> None:
                # Dispatch execution onto Home Assistant main event loop thread-safely
                for cb in self._callbacks.get(name, []):
                    self.hass.loop.call_soon_threadsafe(cb, value)

            try:
                self.rpi.io[io_name].reg_event(_thread_event_handler)
                _LOGGER.debug("Registered reg_event on %s", io_name)
            except Exception as err:
                _LOGGER.warning("Could not register reg_event on %s: %s", io_name, err)

        if callback not in self._callbacks[io_name]:
            self._callbacks[io_name].append(callback)

    def unregister_io_callback(self, io_name: str, callback: Callable[[Any], None]) -> None:
        """Unregister an event callback."""
        if io_name in self._callbacks and callback in self._callbacks[io_name]:
            self._callbacks[io_name].remove(callback)

    def read_io(self, io_name: str) -> Any:
        """Read current IO value directly in O(1)."""
        if self.rpi and io_name in self.rpi.io:
            return self.rpi.io[io_name].value
        return None

    def write_io(self, io_name: str, value: Any) -> None:
        """Write an IO value directly in O(1)."""
        if self.rpi and io_name in self.rpi.io:
            _LOGGER.debug("Writing %s = %s", io_name, value)
            self.rpi.io[io_name].value = value
        else:
            _LOGGER.warning("Cannot write to unknown IO pin: %s", io_name)

    def stop(self) -> None:
        """Gracefully stop mainloop and release kernel driver /dev/piControl0."""
        if self.rpi:
            _LOGGER.info("Stopping RevPiModIO mainloop and releasing piControl0")
            try:
                self.rpi.exit()
            except Exception as err:
                _LOGGER.warning("Error during RevPiModIO exit: %s", err)
            self.rpi = None

    def refresh_hardware_devices(self) -> None:
        """Refresh low-level hardware device info from /dev/piControl0 ioctl."""
        self._hardware_devices = self.get_hardware_device_info_list()

    def get_hardware_device_info_list(self) -> dict[int, dict[str, Any]]:
        """Query low-level hardware device info from /dev/piControl0 ioctl."""
        devs_info: dict[int, dict[str, Any]] = {}
        proc_dev = self.procimg or "/dev/piControl0"
        if not Path(proc_dev).exists():
            return devs_info

        try:
            dev_array = (SDeviceInfo * 64)()
            with open(proc_dev, "rb", buffering=0) as f:
                cnt = fcntl.ioctl(f.fileno(), KB_GET_DEVICE_INFO_LIST, dev_array)
                for i in range(cnt):
                    d = dev_array[i]
                    devs_info[d.i8uAddress] = {
                        "address": d.i8uAddress,
                        "serial": d.i32uSerialnumber,
                        "product_type": d.i16uModuleType,
                        "hw_rev": d.i16uHW_Revision,
                        "sw_major": d.i16uSW_Major,
                        "sw_minor": d.i16uSW_Minor,
                        "sw_version": f"{d.i16uSW_Major}.{d.i16uSW_Minor}",
                        "active": bool(d.i8uActive),
                    }
        except Exception as err:
            _LOGGER.debug("Could not query KB_GET_DEVICE_INFO_LIST ioctl: %s", err)

        return devs_info

    def get_hardware_device_by_address(self, address: int) -> dict[str, Any] | None:
        """Return hardware details for a specific module address."""
        return self._hardware_devices.get(address)

    def get_latest_firmware_version(self, product_type: int, hw_rev: int = 1) -> str | None:
        """Find and parse the latest firmware version available in firmware directories."""
        firmware_dirs = [
            Path("/config/revpi/firmware"),
            Path("/lib/firmware/revpi"),
        ]
        fw_filename = f"fw_{product_type:05d}_{hw_rev:03d}.fwu"

        for fdir in firmware_dirs:
            fw_path = fdir / fw_filename
            if fw_path.is_file():
                try:
                    with open(fw_path, "rb") as f:
                        data = f.read()
                    idx = data.find(b"KB_SW_REV")
                    if idx != -1:
                        maj = data[idx + 9]
                        min_ = int.from_bytes(data[idx + 10:idx + 12], "little")
                        return f"{maj}.{min_}"
                except Exception as err:
                    _LOGGER.warning("Error reading firmware file %s: %s", fw_path, err)

        # Fallback to official known product firmware releases catalog
        known = {
            71: "1.1", 73: "1.1", 74: "1.2", 75: "1.2", 77: "1.0",
            79: "1.2", 81: "1.0", 82: "1.1", 92: "1.0", 93: "1.3",
            96: "1.5", 97: "1.5", 98: "1.5", 100: "1.0", 103: "1.4",
            118: "1.0",
        }
        return known.get(product_type)

    def update_device_firmware(self, address: int) -> int:
        """Flash firmware for a module via KB_UPDATE_DEVICE_FIRMWARE ioctl."""
        proc_dev = self.procimg or "/dev/piControl0"
        if not Path(proc_dev).exists():
            raise FileNotFoundError(f"Hardware device {proc_dev} not available")

        _LOGGER.warning("Initiating hardware firmware update for module at address %d...", address)
        buf = bytearray(ctypes.c_uint32(address))
        with open(proc_dev, "rb", buffering=0) as f:
            ret = fcntl.ioctl(f.fileno(), KB_UPDATE_DEVICE_FIRMWARE, buf)

        _LOGGER.info("Firmware update ioctl for address %d returned %d", address, ret)
        return ret
