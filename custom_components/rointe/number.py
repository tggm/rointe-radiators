"""Temperature settings of Rointe radiators."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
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
from .device_manager import RointeDeviceManager, get_device_unique_id, has_user_mode
from .entity import RointeRadiatorEntity

# The same limits as the Rointe app.
COMFORT_LIMITS = (19.0, 30.0)
ECO_LIMITS = (7.5, 18.5)
USER_MODE_MIN_LIMITS = (7.0, 18.5)
USER_MODE_MAX_LIMITS = (19.0, 30.0)


def _within_user_mode(
    radiator: RointeDevice, limits: tuple[float, float]
) -> tuple[float, float]:
    """Narrow preset limits to the user mode range while user mode is on."""
    low, high = limits
    if radiator.user_mode_supported() and radiator.user_mode:
        low = max(low, radiator.um_min_temp)
        high = max(low, min(high, radiator.um_max_temp))
    return low, high


@dataclass(frozen=True, kw_only=True)
class RointeNumberEntityDescription(NumberEntityDescription):
    """Describe a Rointe temperature setting."""

    value_fn: Callable[[RointeDevice], float]
    limits_fn: Callable[[RointeDevice], tuple[float, float]]
    set_fn: Callable[[RointeDeviceManager, RointeDevice, float], Awaitable[bool]]
    exists_fn: Callable[[RointeDevice], bool] = lambda radiator: True
    # The radiator moves eco and the target into the new user mode range.
    refresh_after_sync: bool = False


NUMBER_DESCRIPTIONS = [
    RointeNumberEntityDescription(
        key="comfort_temperature",
        translation_key="comfort_temperature",
        value_fn=lambda radiator: radiator.comfort_temp,
        limits_fn=lambda radiator: _within_user_mode(radiator, COMFORT_LIMITS),
        set_fn=lambda manager, radiator, value: manager.set_preset_temp(
            radiator, RointePreset.COMFORT, value
        ),
    ),
    RointeNumberEntityDescription(
        key="eco_temperature",
        translation_key="eco_temperature",
        value_fn=lambda radiator: radiator.eco_temp,
        limits_fn=lambda radiator: _within_user_mode(radiator, ECO_LIMITS),
        set_fn=lambda manager, radiator, value: manager.set_preset_temp(
            radiator, RointePreset.ECO, value
        ),
    ),
    RointeNumberEntityDescription(
        key="user_mode_min_temperature",
        translation_key="user_mode_min_temperature",
        value_fn=lambda radiator: radiator.um_min_temp,
        limits_fn=lambda radiator: USER_MODE_MIN_LIMITS,
        set_fn=lambda manager, radiator, value: manager.set_setting(
            radiator, "um_min_temp", value
        ),
        exists_fn=has_user_mode,
        refresh_after_sync=True,
    ),
    RointeNumberEntityDescription(
        key="user_mode_max_temperature",
        translation_key="user_mode_max_temperature",
        value_fn=lambda radiator: radiator.um_max_temp,
        limits_fn=lambda radiator: USER_MODE_MAX_LIMITS,
        set_fn=lambda manager, radiator, value: manager.set_setting(
            radiator, "um_max_temp", value
        ),
        exists_fn=has_user_mode,
        refresh_after_sync=True,
    ),
]


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RointeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the temperature settings from the config entry."""
    coordinator = entry.runtime_data

    coordinator.async_add_device_listener(
        entry,
        async_add_entities,
        lambda device: [
            RointeTemperatureSetting(device, coordinator, description)
            for description in NUMBER_DESCRIPTIONS
            if description.exists_fn(device)
        ],
    )


class RointeTemperatureSetting(RointeRadiatorEntity, NumberEntity):
    """A temperature setting of a radiator."""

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
        """Initialize the temperature setting."""
        super().__init__(
            coordinator,
            radiator,
            unique_id=f"{get_device_unique_id(radiator)}-{description.key}",
        )
        self.entity_description = description

    @property
    def native_value(self) -> float:
        """Return the temperature."""
        return self.entity_description.value_fn(self._radiator)

    @property
    def native_min_value(self) -> float:
        """Return the lowest temperature allowed."""
        return self.entity_description.limits_fn(self._radiator)[0]

    @property
    def native_max_value(self) -> float:
        """Return the highest temperature allowed."""
        return self.entity_description.limits_fn(self._radiator)[1]

    async def async_set_native_value(self, value: float) -> None:
        """Set the temperature."""
        if not await self.entity_description.set_fn(
            self.device_manager, self._radiator, value
        ):
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="set_setting_failed",
                translation_placeholders={"name": self._radiator.name},
            )

        # Other entities of the radiator, like its climate target, change too.
        self.coordinator.async_update_listeners()
        if self.entity_description.refresh_after_sync:
            self.async_refresh_after_device_sync()
