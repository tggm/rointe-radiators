"""Tests for the Rointe number platform."""

from collections.abc import Generator
from typing import Any
from unittest.mock import ANY, MagicMock, patch

import pytest
from pytest_homeassistant.common import MockConfigEntry, snapshot_platform
from rointesdk import RointeResponseError
from syrupy.assertion import SnapshotAssertion

from homeassistant.components.climate import ATTR_TEMPERATURE
from homeassistant.components.number import (
    ATTR_MAX,
    ATTR_MIN,
    ATTR_VALUE,
    DOMAIN as NUMBER_DOMAIN,
    SERVICE_SET_VALUE,
)
from homeassistant.const import ATTR_ENTITY_ID, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er

from . import setup_integration

OFFICE_CLIMATE = "climate.office"
OFFICE_COMFORT = "number.office_comfort_temperature"
OFFICE_ECO = "number.office_eco_temperature"
OFFICE_USER_MODE_MIN = "number.office_user_mode_minimum_temperature"
OFFICE_USER_MODE_MAX = "number.office_user_mode_maximum_temperature"


@pytest.fixture(autouse=True)
def number_and_climate_only() -> Generator[None]:
    """Only set up the number and climate platforms."""
    with patch(
        "custom_components.rointe.PLATFORMS", [Platform.CLIMATE, Platform.NUMBER]
    ):
        yield


async def _set_value(hass: HomeAssistant, entity_id: str, value: float) -> None:
    """Call number.set_value."""
    await hass.services.async_call(
        NUMBER_DOMAIN,
        SERVICE_SET_VALUE,
        {ATTR_ENTITY_ID: entity_id, ATTR_VALUE: value},
        blocking=True,
    )


@pytest.mark.usefixtures("mock_rointe_api")
async def test_numbers(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    snapshot: SnapshotAssertion,
) -> None:
    """Test the number entities."""
    with patch("custom_components.rointe.PLATFORMS", [Platform.NUMBER]):
        await setup_integration(hass, mock_config_entry)

    await snapshot_platform(hass, entity_registry, snapshot, mock_config_entry.entry_id)


@pytest.mark.parametrize(
    ("entity_id", "preset", "value"),
    [
        pytest.param(OFFICE_COMFORT, "comfort", 22.5, id="comfort"),
        pytest.param(OFFICE_ECO, "eco", 16, id="eco"),
    ],
)
async def test_set_preset_temperature(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_rointe_api: MagicMock,
    entity_id: str,
    preset: str,
    value: float,
) -> None:
    """Setting a preset temperature sends it and leaves the target alone."""
    await setup_integration(hass, mock_config_entry)

    await _set_value(hass, entity_id, value)

    mock_rointe_api.set_device_preset_temp.assert_called_once_with(ANY, preset, value)
    assert float(hass.states.get(entity_id).state) == value
    assert hass.states.get(OFFICE_CLIMATE).attributes[ATTR_TEMPERATURE] == 20.5


@pytest.mark.parametrize(
    ("entity_id", "preset", "value"),
    [
        pytest.param(OFFICE_COMFORT, "comfort", 22.5, id="comfort"),
        pytest.param(OFFICE_ECO, "eco", 16, id="eco"),
    ],
)
async def test_set_running_preset_temperature(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_rointe_api: MagicMock,
    device_data: dict[str, dict[str, Any]],
    entity_id: str,
    preset: str,
    value: float,
) -> None:
    """A radiator heating at the preset shows the new target right away."""
    device_data["device-2"]["data"]["status"] = preset
    await setup_integration(hass, mock_config_entry)

    await _set_value(hass, entity_id, value)

    assert hass.states.get(OFFICE_CLIMATE).attributes[ATTR_TEMPERATURE] == value


async def test_set_preset_temperature_failure(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_rointe_api: MagicMock,
) -> None:
    """A rejected change raises and keeps the old value."""
    await setup_integration(hass, mock_config_entry)
    mock_rointe_api.set_device_preset_temp.side_effect = RointeResponseError("error")

    with pytest.raises(
        HomeAssistantError, match="Failed to change a setting of office"
    ):
        await _set_value(hass, OFFICE_COMFORT, 22.5)

    assert float(hass.states.get(OFFICE_COMFORT).state) == 21


