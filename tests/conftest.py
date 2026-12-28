"""Common fixtures for the Rointe Heaters tests."""

from collections.abc import Generator
from datetime import datetime
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pytest_homeassistant.common import MockConfigEntry, load_json_object_fixture
from rointesdk.dto import EnergyConsumptionData
from rointesdk.rointe_api import ApiResponse

from custom_components.rointe.const import (
    CONF_INSTALLATION,
    CONF_PASSWORD,
    CONF_USERNAME,
    DOMAIN,
)

USERNAME = "rointe@example.com"
PASSWORD = "test-password"
INSTALLATION_ID = "install-home"
INSTALLATION_NAME = "Home"
DEVICE_IDS = ["device-1", "device-2"]


def _user_mode_response(
    device: Any,
    enabled: bool,
    min_temp: float | None = None,
    max_temp: float | None = None,
) -> ApiResponse:
    """Answer set_device_user_mode like the SDK, for values already in range."""
    fields = {"user_mode": enabled, "um_min_temp": min_temp, "um_max_temp": max_temp}
    return ApiResponse(
        True, {key: value for key, value in fields.items() if value is not None}, None
    )


@pytest.fixture
def mock_setup_entry() -> Generator[AsyncMock]:
    """Override async_setup_entry."""
    with patch(
        "custom_components.rointe.async_setup_entry", return_value=True
    ) as mock_setup_entry:
        yield mock_setup_entry


@pytest.fixture
def mock_config_entry() -> MockConfigEntry:
    """Return a Rointe config entry."""
    return MockConfigEntry(
        domain=DOMAIN,
        title=INSTALLATION_NAME,
        unique_id=INSTALLATION_ID,
        data={
            CONF_INSTALLATION: INSTALLATION_ID,
            CONF_USERNAME: USERNAME,
            CONF_PASSWORD: PASSWORD,
        },
    )


@pytest.fixture
def device_data() -> dict[str, dict]:
    """Return the raw device payloads keyed by device ID."""
    return {
        "device-1": load_json_object_fixture("device_1_data.json"),
        "device-2": load_json_object_fixture("device_2_data.json"),
    }


@pytest.fixture
def energy_data() -> EnergyConsumptionData:
    """Return an hourly energy record."""
    return EnergyConsumptionData(
        created=datetime(2026, 1, 21, 11, 5),
        start=datetime(2026, 1, 21, 10, 0),
        end=datetime(2026, 1, 21, 11, 0),
        kwh=0.6229,
        effective_power=675.5617,
    )


@pytest.fixture
def mock_rointe_api(
    device_data: dict[str, dict], energy_data: EnergyConsumptionData
) -> Generator[MagicMock]:
    """Mock the Rointe API client used by the setup and the config flow."""
    with (
        patch("custom_components.rointe.RointeAPI", autospec=True) as api_class,
        patch("custom_components.rointe.config_flow.RointeAPI", new=api_class),
    ):
        api = api_class.return_value
        api.time_zone = None
        api.initialize_authentication.return_value = ApiResponse(True, None, None)
        api.is_logged_in.return_value = True
        api.get_installations.return_value = ApiResponse(
            True, {INSTALLATION_ID: INSTALLATION_NAME}, None
        )
        api.get_installation_devices.return_value = ApiResponse(
            True, list(DEVICE_IDS), None
        )
        api.get_device.side_effect = lambda device_id: ApiResponse(
            True, device_data[device_id], None
        )
        api.get_latest_energy_stats.return_value = ApiResponse(True, energy_data, None)
        api.set_device_temp.return_value = ApiResponse(True, None, None)
        api.set_device_mode.return_value = ApiResponse(True, None, None)
        api.set_device_preset.return_value = ApiResponse(True, None, None)
        api.set_device_preset_temp.return_value = ApiResponse(True, None, None)
        api.set_device_setting.return_value = ApiResponse(True, None, None)
        api.set_device_user_mode.side_effect = _user_mode_response
        yield api
