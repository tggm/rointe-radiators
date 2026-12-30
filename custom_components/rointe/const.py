"""Constants for the Rointe Heaters integration."""

from enum import StrEnum
import logging

from homeassistant.const import Platform

LOGGER = logging.getLogger(__package__)

DOMAIN = "rointe"
PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.CLIMATE,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
]
CONF_USERNAME = "rointe_username"
CONF_PASSWORD = "rointe_password"
CONF_PLATFORM = "rointe_platform"
CONF_INSTALLATION = "rointe_installation"

ROINTE_MANUFACTURER = "Rointe"

ROINTE_SUPPORTED_DEVICES = [
    "radiator",
    "towel",
    "therm",
    "radiatorb",
    "acs",
    "oval_towel",
]

RADIATOR_DEFAULT_TEMPERATURE = 20


class RointePreset(StrEnum):
    """Rointe radiators preset modes."""

    ECO = "eco"
    COMFORT = "comfort"
    ICE = "ice"
    NONE = "none"
    OFF = "off"


class RointeCommand(StrEnum):
    """Device commands."""

    SET_TEMP = "cmd_set_temp"
    SET_PRESET = "cmd_set_preset"
    SET_HVAC_MODE = "cmd_set_hvac_mode"
    TURN_ON = "cmd_turn_on"


class RointeOperationMode(StrEnum):
    """Device operation mode."""

    AUTO = "auto"
    MANUAL = "manual"
