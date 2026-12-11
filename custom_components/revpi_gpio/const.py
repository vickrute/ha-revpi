"""Constants for the Revolution Pi GPIO integration."""
from homeassistant.const import Platform

DOMAIN = "revpi_gpio"

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.SWITCH,
    Platform.SENSOR,
    Platform.NUMBER,
    Platform.UPDATE,
]

CONF_CONFIG_RSC = "config_rsc"
CONF_DEVICE_NAMES = "device_names"
CONF_PROCIMG = "procimg"
CONF_AUTODISCOVERY = "autodiscovery"

DEFAULT_CONFIG_RSC = "/config/revpi/config.rsc"
FALLBACK_CONFIG_RSC = "/etc/revpi/config.rsc"
MANUFACTURER = "KUNBUS GmbH"

# Known Revolution Pi hardware types
REVPI_PRODUCT_TYPES = {
    95: {"name": "Revolution Pi Core", "model": "RevPi Core", "category": "base"},
    96: {"name": "Revolution Pi DIO", "model": "RevPi DIO", "category": "io"},
    97: {"name": "Revolution Pi DI", "model": "RevPi DI", "category": "io"},
    98: {"name": "Revolution Pi DO", "model": "RevPi DO", "category": "io"},
    103: {"name": "Revolution Pi AIO", "model": "RevPi AIO", "category": "io"},
    104: {"name": "Revolution Pi Compact", "model": "RevPi Compact", "category": "base"},
    105: {"name": "Revolution Pi Connect", "model": "RevPi Connect", "category": "base"},
    109: {"name": "Revolution Pi Flat", "model": "RevPi Flat", "category": "base"},
    118: {"name": "Revolution Pi MIO", "model": "RevPi MIO", "category": "io"},
    134: {"name": "Revolution Pi Connect 4", "model": "RevPi Connect 4", "category": "base"},
    136: {"name": "Revolution Pi Core 4", "model": "RevPi Core 4", "category": "base"},
    24580: {"name": "ModbusRTU Master", "model": "ModbusRTU Master", "category": "virtual"},
    24581: {"name": "ModbusTCP Master", "model": "ModbusTCP Master", "category": "virtual"},
    24582: {"name": "ModbusTCP Slave", "model": "ModbusTCP Slave", "category": "virtual"},
}
