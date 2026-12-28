"""Tests for the Rointe climate platform."""

from collections.abc import Generator
from typing import Any
from unittest.mock import ANY, MagicMock, patch
from zoneinfo import ZoneInfo

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_fire_time_changed,
    snapshot_platform,
)
from rointesdk.rointe_api import ApiResponse
from syrupy.assertion import SnapshotAssertion

from custom_components.rointe.coordinator import ROINTE_API_REFRESH_INTERVAL
from homeassistant.components.climate import (
    ATTR_CURRENT_TEMPERATURE,
    ATTR_HVAC_ACTION,
    ATTR_HVAC_MODE,
    ATTR_HVAC_MODES,
    ATTR_MAX_TEMP,
    ATTR_MIN_TEMP,
    ATTR_PRESET_MODE,
    ATTR_PRESET_MODES,
    ATTR_TARGET_TEMP_STEP,
    DOMAIN as CLIMATE_DOMAIN,
    SERVICE_SET_HVAC_MODE,
    SERVICE_SET_PRESET_MODE,
    SERVICE_SET_TEMPERATURE,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    HVACAction,
    HVACMode,
)
from homeassistant.const import ATTR_ENTITY_ID, ATTR_TEMPERATURE, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entity_registry as er

from . import setup_integration

BEDROOM = "climate.bedroom"
OFFICE = "climate.office"


@pytest.fixture(autouse=True)
def climate_only() -> Generator[None]:
    """Only set up the climate platform."""
    with patch("custom_components.rointe.PLATFORMS", [Platform.CLIMATE]):
        yield


def _keep_polled_state(mock_rointe_api: MagicMock) -> None:
    """Make later polls report no devices, so the state set by a command stays."""
    mock_rointe_api.get_installation_devices.return_value = ApiResponse(True, [], None)


@pytest.mark.usefixtures("mock_rointe_api")
async def test_entities(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    snapshot: SnapshotAssertion,
) -> None:
    """Test the climate entities."""
    await setup_integration(hass, mock_config_entry)

    await snapshot_platform(hass, entity_registry, snapshot, mock_config_entry.entry_id)


