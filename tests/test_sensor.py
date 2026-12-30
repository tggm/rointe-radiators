"""Tests for the Rointe sensor platform."""

from collections.abc import Generator
from typing import Any
from unittest.mock import MagicMock, patch

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import MockConfigEntry, snapshot_platform
from rointesdk.rointe_api import ApiResponse
from syrupy.assertion import SnapshotAssertion

from custom_components.rointe.const import DOMAIN
from homeassistant.components.sensor import (
    ATTR_LAST_RESET,
    ATTR_STATE_CLASS,
    SensorDeviceClass,
    SensorStateClass,
)
from homeassistant.const import (
    ATTR_DEVICE_CLASS,
    ATTR_FRIENDLY_NAME,
    ATTR_UNIT_OF_MEASUREMENT,
    STATE_UNKNOWN,
    Platform,
    UnitOfEnergy,
    UnitOfPower,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er

from . import setup_integration

BEDROOM_TEMPERATURE = "sensor.bedroom_current_temperature"
BEDROOM_ENERGY = "sensor.bedroom_energy_consumption"
BEDROOM_POWER = "sensor.bedroom_average_power_last_hour"
OFFICE_HEATING_ELEMENT = "sensor.office_heating_element"
OFFICE_TEMPERATURE = "sensor.office_current_temperature"


@pytest.fixture(autouse=True)
def sensor_platform_only() -> Generator[None]:
    """Only set up the sensor platform."""
    with patch("custom_components.rointe.PLATFORMS", [Platform.SENSOR]):
        yield


@pytest.mark.usefixtures("mock_rointe_api")
async def test_sensors(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    snapshot: SnapshotAssertion,
) -> None:
    """Test the sensor entities."""
    await setup_integration(hass, mock_config_entry)

    await snapshot_platform(hass, entity_registry, snapshot, mock_config_entry.entry_id)


@pytest.mark.usefixtures("mock_rointe_api")
async def test_temperature_sensor(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """The temperature sensor reports the probe temperature."""
    await setup_integration(hass, mock_config_entry)

    state = hass.states.get(BEDROOM_TEMPERATURE)
    assert state.state == "21.5"
    assert state.attributes[ATTR_FRIENDLY_NAME] == "bedroom Current temperature"
    assert state.attributes[ATTR_DEVICE_CLASS] == SensorDeviceClass.TEMPERATURE
    assert state.attributes[ATTR_UNIT_OF_MEASUREMENT] == UnitOfTemperature.CELSIUS
    assert state.attributes[ATTR_STATE_CLASS] == SensorStateClass.MEASUREMENT
    assert ATTR_LAST_RESET not in state.attributes


@pytest.mark.usefixtures("mock_rointe_api")
async def test_energy_sensor(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    entity_registry: er.EntityRegistry,
) -> None:
    """The energy sensor reports the last hourly record."""
    await setup_integration(hass, mock_config_entry)

    state = hass.states.get(BEDROOM_ENERGY)
    assert state.state == "0.6229"
    assert state.attributes[ATTR_FRIENDLY_NAME] == "bedroom Energy consumption"
    assert state.attributes[ATTR_DEVICE_CLASS] == SensorDeviceClass.ENERGY
    assert state.attributes[ATTR_UNIT_OF_MEASUREMENT] == UnitOfEnergy.KILO_WATT_HOUR
    assert state.attributes[ATTR_STATE_CLASS] == SensorStateClass.TOTAL
    assert state.attributes[ATTR_LAST_RESET] == "2026-01-21T10:00:00"

    entity_entry = entity_registry.async_get(BEDROOM_ENERGY)
    assert entity_entry.options["sensor"]["suggested_display_precision"] == 3


@pytest.mark.usefixtures("mock_rointe_api")
async def test_power_sensor(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """The power sensor reports the average power of the last hour."""
    await setup_integration(hass, mock_config_entry)

    state = hass.states.get(BEDROOM_POWER)
    assert state.state == "675.5617"
    assert state.attributes[ATTR_FRIENDLY_NAME] == "bedroom Average power (last hour)"
    assert state.attributes[ATTR_DEVICE_CLASS] == SensorDeviceClass.POWER
    assert state.attributes[ATTR_UNIT_OF_MEASUREMENT] == UnitOfPower.WATT
    assert state.attributes[ATTR_STATE_CLASS] == SensorStateClass.MEASUREMENT
    assert ATTR_LAST_RESET not in state.attributes


@pytest.mark.parametrize(
    "energy_response",
    [
        pytest.param(ApiResponse(False, None, "No energy data"), id="api_error"),
        pytest.param(ApiResponse(True, None, None), id="no_data"),
    ],
)
async def test_energy_sensors_without_energy_stats(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_rointe_api: MagicMock,
    energy_response: ApiResponse,
) -> None:
    """Energy sensors are unknown when there are no energy stats."""
    mock_rointe_api.get_latest_energy_stats.return_value = energy_response

    await setup_integration(hass, mock_config_entry)

    energy_state = hass.states.get(BEDROOM_ENERGY)
    assert energy_state.state == STATE_UNKNOWN
    assert ATTR_LAST_RESET not in energy_state.attributes
    assert hass.states.get(BEDROOM_POWER).state == STATE_UNKNOWN
    assert hass.states.get(BEDROOM_TEMPERATURE).state == "21.5"


@pytest.mark.parametrize(
    ("status_warming", "state"),
    [
        pytest.param(0, "idle", id="idle"),
        pytest.param(1, "full_power", id="full_power"),
        pytest.param(2, "fuzzy_logic", id="fuzzy_logic"),
        pytest.param(7, STATE_UNKNOWN, id="unknown_value"),
    ],
)
@pytest.mark.usefixtures("mock_rointe_api")
async def test_heating_element_sensor(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    device_data: dict[str, dict[str, Any]],
    status_warming: int,
    state: str,
) -> None:
    """The heating element sensor shows the radiator's status_warming."""
    device_data["device-2"]["data"]["status_warming"] = status_warming

    await setup_integration(hass, mock_config_entry)

    assert hass.states.get(OFFICE_HEATING_ELEMENT).state == state


@pytest.mark.usefixtures("mock_rointe_api")
async def test_no_heating_element_sensor(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    device_data: dict[str, dict[str, Any]],
) -> None:
    """Radiators that don't report status_warming get no heating element sensor."""
    del device_data["device-2"]["data"]["status_warming"]

    await setup_integration(hass, mock_config_entry)

    assert hass.states.get(OFFICE_HEATING_ELEMENT) is None
    assert hass.states.get(OFFICE_TEMPERATURE) is not None


@pytest.mark.parametrize(
    ("overrides", "state"),
    [
        pytest.param({"mode": "auto", "power": True}, "eco", id="local_hour"),
        pytest.param(
            {"mode": "auto", "power": True, "schedule": ["C" * 24] * 7},
            "comfort",
            id="comfort",
        ),
        pytest.param(
            {"mode": "auto", "power": True, "schedule": ["O" * 24] * 7},
            "off",
            id="off",
        ),
        pytest.param({"mode": "manual", "power": True}, "not_in_use", id="manual"),
        pytest.param({"mode": "auto", "power": False}, "not_in_use", id="turned_off"),
    ],
)
@pytest.mark.usefixtures("mock_rointe_api")
async def test_schedule_period(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    device_data: dict[str, dict[str, Any]],
    freezer: FrozenDateTimeFactory,
    overrides: dict[str, Any],
    state: str,
) -> None:
    """The schedule period follows the local hour, only in auto mode."""
    # 16:30 in the test time zone (US/Pacific): eco. In UTC it would be off.
    freezer.move_to("2026-01-22 00:30:00+00:00")
    device_data["device-2"]["data"].update(overrides)

    await setup_integration(hass, mock_config_entry)

    assert hass.states.get("sensor.office_schedule_period").state == state


@pytest.mark.parametrize(
    ("nominal_power", "model", "state"),
    [
        pytest.param(1210, "D-Series Radiator (1210 W)", "1210", id="reported"),
        pytest.param(0, "D-Series Radiator", None, id="unknown"),
    ],
)
@pytest.mark.usefixtures("mock_rointe_api")
async def test_nominal_power(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    device_data: dict[str, dict[str, Any]],
    device_registry: dr.DeviceRegistry,
    nominal_power: int,
    model: str,
    state: str | None,
) -> None:
    """The nominal power is a sensor and part of the model, unless it is 0."""
    device_data["device-2"]["data"]["nominal_power"] = nominal_power

    await setup_integration(hass, mock_config_entry)

    device = device_registry.async_get_device_by_identifier(
        (DOMAIN, "device-2"), mock_config_entry.entry_id
    )
    assert device.model == model
    sensor = hass.states.get("sensor.office_nominal_power")
    assert getattr(sensor, "state", None) == state
