"""Diagnostics support for Rointe."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import REDACTED, async_redact_data
from homeassistant.core import HomeAssistant

from .const import CONF_INSTALLATION, CONF_PASSWORD, CONF_USERNAME
from .coordinator import RointeConfigEntry

TO_REDACT = {
    CONF_USERNAME,
    CONF_PASSWORD,
    CONF_INSTALLATION,
}

# Without case or underscores: the names differ between Connect and Nexa.
PRIVATE_FIELDS = {
    "address",
    "bssid",
    "city",
    "debugserverpath",
    "email",
    "installation",
    "installationid",
    "ip",
    "latitude",
    "localid",
    "longitude",
    "mac",
    "macaddress",
    "password",
    "refreshtoken",
    "serial",
    "serialnumber",
    "ssid",
    "token",
    # The PIN of the control panel's user mode.
    "umpassword",
    "user",
    # Works as a password on Nexa.
    "userid",
    "wifissid",
    "zone",
    "zoneid",
}


def _redact(value: Any) -> Any:
    """Hide the private fields of a device, at any depth."""
    if isinstance(value, dict):
        return {
            key: REDACTED
            if item and str(key).lower().replace("_", "") in PRIVATE_FIELDS
            else _redact(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_redact(item) for item in value]
    return value


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: RointeConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    device_manager = entry.runtime_data.device_manager

    return {
        "entry": async_redact_data(dict(entry.data), TO_REDACT),
        # Numbered because the ID can be the serial number. Includes the devices
        # that are not supported or have invalid data.
        "devices": {
            f"device_{number}": _device_diagnostics(
                raw, device_manager.rointe_devices.get(device_id)
            )
            for number, (device_id, raw) in enumerate(
                sorted(device_manager.raw_device_data.items()), 1
            )
        },
    }


def _device_diagnostics(raw: dict[str, Any], device: Any) -> dict[str, Any]:
    """Return a device as sent by Rointe, and its state if it is supported."""
    diagnostics = {"raw": _redact(raw), "supported": device is not None}
    if device is not None:
        diagnostics["energy"] = _energy_data(device)
        diagnostics["hass_available"] = device.hass_available
    return diagnostics


def _energy_data(device: Any) -> dict[str, Any] | None:
    """Return the last energy reading of a device."""
    if (energy := device.energy_data) is None:
        return None

    return {
        "start": energy.start.isoformat(),
        "end": energy.end.isoformat(),
        "kwh": energy.kwh,
        "effective_power": energy.effective_power,
        "created": energy.created.isoformat(),
    }
