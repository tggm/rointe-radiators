"""The Rointe Heaters integration."""

from __future__ import annotations

from rointesdk import RointeAuthError, RointeError, RointePlatform, create_client

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util import dt as dt_util

from .const import (
    CONF_INSTALLATION,
    CONF_PASSWORD,
    CONF_PLATFORM,
    CONF_USERNAME,
    DOMAIN,
    PLATFORMS,
)
from .coordinator import RointeConfigEntry, RointeDataUpdateCoordinator
from .device_manager import RointeDeviceManager


def get_platform(entry: RointeConfigEntry) -> RointePlatform:
    """Return the entry's platform. Entries from before 3.0.0 have none."""
    return RointePlatform(entry.data.get(CONF_PLATFORM, RointePlatform.CONNECT))


async def async_setup_entry(hass: HomeAssistant, entry: RointeConfigEntry) -> None:
    """Set up Rointe Heaters from a config entry."""

    client = create_client(
        get_platform(entry),
        async_get_clientsession(hass),
        entry.data[CONF_USERNAME],
        entry.data[CONF_PASSWORD],
        # The radiators' schedules and hourly energy records are in local time.
        time_zone=dt_util.get_default_time_zone(),
    )

    try:
        await client.login()
    except RointeAuthError as err:
        raise ConfigEntryAuthFailed(str(err)) from err
    except RointeError as err:
        raise ConfigEntryNotReady(f"Unable to connect to Rointe: {err}") from err

    rointe_device_manager = RointeDeviceManager(
        installation_id=entry.data[CONF_INSTALLATION],
        client=client,
    )

    rointe_coordinator = RointeDataUpdateCoordinator(hass, entry, rointe_device_manager)

    await rointe_coordinator.async_config_entry_first_refresh()
    entry.runtime_data = rointe_coordinator

    _remove_update_entities(hass, entry)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)


def _remove_update_entities(hass: HomeAssistant, entry: RointeConfigEntry) -> None:
    """Remove firmware update entities left over from versions before 2.4.0."""
    entity_registry = er.async_get(hass)
    for entity_entry in er.async_entries_for_config_entry(
        entity_registry, entry.entry_id
    ):
        if entity_entry.domain == Platform.UPDATE:
            entity_registry.async_remove(entity_entry.entity_id)


async def async_unload_entry(hass: HomeAssistant, entry: RointeConfigEntry) -> None:
    """Unload a config entry."""
    await hass.config_entries.async_unload_platforms_or_raise(entry, PLATFORMS)


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: RointeConfigEntry, device_entry: dr.DeviceEntry
) -> bool:
    """Allow removing a radiator that is no longer in the installation."""
    if entry.state is not ConfigEntryState.LOADED:
        return False

    listed_devices = entry.runtime_data.device_manager.listed_devices
    return not any(
        identifier in listed_devices
        for domain, identifier in device_entry.identifiers
        if domain == DOMAIN
    )
