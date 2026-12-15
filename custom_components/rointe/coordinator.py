"""Provides the Rointe DataUpdateCoordinator."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta

from rointesdk.device import RointeDevice

from homeassistant.components.sensor import SensorEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import StateType
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .const import DOMAIN, LOGGER
from .device_manager import RointeDeviceManager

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


class RointeDataUpdateCoordinator(DataUpdateCoordinator[dict[str, RointeDevice]]):
    """Rointe data coordinator."""

    def __init__(
        self, hass: HomeAssistant, device_manager: RointeDeviceManager
    ) -> None:
        """Initialize Rointe data updater."""
        self.device_manager = device_manager

        super().__init__(
            hass,
            LOGGER,
            name=DOMAIN,
            update_interval=ROINTE_API_REFRESH_INTERVAL,
        )

    async def _async_update_data(self) -> dict[str, RointeDevice]:
        """Fetch data from API."""
        return await self.device_manager.update()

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