@pytest.mark.usefixtures("mock_rointe_api")
async def test_entity_attributes(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test the state and attributes of both radiators."""
    await setup_integration(hass, mock_config_entry)

    bedroom = hass.states.get(BEDROOM)
    assert bedroom.state == HVACMode.OFF
    assert bedroom.attributes[ATTR_HVAC_ACTION] == HVACAction.OFF
    assert bedroom.attributes[ATTR_TEMPERATURE] is None
    assert bedroom.attributes[ATTR_CURRENT_TEMPERATURE] == 21.5
    assert bedroom.attributes[ATTR_PRESET_MODE] is None

    office = hass.states.get(OFFICE)
    assert office.state == HVACMode.HEAT
    assert office.attributes[ATTR_HVAC_ACTION] == HVACAction.HEATING
    assert office.attributes[ATTR_TEMPERATURE] == 20.5
    assert office.attributes[ATTR_CURRENT_TEMPERATURE] == 21.5
    assert office.attributes[ATTR_PRESET_MODE] is None

    for state in (bedroom, office):
        assert state.attributes[ATTR_HVAC_MODES] == [
            HVACMode.OFF,
            HVACMode.HEAT,
            HVACMode.AUTO,
        ]
        assert state.attributes[ATTR_PRESET_MODES] == ["eco", "comfort", "ice"]
        assert state.attributes[ATTR_MIN_TEMP] == 7.0
        assert state.attributes[ATTR_MAX_TEMP] == 30.0
        assert state.attributes[ATTR_TARGET_TEMP_STEP] == 0.5


@pytest.mark.parametrize(
    ("payload", "hvac_mode", "hvac_action", "preset_mode", "target_temperature"),
    [
        pytest.param(
            {"mode": "manual", "power": True, "status": "comfort"},
            HVACMode.HEAT,
            HVACAction.HEATING,
            "comfort",
            20.5,
            id="manual_comfort",
        ),
        pytest.param(
            {"mode": "auto", "power": True, "status": "eco"},
            HVACMode.AUTO,
            HVACAction.HEATING,
            "eco",
            10.5,
            id="auto_eco",
        ),
        pytest.param(
            {"mode": "auto", "power": True, "status": "comfort"},
            HVACMode.AUTO,
            HVACAction.HEATING,
            "comfort",
            21.0,
            id="auto_comfort",
        ),
        pytest.param(
            {"mode": "auto", "power": True, "status": "ice"},
            HVACMode.AUTO,
            HVACAction.HEATING,
            "ice",
            7.0,
            id="auto_ice",
        ),
        pytest.param(
            {"mode": "auto", "power": True, "status": "none"},
            HVACMode.AUTO,
            HVACAction.HEATING,
            None,
            20.5,
            id="auto_none",
        ),
        pytest.param(
            {"mode": "auto", "power": True, "status": "off"},
            HVACMode.AUTO,
            HVACAction.IDLE,
            None,
            None,
            id="auto_waiting_for_schedule",
        ),
        pytest.param(
            {"mode": "auto", "power": False, "status": "off"},
            HVACMode.OFF,
            HVACAction.OFF,
            None,
            None,
            id="auto_off",
        ),
    ],
)
@pytest.mark.usefixtures("mock_rointe_api")
async def test_radiator_state(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    device_data: dict[str, dict],
    payload: dict[str, Any],
    hvac_mode: HVACMode,
    hvac_action: HVACAction,
    preset_mode: str | None,
    target_temperature: float | None,
) -> None:
    """Test the state for each radiator mode and preset."""
    device_data["device-1"]["data"].update(payload)
    await setup_integration(hass, mock_config_entry)

    state = hass.states.get(BEDROOM)
    assert state.state == hvac_mode
    assert state.attributes[ATTR_HVAC_ACTION] == hvac_action
    assert state.attributes[ATTR_PRESET_MODE] == preset_mode
    assert state.attributes[ATTR_TEMPERATURE] == target_temperature


@pytest.mark.parametrize(
    ("product_version", "min_temp", "max_temp"),
    [
        pytest.param("v2", 17.0, 23.0, id="v2"),
        pytest.param("v1", 7.0, 30.0, id="v1_without_user_mode"),
    ],
)
@pytest.mark.usefixtures("mock_rointe_api")
async def test_user_mode_limits(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    device_data: dict[str, dict],
    product_version: str,
    min_temp: float,
    max_temp: float,
) -> None:
    """Test the temperature limits when the radiator is in user mode."""
    device_data["device-1"]["data"]["user_mode"] = True
    device_data["device-1"]["data"]["product_version"] = product_version
    await setup_integration(hass, mock_config_entry)

    state = hass.states.get(BEDROOM)
    assert state.attributes[ATTR_MIN_TEMP] == min_temp
    assert state.attributes[ATTR_MAX_TEMP] == max_temp


@pytest.mark.parametrize(
    ("temperature", "sent_temperature", "preset_mode"),
    [
        pytest.param(21.2, 21.0, "comfort", id="comfort"),
        pytest.param(10.5, 10.5, "eco", id="eco"),
        pytest.param(7, 7.0, "ice", id="ice"),
        pytest.param(22.3, 22.5, None, id="no_preset"),
    ],
)
async def test_set_temperature(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_rointe_api: MagicMock,
    temperature: float,
    sent_temperature: float,
    preset_mode: str | None,
) -> None:
    """Test setting the temperature rounds it and switches to manual heat."""
    await setup_integration(hass, mock_config_entry)
    _keep_polled_state(mock_rointe_api)

    await hass.services.async_call(
        CLIMATE_DOMAIN,
        SERVICE_SET_TEMPERATURE,
        {ATTR_ENTITY_ID: BEDROOM, ATTR_TEMPERATURE: temperature},
        blocking=True,
    )

    mock_rointe_api.set_device_temp.assert_called_once_with(ANY, sent_temperature)
    assert mock_rointe_api.set_device_temp.call_args.args[0].id == "device-1"
    state = hass.states.get(BEDROOM)
    assert state.state == HVACMode.HEAT
    assert state.attributes[ATTR_TEMPERATURE] == sent_temperature
    assert state.attributes[ATTR_PRESET_MODE] == preset_mode


@pytest.mark.parametrize(
    ("user_mode", "temperature"),
    [
        pytest.param(False, 6.5, id="below_min"),
        pytest.param(False, 30.5, id="above_max"),
        pytest.param(True, 16.5, id="below_user_mode_min"),
        pytest.param(True, 23.5, id="above_user_mode_max"),
    ],
)
async def test_set_temperature_out_of_range(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_rointe_api: MagicMock,
    device_data: dict[str, dict],
    user_mode: bool,
    temperature: float,
) -> None:
    """Test a temperature outside the limits is rejected."""
    device_data["device-1"]["data"]["user_mode"] = user_mode
    await setup_integration(hass, mock_config_entry)

    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            CLIMATE_DOMAIN,
            SERVICE_SET_TEMPERATURE,
            {ATTR_ENTITY_ID: BEDROOM, ATTR_TEMPERATURE: temperature},
            blocking=True,
        )

    mock_rointe_api.set_device_temp.assert_not_called()


@pytest.mark.parametrize(
    ("service", "service_data"),
    [
        pytest.param(
            SERVICE_SET_HVAC_MODE, {ATTR_HVAC_MODE: HVACMode.OFF}, id="set_hvac_mode"
        ),
        pytest.param(SERVICE_TURN_OFF, {}, id="turn_off"),
    ],
)
async def test_turn_off(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_rointe_api: MagicMock,
    service: str,
    service_data: dict[str, Any],
) -> None:
    """Test turning a radiator off."""
    await setup_integration(hass, mock_config_entry)
    _keep_polled_state(mock_rointe_api)

    await hass.services.async_call(
        CLIMATE_DOMAIN,
        service,
        {ATTR_ENTITY_ID: OFFICE, **service_data},
        blocking=True,
    )

    mock_rointe_api.set_device_mode.assert_called_once_with(ANY, "off", None)
    assert mock_rointe_api.set_device_mode.call_args.args[0].id == "device-2"
    state = hass.states.get(OFFICE)
    assert state.state == HVACMode.OFF
    assert state.attributes[ATTR_HVAC_ACTION] == HVACAction.OFF
    assert state.attributes[ATTR_TEMPERATURE] is None


@pytest.mark.parametrize(
    (
        "payload",
        "service",
        "service_data",
        "sent_mode",
        "sent_temperature",
        "hvac_mode",
        "target_temperature",
    ),
    [
        pytest.param(
            {},
            SERVICE_TURN_ON,
            {},
            "heat",
            20.5,
            HVACMode.HEAT,
            20.5,
            id="turn_on_manual_keeps_temperature",
        ),
        pytest.param(
            {},
            SERVICE_SET_HVAC_MODE,
            {ATTR_HVAC_MODE: HVACMode.HEAT},
            "heat",
            20.5,
            HVACMode.HEAT,
            20.5,
            id="heat_from_manual_keeps_temperature",
        ),
        pytest.param(
            {"mode": "auto", "power": True, "status": "eco"},
            SERVICE_SET_HVAC_MODE,
            {ATTR_HVAC_MODE: HVACMode.HEAT},
            "heat",
            None,
            HVACMode.HEAT,
            21.0,
            id="heat_from_auto_uses_comfort",
        ),
        pytest.param(
            {"mode": "auto", "power": False, "status": "off"},
            SERVICE_TURN_ON,
            {},
            "auto",
            None,
            HVACMode.AUTO,
            None,
            id="turn_on_auto_returns_to_auto",
        ),
    ],
)
async def test_turn_on_and_heat(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_rointe_api: MagicMock,
    device_data: dict[str, dict],
    freezer: FrozenDateTimeFactory,
    payload: dict[str, Any],
    service: str,
    service_data: dict[str, Any],
    sent_mode: str,
    sent_temperature: float | None,
    hvac_mode: HVACMode,
    target_temperature: float | None,
) -> None:
    """Test turn on and heat keep the radiator's mode and manual temperature (#43)."""
    freezer.move_to("2026-12-15 10:00:00+00:00")
    device_data["device-1"]["data"].update(payload)
    await setup_integration(hass, mock_config_entry)
    _keep_polled_state(mock_rointe_api)

    await hass.services.async_call(
        CLIMATE_DOMAIN,
        service,
        {ATTR_ENTITY_ID: BEDROOM, **service_data},
        blocking=True,
    )

    mock_rointe_api.set_device_mode.assert_called_once_with(
        ANY, sent_mode, sent_temperature
    )
    assert mock_rointe_api.set_device_mode.call_args.args[0].id == "device-1"
    state = hass.states.get(BEDROOM)
    assert state.state == hvac_mode
    assert state.attributes[ATTR_TEMPERATURE] == target_temperature


@pytest.mark.parametrize(
    ("payload", "time_zone", "preset_mode", "target_temperature"),
    [
        pytest.param(
            {"status": "none"},
            ZoneInfo("Europe/Madrid"),
            "eco",
            10.5,
            id="madrid_eco_slot",
        ),
        pytest.param(
            {"status": "none"},
            ZoneInfo("UTC"),
            None,
            20.0,
            id="utc_no_schedule_slot",
        ),
        pytest.param(
            {"status": "none", "schedule": ["C" * 24] * 7},
            ZoneInfo("Europe/Madrid"),
            "comfort",
            21.0,
            id="comfort_slot",
        ),
        pytest.param(
            {"status": "none", "ice_mode": True},
            ZoneInfo("UTC"),
            "ice",
            7.0,
            id="no_schedule_slot_ice_mode",
        ),
        pytest.param(
            {"status": "comfort"},
            ZoneInfo("UTC"),
            "comfort",
            21.0,
            id="no_schedule_slot_keeps_previous_preset",
        ),
    ],
)
async def test_set_hvac_mode_auto(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_rointe_api: MagicMock,
    device_data: dict[str, dict],
    freezer: FrozenDateTimeFactory,
    payload: dict[str, Any],
    time_zone: ZoneInfo,
    preset_mode: str | None,
    target_temperature: float,
) -> None:
    """Test auto mode follows the schedule slot for the API's local hour."""
    freezer.move_to("2026-12-15 14:30:00+00:00")
    device_data["device-2"]["data"].update(payload)
    await setup_integration(hass, mock_config_entry)
    _keep_polled_state(mock_rointe_api)
    mock_rointe_api.time_zone = time_zone

    await hass.services.async_call(
        CLIMATE_DOMAIN,
        SERVICE_SET_HVAC_MODE,
        {ATTR_ENTITY_ID: OFFICE, ATTR_HVAC_MODE: HVACMode.AUTO},
        blocking=True,
    )

    mock_rointe_api.set_device_mode.assert_called_once_with(ANY, "auto", None)
    state = hass.states.get(OFFICE)
    assert state.state == HVACMode.AUTO
    assert state.attributes[ATTR_HVAC_ACTION] == HVACAction.HEATING
    assert state.attributes[ATTR_PRESET_MODE] == preset_mode
    assert state.attributes[ATTR_TEMPERATURE] == target_temperature


@pytest.mark.parametrize(
    ("preset_mode", "target_temperature"),
    [
        pytest.param("eco", 10.5, id="eco"),
        pytest.param("comfort", 21.0, id="comfort"),
        pytest.param("ice", 7.0, id="ice"),
    ],
)
async def test_set_preset_mode(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_rointe_api: MagicMock,
    preset_mode: str,
    target_temperature: float,
) -> None:
    """Test setting a preset switches the radiator to manual heat."""
    await setup_integration(hass, mock_config_entry)
    _keep_polled_state(mock_rointe_api)

    await hass.services.async_call(
        CLIMATE_DOMAIN,
        SERVICE_SET_PRESET_MODE,
        {ATTR_ENTITY_ID: BEDROOM, ATTR_PRESET_MODE: preset_mode},
        blocking=True,
    )

    mock_rointe_api.set_device_preset.assert_called_once_with(ANY, preset_mode)
    assert mock_rointe_api.set_device_preset.call_args.args[0].id == "device-1"
    state = hass.states.get(BEDROOM)
    assert state.state == HVACMode.HEAT
    assert state.attributes[ATTR_PRESET_MODE] == preset_mode
    assert state.attributes[ATTR_TEMPERATURE] == target_temperature


async def test_poll_after_command(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_rointe_api: MagicMock,
    device_data: dict[str, dict],
) -> None:
    """Test the state after a command comes from the refreshed radiator data."""
    await setup_integration(hass, mock_config_entry)
    device_data["device-1"]["data"].update({"power": True, "temp": 19.0})

    await hass.services.async_call(
        CLIMATE_DOMAIN,
        SERVICE_SET_TEMPERATURE,
        {ATTR_ENTITY_ID: BEDROOM, ATTR_TEMPERATURE: 22},
        blocking=True,
    )

    state = hass.states.get(BEDROOM)
    assert state.state == HVACMode.HEAT
    assert state.attributes[ATTR_TEMPERATURE] == 19.0


@pytest.mark.parametrize(
    ("api_method", "service", "service_data", "message"),
    [
        pytest.param(
            "set_device_temp",
            SERVICE_SET_TEMPERATURE,
            {ATTR_TEMPERATURE: 22},
            "Failed to set temperature for office",
            id="set_temperature",
        ),
        pytest.param(
            "set_device_mode",
            SERVICE_SET_HVAC_MODE,
            {ATTR_HVAC_MODE: HVACMode.OFF},
            "Failed to set HVAC mode for office",
            id="set_hvac_mode",
        ),
        pytest.param(
            "set_device_mode",
            SERVICE_TURN_ON,
            {},
            "Failed to turn on office",
            id="turn_on",
        ),
        pytest.param(
            "set_device_preset",
            SERVICE_SET_PRESET_MODE,
            {ATTR_PRESET_MODE: "eco"},
            "Failed to set HVAC preset for office",
            id="set_preset_mode",
        ),
    ],
)
async def test_command_failure(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_rointe_api: MagicMock,
    api_method: str,
    service: str,
    service_data: dict[str, Any],
    message: str,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Test a failed command raises and leaves the radiator available."""
    await setup_integration(hass, mock_config_entry)
    previous = hass.states.get(OFFICE)
    getattr(mock_rointe_api, api_method).return_value = ApiResponse(
        False, None, "error"
    )

    with pytest.raises(HomeAssistantError, match=message):
        await hass.services.async_call(
            CLIMATE_DOMAIN,
            service,
            {ATTR_ENTITY_ID: OFFICE, **service_data},
            blocking=True,
        )

    # Refresh without device data, so the poll itself doesn't restore the radiator.
    mock_rointe_api.get_installation_devices.return_value = ApiResponse(True, [], None)
    freezer.tick(ROINTE_API_REFRESH_INTERVAL)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    state = hass.states.get(OFFICE)
    assert state.state == previous.state
    assert state.attributes == previous.attributes


@pytest.mark.usefixtures("mock_rointe_api")
async def test_target_within_user_mode_range(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    device_data: dict[str, dict[str, Any]],
) -> None:
    """A stored target outside the user mode range shows the radiator's limit."""
    device_data["device-2"]["data"].update(
        {"temp": 25, "user_mode": True, "um_min_temp": 14, "um_max_temp": 19}
    )

    await setup_integration(hass, mock_config_entry)

    assert hass.states.get(OFFICE).attributes[ATTR_TEMPERATURE] == 19
