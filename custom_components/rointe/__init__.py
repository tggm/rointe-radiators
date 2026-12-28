"""The Rointe Heaters integration."""

from __future__ import annotations

from rointesdk.rointe_api import ApiResponse, RointeAPI

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from .const import CONF_INSTALLATION, CONF_PASSWORD, CONF_USERNAME, PLATFORMS
from .coordinator import RointeConfigEntry, RointeDataUpdateCoordinator
from .device_manager import RointeDeviceManager


async def async_setup_entry(hass: HomeAssistant, entry: RointeConfigEntry) -> bool:
    """Set up Rointe Heaters from a config entry."""

    # The radiators' schedules and hourly energy records are in local time.
    rointe_api = RointeAPI(
        entry.data[CONF_USERNAME],
        entry.data[CONF_PASSWORD],
        time_zone=dt_util.get_default_time_zone(),
    )

    # Login to the Rointe API.
    login_result: ApiResponse = await hass.async_add_executor_job(
        rointe_api.initialize_authentication
    )

    if not login_result.success:
        raise ConfigEntryNotReady("Unable to connect to the Rointe API")

    rointe_device_manager = RointeDeviceManager(
        username=entry.data[CONF_USERNAME],
        password=entry.data[CONF_PASSWORD],
        installation_id=entry.data[CONF_INSTALLATION],
        hass=hass,
        rointe_api=rointe_api,
    )

    rointe_coordinator = RointeDataUpdateCoordinator(hass, entry, rointe_device_manager)

    await rointe_coordinator.async_config_entry_first_refresh()
    entry.runtime_data = rointe_coordinator

    _remove_update_entities(hass, entry)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


def _remove_update_entities(hass: HomeAssistant, entry: RointeConfigEntry) -> None:
    """Remove firmware update entities left over from versions before 2.4.0."""
    entity_registry = er.async_get(hass)
    for entity_entry in er.async_entries_for_config_entry(
        entity_registry, entry.entry_id
    ):
        if entity_entry.domain == Platform.UPDATE:
            entity_registry.async_remove(entity_entry.entity_id)


async def async_unload_entry(hass: HomeAssistant, entry: RointeConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
