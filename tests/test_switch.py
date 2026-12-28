"""Tests for the Rointe switch platform."""

from collections.abc import Generator
from datetime import timedelta
from typing import Any
from unittest.mock import ANY, MagicMock, patch

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_fire_time_changed,
    snapshot_platform,
)
from rointesdk.rointe_api import ApiResponse
from syrupy.assertion import SnapshotAssertion

from custom_components.rointe.entity import DEVICE_SYNC_DELAY
from homeassistant.components.climate import ATTR_MAX_TEMP, ATTR_MIN_TEMP
from homeassistant.components.switch import (
    DOMAIN as SWITCH_DOMAIN,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
)
from homeassistant.const import ATTR_ENTITY_ID, STATE_OFF, STATE_ON, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er

from . import setup_integration

BEDROOM_CLIMATE = "climate.bedroom"
BEDROOM_PANEL_LOCK = "switch.bedroom_panel_lock"
BEDROOM_REMOTE_PANEL_LOCK = "switch.bedroom_remote_panel_lock"
BEDROOM_ANTI_FROST = "switch.bedroom_anti_frost"
BEDROOM_USER_MODE = "switch.bedroom_user_mode"


@pytest.fixture(autouse=True)
def switch_and_climate_only() -> Generator[None]:
    """Only set up the switch and climate platforms."""
    with patch(
        "custom_components.rointe.PLATFORMS", [Platform.CLIMATE, Platform.SWITCH]
    ):
        yield


@pytest.mark.usefixtures("mock_rointe_api")
async def test_switches(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    snapshot: SnapshotAssertion,
) -> None:
    """Test the switch entities."""
    with patch("custom_components.rointe.PLATFORMS", [Platform.SWITCH]):
        await setup_integration(hass, mock_config_entry)

    await snapshot_platform(hass, entity_registry, snapshot, mock_config_entry.entry_id)


@pytest.mark.usefixtures("mock_rointe_api")
async def test_no_panel_locks(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Radiators that don't report panel locks get no lock switches."""
    await setup_integration(hass, mock_config_entry)

    assert hass.states.get("switch.office_panel_lock") is None
    assert hass.states.get("switch.office_remote_panel_lock") is None
    assert hass.states.get("switch.office_user_mode") is not None


@pytest.mark.parametrize(
    ("entity_id", "setting", "service", "value", "state"),
    [
        pytest.param(
            BEDROOM_PANEL_LOCK,
            "block_local",
            SERVICE_TURN_ON,
            True,
            STATE_ON,
            id="panel_lock_on",
        ),
        pytest.param(
            BEDROOM_REMOTE_PANEL_LOCK,
            "block_remote",
            SERVICE_TURN_OFF,
            False,
            STATE_OFF,
            id="remote_panel_lock_off",
        ),
        pytest.param(
            BEDROOM_ANTI_FROST,
            "ice_mode",
            SERVICE_TURN_ON,
            True,
            STATE_ON,
            id="anti_frost_on",
        ),
        pytest.param(
            "switch.bedroom_open_window_detection",
            "windows_open_mode",
            SERVICE_TURN_ON,
            True,
            STATE_ON,
            id="open_window_detection_on",
        ),
        pytest.param(
            BEDROOM_USER_MODE,
            "user_mode",
            SERVICE_TURN_ON,
            True,
            STATE_ON,
            id="user_mode_on",
        ),
    ],
)
async def test_set_setting(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_rointe_api: MagicMock,
    entity_id: str,
    setting: str,
    service: str,
    value: bool,
    state: str,
) -> None:
    """Switching sends the setting and shows the new state."""
    await setup_integration(hass, mock_config_entry)

    await hass.services.async_call(
        SWITCH_DOMAIN, service, {ATTR_ENTITY_ID: entity_id}, blocking=True
    )

    mock_rointe_api.set_device_setting.assert_called_once_with(ANY, setting, value)
    assert hass.states.get(entity_id).state == state


@pytest.mark.usefixtures("mock_rointe_api")
async def test_user_mode_limits_climate(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Turning user mode on limits the climate target right away."""
    await setup_integration(hass, mock_config_entry)

    await hass.services.async_call(
        SWITCH_DOMAIN,
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: BEDROOM_USER_MODE},
        blocking=True,
    )

    attributes = hass.states.get(BEDROOM_CLIMATE).attributes
    assert attributes[ATTR_MIN_TEMP] == 17
    assert attributes[ATTR_MAX_TEMP] == 23


async def test_set_setting_failure(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_rointe_api: MagicMock,
) -> None:
    """A rejected change raises and keeps the old state."""
    await setup_integration(hass, mock_config_entry)
    mock_rointe_api.set_device_setting.return_value = ApiResponse(False, None, "error")

    with pytest.raises(
        HomeAssistantError, match="Failed to change a setting of bedroom"
    ):
        await hass.services.async_call(
            SWITCH_DOMAIN,
            SERVICE_TURN_ON,
            {ATTR_ENTITY_ID: BEDROOM_PANEL_LOCK},
            blocking=True,
        )

    assert hass.states.get(BEDROOM_PANEL_LOCK).state == STATE_OFF


async def test_user_mode_refreshes_after_device_sync(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_rointe_api: MagicMock,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Radiators are read again once the radiator applied user mode."""
    await setup_integration(hass, mock_config_entry)
    await hass.services.async_call(
        SWITCH_DOMAIN,
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: BEDROOM_USER_MODE},
        blocking=True,
    )
    calls = mock_rointe_api.get_installation_devices.call_count

    freezer.tick(timedelta(seconds=DEVICE_SYNC_DELAY))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert mock_rointe_api.get_installation_devices.call_count == calls + 1


async def test_lock_does_not_refresh(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_rointe_api: MagicMock,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Settings the radiator doesn't adjust anything for are not read again."""
    await setup_integration(hass, mock_config_entry)
    await hass.services.async_call(
        SWITCH_DOMAIN,
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: BEDROOM_PANEL_LOCK},
        blocking=True,
    )
    calls = mock_rointe_api.get_installation_devices.call_count

    freezer.tick(timedelta(seconds=DEVICE_SYNC_DELAY))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert mock_rointe_api.get_installation_devices.call_count == calls


@pytest.mark.usefixtures("mock_rointe_api")
async def test_no_user_mode_fields(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    device_data: dict[str, dict[str, Any]],
) -> None:
    """A v2 radiator without user mode fields gets no user mode entities."""
    for field in ("user_mode", "um_min_temp", "um_max_temp"):
        del device_data["device-2"]["data"][field]

    with patch(
        "custom_components.rointe.PLATFORMS", [Platform.NUMBER, Platform.SWITCH]
    ):
        await setup_integration(hass, mock_config_entry)

    assert hass.states.get("switch.office_user_mode") is None
    assert hass.states.get("number.office_user_mode_minimum_temperature") is None
    assert hass.states.get("number.office_user_mode_maximum_temperature") is None
    assert hass.states.get("number.office_comfort_temperature") is not None
