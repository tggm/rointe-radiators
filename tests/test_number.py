"""Tests for the Rointe number platform."""

from collections.abc import Generator
from typing import Any
from unittest.mock import ANY, MagicMock, patch

import pytest
from pytest_homeassistant.common import MockConfigEntry, snapshot_platform
from rointesdk.rointe_api import ApiResponse
from syrupy.assertion import SnapshotAssertion

from homeassistant.components.climate import ATTR_TEMPERATURE
from homeassistant.components.number import (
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
    mock_rointe_api.set_device_preset_temp.return_value = ApiResponse(
        False, None, "error"
    )

    with pytest.raises(
        HomeAssistantError, match="Failed to set the preset temperature of office"
    ):
        await _set_value(hass, OFFICE_COMFORT, 22.5)

    assert float(hass.states.get(OFFICE_COMFORT).state) == 21
