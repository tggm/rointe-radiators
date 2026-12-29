"""Tests for the Rointe binary sensor platform."""

from collections.abc import Generator
from typing import Any
from unittest.mock import patch

import pytest
from pytest_homeassistant.common import MockConfigEntry, snapshot_platform
from syrupy.assertion import SnapshotAssertion

from homeassistant.const import STATE_OFF, STATE_ON, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from . import setup_integration


@pytest.fixture(autouse=True)
def binary_sensor_only() -> Generator[None]:
    """Only set up the binary sensor platform."""
    with patch("custom_components.rointe.PLATFORMS", [Platform.BINARY_SENSOR]):
        yield


@pytest.mark.usefixtures("mock_rointe_api")
async def test_binary_sensors(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    snapshot: SnapshotAssertion,
) -> None:
    """Test the binary sensors, only for radiators that report the field."""
    await setup_integration(hass, mock_config_entry)

    await snapshot_platform(hass, entity_registry, snapshot, mock_config_entry.entry_id)
    assert hass.states.get("binary_sensor.office_open_window") is None


@pytest.mark.parametrize(
    ("detection", "status", "state"),
    [
        pytest.param(True, True, STATE_ON, id="open"),
        pytest.param(True, False, STATE_OFF, id="closed"),
        pytest.param(False, True, STATE_OFF, id="old_status_detection_off"),
        pytest.param(False, False, STATE_OFF, id="detection_off"),
    ],
)
@pytest.mark.usefixtures("mock_rointe_api")
async def test_open_window(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    device_data: dict[str, dict[str, Any]],
    detection: bool,
    status: bool,
    state: str,
) -> None:
    """An open window only shows while open window detection is on."""
    device_data["device-1"]["data"].update(
        {"windows_open_mode": detection, "windows_open_status": status}
    )

    await setup_integration(hass, mock_config_entry)

    assert hass.states.get("binary_sensor.bedroom_open_window").state == state


@pytest.mark.parametrize(
    ("field", "entity_id"),
    [
        pytest.param(
            "error_heating", "binary_sensor.bedroom_heating_error", id="heating"
        ),
        pytest.param("error_low_wifi", "binary_sensor.bedroom_weak_wi_fi", id="wifi"),
        pytest.param(
            "error_temperature_probe",
            "binary_sensor.bedroom_temperature_probe_error",
            id="probe",
        ),
    ],
)
@pytest.mark.usefixtures("mock_rointe_api")
async def test_errors(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    device_data: dict[str, dict[str, Any]],
    field: str,
    entity_id: str,
) -> None:
    """An error flag turns on its problem sensor."""
    device_data["device-1"]["data"][field] = True

    await setup_integration(hass, mock_config_entry)

    assert hass.states.get(entity_id).state == STATE_ON