@pytest.mark.parametrize(
    ("entity_id", "limits", "value"),
    [
        pytest.param(OFFICE_USER_MODE_MIN, (14.5, None), 14.5, id="min"),
        pytest.param(OFFICE_USER_MODE_MAX, (None, 25), 25, id="max"),
    ],
)
async def test_set_user_mode_limit(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_rointe_api: MagicMock,
    entity_id: str,
    limits: tuple[float | None, float | None],
    value: float,
) -> None:
    """Setting a user mode limit sends it and shows the new value."""
    await setup_integration(hass, mock_config_entry)

    await _set_value(hass, entity_id, value)

    mock_rointe_api.set_device_user_mode.assert_called_once_with(ANY, False, *limits)
    assert float(hass.states.get(entity_id).state) == value


@pytest.mark.usefixtures("mock_rointe_api")
@pytest.mark.parametrize(
    ("user_mode", "um_min_temp", "um_max_temp", "comfort_limits", "eco_limits"),
    [
        pytest.param(False, 17, 23, (19, 30), (7.5, 18.5), id="user_mode_off"),
        pytest.param(True, 17, 23, (19, 23), (17, 18.5), id="user_mode_on"),
        pytest.param(True, 18.5, 30, (19, 30), (18.5, 18.5), id="narrow_eco"),
        pytest.param(True, 7, 19, (19, 19), (7.5, 18.5), id="narrow_comfort"),
    ],
)
async def test_preset_limits_follow_user_mode(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    device_data: dict[str, dict[str, Any]],
    user_mode: bool,
    um_min_temp: float,
    um_max_temp: float,
    comfort_limits: tuple[float, float],
    eco_limits: tuple[float, float],
) -> None:
    """While user mode is on, comfort and eco stay within its range."""
    device_data["device-2"]["data"].update(
        {"user_mode": user_mode, "um_min_temp": um_min_temp, "um_max_temp": um_max_temp}
    )
    with patch("custom_components.rointe.PLATFORMS", [Platform.NUMBER]):
        await setup_integration(hass, mock_config_entry)

    comfort = hass.states.get(OFFICE_COMFORT).attributes
    eco = hass.states.get(OFFICE_ECO).attributes
    assert (comfort[ATTR_MIN], comfort[ATTR_MAX]) == comfort_limits
    assert (eco[ATTR_MIN], eco[ATTR_MAX]) == eco_limits


@pytest.mark.parametrize(
    ("entity_id", "setting", "value"),
    [
        pytest.param("number.office_display_brightness", "backlight_on", 10, id="on"),
        pytest.param(
            "number.office_display_standby_brightness", "backlight", 0, id="standby"
        ),
    ],
)
async def test_set_display_brightness(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_rointe_api: MagicMock,
    entity_id: str,
    setting: str,
    value: int,
) -> None:
    """Setting a brightness sends it as an integer and shows the new value."""
    await setup_integration(hass, mock_config_entry)

    await _set_value(hass, entity_id, value)

    mock_rointe_api.set_device_setting.assert_called_once_with(ANY, setting, value)
    assert isinstance(mock_rointe_api.set_device_setting.call_args.args[2], int)
    assert hass.states.get(entity_id).state == str(value)


@pytest.mark.usefixtures("entity_registry_enabled_by_default")
async def test_probe_offset(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_rointe_api: MagicMock,
    device_data: dict[str, dict],
) -> None:
    """The probe offset can be negative, and explains itself in its attributes."""
    device_data["device-2"]["data"]["offset_probe"] = 3.5
    await setup_integration(hass, mock_config_entry)

    # Only on radiators that report it.
    assert hass.states.get("number.bedroom_probe_offset") is None
    state = hass.states.get("number.office_probe_offset")
    assert state.state == "3.5"
    assert (state.attributes["min"], state.attributes["max"]) == (-10, 10)
    assert state.attributes["default"] == 3.5
    assert "subtracted" in state.attributes["description"]
    assert "care" in state.attributes["warning"]

    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": "number.office_probe_offset", "value": -1.5},
        blocking=True,
    )
    assert mock_rointe_api.set_device_setting.await_args.args[1:] == (
        "offset_probe",
        -1.5,
    )
    assert hass.states.get("number.office_probe_offset").state == "-1.5"


async def test_probe_offset_is_disabled_by_default(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_rointe_api: MagicMock,
    device_data: dict[str, dict],
    entity_registry: er.EntityRegistry,
) -> None:
    """The user must enable the probe offset first."""
    device_data["device-2"]["data"]["offset_probe"] = 3.5
    await setup_integration(hass, mock_config_entry)

    assert entity_registry.async_get("number.office_probe_offset").disabled
    assert hass.states.get("number.office_probe_offset") is None
