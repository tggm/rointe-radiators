"""Tests for the Rointe select platform."""

from collections.abc import Generator
from typing import Any
from unittest.mock import ANY, MagicMock, patch

import pytest
from pytest_homeassistant.common import MockConfigEntry, snapshot_platform
from rointesdk.rointe_api import ApiResponse
from syrupy.assertion import SnapshotAssertion

from homeassistant.components.select import (
    ATTR_OPTION,
    DOMAIN as SELECT_DOMAIN,
    SERVICE_SELECT_OPTION,
)
from homeassistant.const import ATTR_ENTITY_ID, STATE_UNKNOWN, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er

from . import setup_integration

OFFICE_COLOR = "select.office_display_color"


@pytest.fixture(autouse=True)
def select_only() -> Generator[None]:
    """Only set up the select platform."""
    with patch("custom_components.rointe.PLATFORMS", [Platform.SELECT]):
        yield


async def _select_blue(hass: HomeAssistant) -> None:
    """Select blue for the office radiator."""
    await hass.services.async_call(
        SELECT_DOMAIN,
        SERVICE_SELECT_OPTION,
        {ATTR_ENTITY_ID: OFFICE_COLOR, ATTR_OPTION: "blue"},
        blocking=True,
    )


@pytest.mark.usefixtures("mock_rointe_api")
async def test_selects(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    device_data: dict[str, dict[str, Any]],
    entity_registry: er.EntityRegistry,
    snapshot: SnapshotAssertion,
) -> None:
    """Test the display color, only for radiators that report it."""
    del device_data["device-1"]["data"]["color"]

    await setup_integration(hass, mock_config_entry)

    await snapshot_platform(hass, entity_registry, snapshot, mock_config_entry.entry_id)
    assert hass.states.get("select.bedroom_display_color") is None


@pytest.mark.parametrize(
    ("color", "state"),
    [
        pytest.param("#CC00FF", "purple", id="uppercase"),
        pytest.param("#00ff88", STATE_UNKNOWN, id="not_in_app"),
    ],
)
@pytest.mark.usefixtures("mock_rointe_api")
async def test_display_color(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    device_data: dict[str, dict[str, Any]],
    color: str,
    state: str,
) -> None:
    """A color outside the app's list is unknown."""
    device_data["device-2"]["data"]["color"] = color

    await setup_integration(hass, mock_config_entry)

    assert hass.states.get(OFFICE_COLOR).state == state


async def test_select_color(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_rointe_api: MagicMock,
) -> None:
    """Selecting a color sends its hex value and shows it."""
    await setup_integration(hass, mock_config_entry)

    await _select_blue(hass)

    mock_rointe_api.set_device_setting.assert_called_once_with(ANY, "color", "#0000ff")
    assert hass.states.get(OFFICE_COLOR).state == "blue"


async def test_select_color_failure(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_rointe_api: MagicMock,
) -> None:
    """A rejected change raises and keeps the old color."""
    await setup_integration(hass, mock_config_entry)
    mock_rointe_api.set_device_setting.return_value = ApiResponse(False, None, "error")

    with pytest.raises(
        HomeAssistantError, match="Failed to change a setting of office"
    ):
        await _select_blue(hass)

    assert hass.states.get(OFFICE_COLOR).state == "orange"
