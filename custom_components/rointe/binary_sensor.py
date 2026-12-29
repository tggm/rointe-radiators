"""Binary sensors of Rointe radiators."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from rointesdk.device import RointeDevice

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import RointeConfigEntry, RointeDataUpdateCoordinator
from .device_manager import get_device_unique_id
from .entity import RointeRadiatorEntity


@dataclass(frozen=True, kw_only=True)
class RointeBinarySensorEntityDescription(BinarySensorEntityDescription):
    """Describe a Rointe binary sensor."""

    value_fn: Callable[[RointeDevice], bool | None]
    exists_fn: Callable[[RointeDevice], bool]


BINARY_SENSOR_DESCRIPTIONS = [
    RointeBinarySensorEntityDescription(
        key="open_window",
        translation_key="open_window",
        device_class=BinarySensorDeviceClass.WINDOW,
        # The radiator doesn't reset the status when detection is turned off.
        value_fn=lambda radiator: bool(
            radiator.windows_open_mode and radiator.windows_open_status
        ),
        exists_fn=lambda radiator: radiator.windows_open_status is not None,
    ),
    RointeBinarySensorEntityDescription(
        key="heating_error",
        translation_key="heating_error",
        device_class=BinarySensorDeviceClass.PROBLEM,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda radiator: radiator.error_heating,
        exists_fn=lambda radiator: radiator.error_heating is not None,
    ),
    RointeBinarySensorEntityDescription(
        key="weak_wifi",
        translation_key="weak_wifi",
        device_class=BinarySensorDeviceClass.PROBLEM,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda radiator: radiator.error_low_wifi,
        exists_fn=lambda radiator: radiator.error_low_wifi is not None,
    ),
    RointeBinarySensorEntityDescription(
        key="temperature_probe_error",
        translation_key="temperature_probe_error",
        device_class=BinarySensorDeviceClass.PROBLEM,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda radiator: radiator.error_temperature_probe,
        exists_fn=lambda radiator: radiator.error_temperature_probe is not None,
    ),
]


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RointeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the binary sensors from the config entry."""
    coordinator = entry.runtime_data

    coordinator.async_add_device_listener(
        entry,
        async_add_entities,
        lambda device: [
            RointeBinarySensor(device, coordinator, description)
            for description in BINARY_SENSOR_DESCRIPTIONS
            if description.exists_fn(device)
        ],
    )


class RointeBinarySensor(RointeRadiatorEntity, BinarySensorEntity):
    """A binary sensor of a radiator."""

    entity_description: RointeBinarySensorEntityDescription
    _attr_has_entity_name = True

    def __init__(
        self,
        radiator: RointeDevice,
        coordinator: RointeDataUpdateCoordinator,
        description: RointeBinarySensorEntityDescription,
    ) -> None:
        """Initialize the binary sensor."""
        super().__init__(
            coordinator,
            radiator,
            unique_id=f"{get_device_unique_id(radiator)}-{description.key}",
        )
        self.entity_description = description

    @property
    def is_on(self) -> bool | None:
        """Return True if the sensor is on."""
        return self.entity_description.value_fn(self._radiator)
