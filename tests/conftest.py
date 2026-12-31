"""Common fixtures for the Rointe Heaters tests."""

from collections.abc import Callable, Generator
from datetime import datetime
from typing import Any
from unittest.mock import AsyncMock, MagicMock, create_autospec, patch

import pytest
from pytest_homeassistant.common import MockConfigEntry, load_json_object_fixture
from rointesdk.connect import ConnectClient
from rointesdk.dto import EnergyConsumptionData
from rointesdk.nexa import NexaClient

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
) -> dict[str, Any]:
    """Answer set_device_user_mode like the SDK, for values already in range."""
    fields = {"user_mode": enabled, "um_min_temp": min_temp, "um_max_temp": max_temp}
    return {key: value for key, value in fields.items() if value is not None}


def answer(method: AsyncMock, result: Any) -> None:
    """Make a client method return a result, or raise it if it is an error."""
    method.side_effect = result if isinstance(result, Exception) else None
    method.return_value = result


def answers(results: dict[str, Any]) -> Callable[[str], Any]:
    """Return a side effect with a result, or an error to raise, per device."""

    def _answer(device_id: str) -> Any:
        if isinstance(result := results[device_id], Exception):
            raise result
        return result

    return _answer


def nexa_payload(name: str, **overrides: Any) -> dict[str, Any]:
    """Return a radiator as Rointe Nexa sends it."""
    data = {
        "name": name,
        "nominal_power": 770,
        "power": 2,
        "mode": 0,
        "status": "none",
        "temp": 20.5,
        "temp_probe": 19.5,
        "comfort": 21,
        "eco": 18,
        "ice": 7,
        "product_type": 1,
        "product_version": "v3",
        "block_local": False,
        "windows_open_mode": True,
        "status_warming": 1,
        "wifissid": "My home network",
        "userId": "secret-user-id",
        "schedule": {str(day): "C" * 24 for day in range(7)},
        **overrides,
    }
    return {"data": data, "firmware": {"firmware_version": 30004}}


def use_nexa(client: MagicMock, installation_id: str, devices: dict[str, Any]) -> None:
    """Make the mocked client answer like a Rointe Nexa account."""
    nexa = NexaClient(MagicMock(), USERNAME, PASSWORD)
    client.platform = NexaClient.platform
    client.writable_settings = NexaClient.writable_settings
    client.supports_energy = NexaClient.supports_energy
    client.normalize_device.side_effect = nexa.normalize_device
    client.get_installations.return_value = {installation_id: INSTALLATION_NAME}
    client.get_installation_devices.return_value = list(devices)
    client.get_device.side_effect = answers(devices)
    client.get_latest_energy_stats.return_value = None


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
    client = create_autospec(ConnectClient, instance=True)
    client.platform = ConnectClient.platform
    client.writable_settings = ConnectClient.writable_settings
    client.supports_energy = ConnectClient.supports_energy
    client.time_zone = None
    client.normalize_device.side_effect = lambda device_id, payload: payload
    client.get_installations.return_value = {INSTALLATION_ID: INSTALLATION_NAME}
    client.get_installation_devices.return_value = list(DEVICE_IDS)
    client.get_device.side_effect = lambda device_id: device_data[device_id]
    client.get_latest_energy_stats.return_value = energy_data
    client.set_device_user_mode.side_effect = _user_mode_response

    with (
        patch("custom_components.rointe.create_client", return_value=client) as create,
        patch("custom_components.rointe.config_flow.create_client", new=create),
    ):
        client.create = create
        yield client
