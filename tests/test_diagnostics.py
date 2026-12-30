"""Tests for the Rointe diagnostics."""

from unittest.mock import MagicMock

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed
from pytest_homeassistant.components.diagnostics import get_diagnostics_for_config_entry
from pytest_homeassistant.typing import ClientSessionGenerator
from rointesdk import RointeResponseError
from syrupy.assertion import SnapshotAssertion

from custom_components.rointe.const import (
    CONF_INSTALLATION,
    CONF_PASSWORD,
    CONF_USERNAME,
)
from custom_components.rointe.coordinator import ROINTE_API_REFRESH_INTERVAL
from homeassistant.components.diagnostics import REDACTED
from homeassistant.core import HomeAssistant

from . import setup_integration
from .conftest import answers


@pytest.mark.usefixtures("mock_rointe_api")
async def test_diagnostics(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    mock_config_entry: MockConfigEntry,
    snapshot: SnapshotAssertion,
) -> None:
    """Test config entry diagnostics."""
    await setup_integration(hass, mock_config_entry)

    diagnostics = await get_diagnostics_for_config_entry(
        hass, hass_client, mock_config_entry
    )

    assert diagnostics == snapshot
    assert diagnostics["entry"] == {
        CONF_USERNAME: REDACTED,
        CONF_PASSWORD: REDACTED,
        CONF_INSTALLATION: REDACTED,
    }
    for device in diagnostics["devices"].values():
        assert device["raw"]["installation"] == REDACTED
        assert device["raw"]["serialnumber"] == REDACTED
    assert diagnostics["devices"]["device-1"]["raw"]["data"]["um_password"] == REDACTED


async def test_diagnostics_degraded(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    mock_config_entry: MockConfigEntry,
    mock_rointe_api: MagicMock,
    device_data: dict[str, dict],
    freezer: FrozenDateTimeFactory,
    snapshot: SnapshotAssertion,
) -> None:
    """Diagnostics show missing energy data and unavailable devices."""
    await setup_integration(hass, mock_config_entry)

    mock_rointe_api.get_latest_energy_stats.side_effect = RointeResponseError(
        "No energy data"
    )
    mock_rointe_api.get_device.side_effect = answers(
        {
            "device-1": RointeResponseError("Device offline"),
            "device-2": device_data["device-2"],
        }
    )
    freezer.tick(ROINTE_API_REFRESH_INTERVAL)
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)

    diagnostics = await get_diagnostics_for_config_entry(
        hass, hass_client, mock_config_entry
    )

    assert diagnostics == snapshot
    assert diagnostics["devices"]["device-1"]["hass_available"] is False
    assert diagnostics["devices"]["device-2"]["hass_available"] is True
    assert diagnostics["devices"]["device-2"]["energy"] is None
