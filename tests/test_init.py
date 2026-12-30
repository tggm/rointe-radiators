"""Tests for the Rointe Heaters integration setup and data updates."""

from datetime import timedelta
from typing import Any
from unittest.mock import ANY, MagicMock
from zoneinfo import ZoneInfo

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed
from rointesdk import (
    RointeAuthError,
    RointeConnectionError,
    RointePlatform,
    RointeResponseError,
)

from custom_components.rointe import async_remove_config_entry_device
from custom_components.rointe.const import DOMAIN
from custom_components.rointe.coordinator import ROINTE_API_REFRESH_INTERVAL
from homeassistant.components.climate import (
    DOMAIN as CLIMATE_DOMAIN,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
)
from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.const import ATTR_ENTITY_ID, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er

from . import setup_integration
from .conftest import (
    DEVICE_IDS,
    INSTALLATION_ID,
    answer,
    answers,
    nexa_payload,
    use_nexa,
)

BEDROOM_CLIMATE = "climate.bedroom"
OFFICE_CLIMATE = "climate.office"
BEDROOM_TEMPERATURE = "sensor.bedroom_current_temperature"
OFFICE_TEMPERATURE = "sensor.office_current_temperature"
BEDROOM_ENERGY = "sensor.bedroom_energy_consumption"
BEDROOM_POWER = "sensor.bedroom_average_power_last_hour"
BEDROOM_ENTITIES = [BEDROOM_CLIMATE, BEDROOM_TEMPERATURE, BEDROOM_ENERGY, BEDROOM_POWER]
ALL_ENTITIES = [*BEDROOM_ENTITIES, OFFICE_CLIMATE, OFFICE_TEMPERATURE]


