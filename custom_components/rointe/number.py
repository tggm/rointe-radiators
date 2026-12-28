"""Comfort and eco temperature settings of Rointe radiators."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from rointesdk.device import RointeDevice

from homeassistant.components.number import (
    NumberDeviceClass,
    NumberEntity,
    NumberEntityDescription,
)
from homeassistant.const import EntityCategory, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN, RointePreset
from .coordinator import RointeConfigEntry, RointeDataUpdateCoordinator
from .device_manager import get_device_unique_id
from .entity import RointeRadiatorEntity


@dataclass(frozen=True, kw_only=True)
class RointeNumberEntityDescription(NumberEntityDescription):
    """Describe a Rointe preset temperature."""

    preset: RointePreset
    value_fn: Callable[[RointeDevice], float]


# The same limits as the Rointe app.
NUMBER_DESCRIPTIONS = [
    RointeNumberEntityDescription(
        key="comfort_temperature",
        translation_key="comfort_temperature",
        preset=RointePreset.COMFORT,
        native_min_value=19,
        native_max_value=30,
        value_fn=lambda radiator: radiator.comfort_temp,
    ),
    RointeNumberEntityDescription(
        key="eco_temperature",
        translation_key="eco_temperature",
        preset=RointePreset.ECO,
        native_min_value=7.5,
        native_max_value=18.5,
        value_fn=lambda radiator: radiator.eco_temp,
    ),
]


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RointeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the preset temperatures from the config entry."""
    coordinator = entry.runtime_data

    coordinator.async_add_device_listener(
        entry,
        async_add_entities,
        lambda device: [
            RointePresetTemperature(device, coordinator, description)
            for description in NUMBER_DESCRIPTIONS
        ],
    )


class RointePresetTemperature(RointeRadiatorEntity, NumberEntity):
    """Temperature of a radiator preset."""

    entity_description: RointeNumberEntityDescription
    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.CONFIG
    _attr_device_class = NumberDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_native_step = 0.5

    def __init__(
        self,
        radiator: RointeDevice,
        coordinator: RointeDataUpdateCoordinator,
        description: RointeNumberEntityDescription,
    ) -> None:
        """Initialize the preset temperature."""
        super().__init__(
            coordinator,
            radiator,
            unique_id=f"{get_device_unique_id(radiator)}-{description.key}",
        )
        self.entity_description = description

    @property
    def native_value(self) -> float:
        """Return the preset temperature."""
        return self.entity_description.value_fn(self._radiator)

    async def async_set_native_value(self, value: float) -> None:
        """Set the preset temperature."""
        if not await self.device_manager.set_preset_temp(
            self._radiator, self.entity_description.preset, value
        ):
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="set_preset_temperature_failed",
                translation_placeholders={"name": self._radiator.name},
            )

        # The climate entity shows the new target too.
        self.coordinator.async_update_listeners()
