"""Provides the Rointe DataUpdateCoordinator."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta

from rointesdk.device import RointeDevice

from homeassistant.components.sensor import SensorEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import StateType
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .const import DOMAIN, LOGGER
from .device_manager import RointeDeviceManager, get_device_unique_id

ROINTE_API_REFRESH_INTERVAL = timedelta(seconds=15)

type RointeConfigEntry = ConfigEntry[RointeDataUpdateCoordinator]


@dataclass
class RointeSensorEntityDescriptionMixin:
    """Define a description mixin for Rointe sensor entities."""

    last_reset_fn: Callable[[RointeDevice], datetime | None]
    value_fn: Callable[[RointeDevice], StateType]


@dataclass
class RointeSensorEntityDescription(
    SensorEntityDescription, RointeSensorEntityDescriptionMixin
):
    """Define an object to describe Rointe sensor entities."""

    exists_fn: Callable[[RointeDevice], bool] = lambda radiator: True


class RointeDataUpdateCoordinator(DataUpdateCoordinator[dict[str, RointeDevice]]):
    """Rointe data coordinator."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: RointeConfigEntry,
        device_manager: RointeDeviceManager,
    ) -> None:
        """Initialize Rointe data updater."""
        self.device_manager = device_manager
        self._migrated_devices: set[str] = set()

        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=ROINTE_API_REFRESH_INTERVAL,
        )

    async def _async_update_data(self) -> dict[str, RointeDevice]:
        """Fetch data from API."""
        devices = await self.device_manager.update()

        # Devices can show up after the setup, so migrate on their first update,
        # before their entities are added.
        for device_id, device in devices.items():
            if device_id not in self._migrated_devices:
                self._migrate_unique_ids(device)
                self._migrated_devices.add(device_id)

        return devices

    @callback
    def _migrate_unique_ids(self, device: RointeDevice) -> None:
        """Move entities registered before 2.7.0 from the API ID to the serial number."""
        new_device_unique_id = get_device_unique_id(device)
        if new_device_unique_id == device.id:
            return

        entity_registry = er.async_get(self.hass)
        for entity_entry in er.async_entries_for_config_entry(
            entity_registry, self.config_entry.entry_id
        ):
            old_unique_id = entity_entry.unique_id
            if old_unique_id != device.id and not old_unique_id.startswith(
                f"{device.id}-"
            ):
                continue

            new_unique_id = new_device_unique_id + old_unique_id.removeprefix(device.id)
            if entity_registry.async_get_entity_id(
                entity_entry.domain, DOMAIN, new_unique_id
            ):
                LOGGER.warning(
                    "Not migrating %s: another entity already uses its serial number",
                    entity_entry.entity_id,
                )
                continue

            entity_registry.async_update_entity(
                entity_entry.entity_id, new_unique_id=new_unique_id
            )

    @callback
    def async_add_device_listener(
        self,
        entry: RointeConfigEntry,
        async_add_entities: AddConfigEntryEntitiesCallback,
        create_entities: Callable[[RointeDevice], Iterable[Entity]],
    ) -> None:
        """Add entities for the current devices and any discovered later."""
        known_devices: set[str] = set()

        @callback
        def _add_new_devices() -> None:
            new_devices = [
                device
                for device_id, device in self.data.items()
                if device_id not in known_devices
            ]
            if not new_devices:
                return

            known_devices.update(device.id for device in new_devices)
            async_add_entities(
                entity for device in new_devices for entity in create_entities(device)
            )

        _add_new_devices()
        entry.async_on_unload(self.async_add_listener(_add_new_devices))
