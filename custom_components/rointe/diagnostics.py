"""Diagnostics support for Rointe."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from .const import CONF_INSTALLATION, CONF_PASSWORD, CONF_USERNAME
from .coordinator import RointeConfigEntry

TO_REDACT = {
    CONF_USERNAME,
    CONF_PASSWORD,
    CONF_INSTALLATION,
    "email",
    "installation",
    "installation_id",
    "ip",
    "mac",
    "serialNumber",
    "serialnumber",
    "serial_number",
    "ssid",
    # The PIN of the control panel's user mode.
    "um_password",
    "user",
    "userid",
    "user_id",
}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: RointeConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    device_manager = entry.runtime_data.device_manager

    return {
        "entry": async_redact_data(dict(entry.data), TO_REDACT),
        "devices": {
            device_id: {
                "raw": async_redact_data(
                    device_manager.raw_device_data.get(device_id, {}), TO_REDACT
                ),
                "energy": _energy_data(device),
                "hass_available": device.hass_available,
            }
            for device_id, device in device_manager.rointe_devices.items()
        },
    }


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