async def _refresh(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Advance time past the refresh interval."""
    freezer.tick(ROINTE_API_REFRESH_INTERVAL)
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)


def _device_responses(payloads: dict[str, Any]) -> Any:
    """Return a get_device side effect serving the given payloads."""
    return lambda device_id: payloads[device_id]


@pytest.mark.usefixtures("mock_rointe_api")
async def test_load_unload(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """The config entry loads and unloads."""
    await setup_integration(hass, mock_config_entry)

    assert mock_config_entry.state is ConfigEntryState.LOADED
    assert hass.states.get(BEDROOM_CLIMATE) is not None

    await hass.config_entries.async_unload(mock_config_entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)

    assert mock_config_entry.state is ConfigEntryState.NOT_LOADED


async def test_api_client_uses_time_zone(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_rointe_api: MagicMock,
) -> None:
    """The API client is created with Home Assistant's time zone."""
    await hass.config.async_set_time_zone("Europe/Madrid")

    await setup_integration(hass, mock_config_entry)

    # Entries from before 3.0.0 have no platform: they stay on Rointe Connect.
    mock_rointe_api.create.assert_called_once_with(
        RointePlatform.CONNECT,
        ANY,
        "rointe@example.com",
        "test-password",
        time_zone=ZoneInfo("Europe/Madrid"),
    )


async def test_setup_retry_on_login_failure(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_rointe_api: MagicMock,
) -> None:
    """Setup is retried later when Rointe can't be reached."""
    mock_rointe_api.login.side_effect = RointeConnectionError("offline")

    await setup_integration(hass, mock_config_entry)

    assert mock_config_entry.state is ConfigEntryState.SETUP_RETRY
    assert not hass.config_entries.flow.async_progress()
    mock_rointe_api.get_installation_devices.assert_not_called()


async def test_reauth_on_rejected_login(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_rointe_api: MagicMock,
) -> None:
    """A rejected password during setup asks for a new one."""
    mock_rointe_api.login.side_effect = RointeAuthError("rejected")

    await setup_integration(hass, mock_config_entry)

    assert mock_config_entry.state is ConfigEntryState.SETUP_ERROR
    (flow,) = hass.config_entries.flow.async_progress()
    assert flow["context"]["source"] == SOURCE_REAUTH


@pytest.mark.parametrize(
    "method", ["get_installation_devices", "get_device", "get_latest_energy_stats"]
)
async def test_reauth_on_refresh(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_rointe_api: MagicMock,
    freezer: FrozenDateTimeFactory,
    method: str,
) -> None:
    """A password changed while running asks for the new one."""
    await setup_integration(hass, mock_config_entry)

    getattr(mock_rointe_api, method).side_effect = RointeAuthError("rejected")
    await _refresh(hass, freezer)

    (flow,) = hass.config_entries.flow.async_progress()
    assert flow["context"]["source"] == SOURCE_REAUTH
    assert hass.states.get(BEDROOM_CLIMATE).state == STATE_UNAVAILABLE


@pytest.mark.parametrize(
    "installation_devices",
    [
        pytest.param(RointeResponseError("Server error"), id="api_error"),
        pytest.param(None, id="garbage"),
    ],
)
async def test_setup_retry_on_device_list_failure(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_rointe_api: MagicMock,
    freezer: FrozenDateTimeFactory,
    installation_devices: Any,
) -> None:
    """A failed device list during setup retries, and loads once the API recovers."""
    working_response = mock_rointe_api.get_installation_devices.return_value
    answer(mock_rointe_api.get_installation_devices, installation_devices)

    await setup_integration(hass, mock_config_entry)

    assert mock_config_entry.state is ConfigEntryState.SETUP_RETRY

    answer(mock_rointe_api.get_installation_devices, working_response)
    freezer.tick(timedelta(minutes=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)

    assert mock_config_entry.state is ConfigEntryState.LOADED
    assert hass.states.get(BEDROOM_CLIMATE) is not None


@pytest.mark.parametrize(
    "device_1_response",
    [
        pytest.param(RointeResponseError("Device offline"), id="api_error"),
        pytest.param({"serialnumber": "00000000000121"}, id="no_data"),
        pytest.param(
            {
                "data": {"type": "heat_pump", "product_version": "v1"},
                "serialnumber": "00000000000121",
            },
            id="unsupported_type",
        ),
        pytest.param(
            {
                "data": {"type": "radiator", "product_version": "v2"},
                "serialnumber": "00000000000121",
            },
            id="incomplete_data",
        ),
    ],
)
async def test_ignored_devices(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_rointe_api: MagicMock,
    device_data: dict[str, dict],
    device_1_response: Any,
) -> None:
    """Devices that fail, have invalid data or are unsupported get no entities."""
    mock_rointe_api.get_device.side_effect = answers(
        {
            "device-1": device_1_response,
            "device-2": device_data["device-2"],
        }
    )

    await setup_integration(hass, mock_config_entry)

    assert mock_config_entry.state is ConfigEntryState.LOADED
    assert hass.states.get(BEDROOM_CLIMATE) is None
    assert hass.states.get(OFFICE_CLIMATE) is not None


@pytest.mark.parametrize(
    ("product_version", "firmware", "model", "sw_version"),
    [
        pytest.param(
            "v2",
            {"firmware_version_device": "2_0_1"},
            "D-Series Radiator (770 W)",
            "2_0_1",
            id="known_product",
        ),
        pytest.param("v2", None, "D-Series Radiator (770 W)", None, id="no_firmware"),
        pytest.param(
            "v9",
            {"firmware_version_device": "2_0_1"},
            "Radiator V9 (770 W)",
            "2_0_1",
            id="unknown_product",
        ),
    ],
)
async def test_device_info(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    device_registry: dr.DeviceRegistry,
    mock_rointe_api: MagicMock,
    device_data: dict[str, dict],
    product_version: str,
    firmware: dict[str, str] | None,
    model: str,
    sw_version: str | None,
) -> None:
    """The device registry entry describes the radiator."""
    device_data["device-1"]["data"]["product_version"] = product_version
    device_data["device-1"]["firmware"] = firmware

    await setup_integration(hass, mock_config_entry)

    device = device_registry.async_get_device_by_identifier(
        (DOMAIN, "device-1"), mock_config_entry.entry_id
    )
    assert device is not None
    assert device.identifiers == {(DOMAIN, "00000000000121"), (DOMAIN, "device-1")}
    assert device.serial_number == "00000000000121"
    assert device.name == "bedroom"
    assert device.manufacturer == "Rointe"
    assert device.model == model
    assert device.sw_version == sw_version


@pytest.mark.usefixtures("mock_rointe_api")
async def test_remove_update_entities(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    entity_registry: er.EntityRegistry,
) -> None:
    """Firmware update entities from older versions are removed on setup."""
    mock_config_entry.add_to_hass(hass)
    update_entry = entity_registry.async_get_or_create(
        "update",
        DOMAIN,
        "device-1-update",
        config_entry=mock_config_entry,
        suggested_object_id="bedroom_firmware",
    )

    await setup_integration(hass, mock_config_entry)

    assert entity_registry.async_get(update_entry.entity_id) is None
    assert entity_registry.async_get(BEDROOM_CLIMATE) is not None


@pytest.mark.parametrize(
    "installation_devices",
    [
        pytest.param(RointeResponseError("Server error"), id="api_error"),
        pytest.param(None, id="garbage"),
    ],
)
async def test_device_list_failure_and_recovery(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_rointe_api: MagicMock,
    freezer: FrozenDateTimeFactory,
    installation_devices: Any,
) -> None:
    """All entities become unavailable when the device list fails, then recover."""
    await setup_integration(hass, mock_config_entry)
    working_response = mock_rointe_api.get_installation_devices.return_value

    answer(mock_rointe_api.get_installation_devices, installation_devices)
    await _refresh(hass, freezer)

    for entity_id in ALL_ENTITIES:
        assert hass.states.get(entity_id).state == STATE_UNAVAILABLE

    answer(mock_rointe_api.get_installation_devices, working_response)
    await _refresh(hass, freezer)

    for entity_id in ALL_ENTITIES:
        assert hass.states.get(entity_id).state != STATE_UNAVAILABLE
    assert hass.states.get(BEDROOM_TEMPERATURE).state == "21.5"


async def test_device_status_failure_and_recovery(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_rointe_api: MagicMock,
    device_data: dict[str, dict],
    freezer: FrozenDateTimeFactory,
) -> None:
    """A device whose status fails becomes unavailable, then recovers."""
    await setup_integration(hass, mock_config_entry)

    mock_rointe_api.get_device.side_effect = answers(
        {
            "device-1": RointeResponseError("Device offline"),
            "device-2": device_data["device-2"],
        }
    )
    await _refresh(hass, freezer)

    for entity_id in BEDROOM_ENTITIES:
        assert hass.states.get(entity_id).state == STATE_UNAVAILABLE
    assert hass.states.get(OFFICE_CLIMATE).state != STATE_UNAVAILABLE
    assert hass.states.get(OFFICE_TEMPERATURE).state == "21.5"

    device_data["device-1"]["data"]["temp_probe"] = 19.0
    mock_rointe_api.get_device.side_effect = _device_responses(device_data)
    await _refresh(hass, freezer)

    for entity_id in BEDROOM_ENTITIES:
        assert hass.states.get(entity_id).state != STATE_UNAVAILABLE
    assert hass.states.get(BEDROOM_TEMPERATURE).state == "19.0"


async def test_energy_stats_failure_and_recovery(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_rointe_api: MagicMock,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Energy sensors become unknown when energy stats fail, then recover."""
    await setup_integration(hass, mock_config_entry)
    working_response = mock_rointe_api.get_latest_energy_stats.return_value

    mock_rointe_api.get_latest_energy_stats.side_effect = RointeResponseError(
        "No energy data"
    )
    await _refresh(hass, freezer)

    assert hass.states.get(BEDROOM_ENERGY).state == STATE_UNKNOWN
    assert hass.states.get(BEDROOM_POWER).state == STATE_UNKNOWN
    assert hass.states.get(BEDROOM_TEMPERATURE).state == "21.5"
    assert hass.states.get(BEDROOM_CLIMATE).state != STATE_UNAVAILABLE

    answer(mock_rointe_api.get_latest_energy_stats, working_response)
    await _refresh(hass, freezer)

    assert hass.states.get(BEDROOM_ENERGY).state == "0.6229"
    assert hass.states.get(BEDROOM_POWER).state == "675.5617"


async def test_incomplete_device_payload_on_refresh(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_rointe_api: MagicMock,
    device_data: dict[str, dict],
    freezer: FrozenDateTimeFactory,
) -> None:
    """A payload missing required keys only makes that device unavailable."""
    await setup_integration(hass, mock_config_entry)

    del device_data["device-1"]["data"]["temp"]
    await _refresh(hass, freezer)

    for entity_id in BEDROOM_ENTITIES:
        assert hass.states.get(entity_id).state == STATE_UNAVAILABLE
    assert hass.states.get(OFFICE_CLIMATE).state != STATE_UNAVAILABLE
    assert hass.states.get(OFFICE_TEMPERATURE).state == "21.5"

    device_data["device-1"]["data"]["temp"] = 20.5
    await _refresh(hass, freezer)

    for entity_id in ALL_ENTITIES:
        assert hass.states.get(entity_id).state != STATE_UNAVAILABLE


async def test_device_payload_without_data_on_refresh(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_rointe_api: MagicMock,
    device_data: dict[str, dict],
    freezer: FrozenDateTimeFactory,
) -> None:
    """A payload without data makes the device unavailable until data is back."""
    await setup_integration(hass, mock_config_entry)

    valid_payload = device_data["device-1"]
    device_data["device-1"] = {"serialnumber": "00000000000121"}
    await _refresh(hass, freezer)

    for entity_id in BEDROOM_ENTITIES:
        assert hass.states.get(entity_id).state == STATE_UNAVAILABLE
    assert hass.states.get(OFFICE_CLIMATE).state != STATE_UNAVAILABLE

    device_data["device-1"] = valid_payload
    await _refresh(hass, freezer)

    for entity_id in BEDROOM_ENTITIES:
        assert hass.states.get(entity_id).state != STATE_UNAVAILABLE
    assert hass.states.get(BEDROOM_TEMPERATURE).state == "21.5"


async def test_new_device_on_refresh(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_rointe_api: MagicMock,
    device_data: dict[str, dict],
    freezer: FrozenDateTimeFactory,
) -> None:
    """A device discovered after setup gets its entities without a reload."""
    mock_rointe_api.get_installation_devices.return_value = ["device-1"]
    await setup_integration(hass, mock_config_entry)
    assert hass.states.get(OFFICE_CLIMATE) is None

    mock_rointe_api.get_installation_devices.return_value = list(DEVICE_IDS)
    await _refresh(hass, freezer)

    assert hass.states.get(OFFICE_CLIMATE) is not None
    assert hass.states.get(OFFICE_TEMPERATURE).state == "21.5"


def _register_old_entities(
    entry: MockConfigEntry,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
    device_id: str,
) -> tuple[str, dict[str, str]]:
    """Register a radiator like 2.6.1 did.

    Return its device registry ID and its entity IDs by unique ID suffix.
    """
    device = device_registry.async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={(DOMAIN, device_id)}
    )
    entity_ids = {
        suffix: entity_registry.async_get_or_create(
            domain,
            DOMAIN,
            f"{device_id}{suffix}",
            config_entry=entry,
            device_id=device.id,
            suggested_object_id=f"custom_{device_id}{suffix}",
        ).entity_id
        for domain, suffix in (
            ("climate", ""),
            ("sensor", "-current_temperature"),
            ("sensor", "-energy_consumption"),
            ("sensor", "-power"),
        )
    }
    return device.id, entity_ids


@pytest.mark.usefixtures("mock_rointe_api")
async def test_migrate_to_serial_number(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
) -> None:
    """Existing entities and devices are kept when moving to serial numbers."""
    mock_config_entry.add_to_hass(hass)
    old_device_id, old_entity_ids = _register_old_entities(
        mock_config_entry, device_registry, entity_registry, "device-1"
    )

    await setup_integration(hass, mock_config_entry)

    for suffix, entity_id in old_entity_ids.items():
        entity_entry = entity_registry.async_get(entity_id)
        assert entity_entry.unique_id == f"00000000000121{suffix}"
        assert entity_entry.device_id == old_device_id
        assert hass.states.get(entity_id).state != STATE_UNAVAILABLE

    # A migrated entity that wasn't found would be registered again with a suffix.
    assert not [
        entity_entry.entity_id
        for entity_entry in er.async_entries_for_config_entry(
            entity_registry, mock_config_entry.entry_id
        )
        if entity_entry.entity_id.endswith("_2")
    ]
    assert (
        len(
            dr.async_entries_for_config_entry(
                device_registry, mock_config_entry.entry_id
            )
        )
        == 2
    )


async def test_migrate_device_offline_during_setup(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_rointe_api: MagicMock,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
    device_data: dict[str, dict],
    freezer: FrozenDateTimeFactory,
) -> None:
    """A radiator that fails during setup is migrated once it responds."""
    mock_config_entry.add_to_hass(hass)
    _, old_entity_ids = _register_old_entities(
        mock_config_entry, device_registry, entity_registry, "device-1"
    )
    mock_rointe_api.get_device.side_effect = answers(
        {
            "device-1": RointeResponseError("Device offline"),
            "device-2": device_data["device-2"],
        }
    )
    await setup_integration(hass, mock_config_entry)
    assert entity_registry.async_get(old_entity_ids[""]).unique_id == "device-1"

    mock_rointe_api.get_device.side_effect = _device_responses(device_data)
    await _refresh(hass, freezer)

    for suffix, entity_id in old_entity_ids.items():
        assert (
            entity_registry.async_get(entity_id).unique_id == f"00000000000121{suffix}"
        )
        assert hass.states.get(entity_id).state != STATE_UNAVAILABLE


@pytest.mark.usefixtures("mock_rointe_api")
async def test_no_serial_number(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
    device_data: dict[str, dict],
) -> None:
    """A radiator without a serial number keeps using its API ID."""
    device_data["device-1"]["serialnumber"] = ""
    mock_config_entry.add_to_hass(hass)
    _, old_entity_ids = _register_old_entities(
        mock_config_entry, device_registry, entity_registry, "device-1"
    )

    await setup_integration(hass, mock_config_entry)

    for suffix, entity_id in old_entity_ids.items():
        assert entity_registry.async_get(entity_id).unique_id == f"device-1{suffix}"
        assert hass.states.get(entity_id).state != STATE_UNAVAILABLE


@pytest.mark.usefixtures("mock_rointe_api")
async def test_migration_conflict(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Entities left by a downgrade don't replace the already migrated ones."""
    mock_config_entry.add_to_hass(hass)
    migrated_entry = entity_registry.async_get_or_create(
        "climate", DOMAIN, "00000000000121", config_entry=mock_config_entry
    )
    _, old_entity_ids = _register_old_entities(
        mock_config_entry, device_registry, entity_registry, "device-1"
    )

    await setup_integration(hass, mock_config_entry)

    assert entity_registry.async_get(old_entity_ids[""]).unique_id == "device-1"
    assert hass.states.get(migrated_entry.entity_id).state != STATE_UNAVAILABLE
    assert f"Not migrating {old_entity_ids['']}" in caplog.text


async def test_remove_device(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_rointe_api: MagicMock,
    device_registry: dr.DeviceRegistry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Only a radiator that left the installation can be removed."""
    await setup_integration(hass, mock_config_entry)
    device = next(
        device
        for device in dr.async_entries_for_config_entry(
            device_registry, mock_config_entry.entry_id
        )
        if device.name == "bedroom"
    )
    # A radiator that can't be read is still in the installation.
    mock_rointe_api.get_device.side_effect = RointeResponseError("offline")
    await _refresh(hass, freezer)
    assert not await async_remove_config_entry_device(hass, mock_config_entry, device)

    mock_rointe_api.get_installation_devices.return_value = ["device-2"]
    await _refresh(hass, freezer)
    assert await async_remove_config_entry_device(hass, mock_config_entry, device)

    await hass.config_entries.async_unload(mock_config_entry.entry_id)
    assert not await async_remove_config_entry_device(hass, mock_config_entry, device)


async def test_failure_is_logged_once(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_rointe_api: MagicMock,
    device_data: dict[str, dict],
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A radiator that can't be read is logged once per outage, without its ID."""
    await setup_integration(hass, mock_config_entry)

    def warnings() -> list[str]:
        return [
            record.getMessage()
            for record in caplog.records
            if record.levelname == "WARNING" and "can't be read" in record.getMessage()
        ]

    for outage in (1, 2):
        mock_rointe_api.get_device.side_effect = answers(
            {**device_data, "device-1": RointeResponseError("denied")}
        )
        await _refresh(hass, freezer)
        await _refresh(hass, freezer)
        assert warnings() == ["Radiator bedroom can't be read: denied"] * outage

        mock_rointe_api.get_device.side_effect = answers(device_data)
        await _refresh(hass, freezer)


async def test_nexa_turn_on_resumes_schedule(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_rointe_api: MagicMock,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Off is manual mode on Nexa, but turning on goes back to the schedule."""
    devices = {"serial": nexa_payload("Bedroom", mode=1)}
    use_nexa(mock_rointe_api, INSTALLATION_ID, devices)
    await setup_integration(hass, mock_config_entry)
    target = {ATTR_ENTITY_ID: BEDROOM_CLIMATE}

    async def store_off(*args: Any) -> None:
        """Turn off in the cloud, as the SDK does."""
        devices["serial"] = nexa_payload("Bedroom", mode=0, power=1, status="off")

    mock_rointe_api.set_device_mode.side_effect = store_off

    async def turn_off_and_on(mode_on: int) -> str:
        """Turn off and on. Return the mode sent to turn on."""
        devices["serial"] = nexa_payload("Bedroom", mode=mode_on)
        await _refresh(hass, freezer)
        await hass.services.async_call(
            CLIMATE_DOMAIN, SERVICE_TURN_OFF, target, blocking=True
        )
        await _refresh(hass, freezer)
        await hass.services.async_call(
            CLIMATE_DOMAIN, SERVICE_TURN_ON, target, blocking=True
        )
        return mock_rointe_api.set_device_mode.await_args.args[1]

    assert await turn_off_and_on(mode_on=1) == "auto"
    assert await turn_off_and_on(mode_on=0) == "heat"
