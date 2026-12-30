"""Temperature and display settings of Rointe radiators."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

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
BRIGHTNESS_LIMITS = (0, 10)

# Not in the Rointe app.
PROBE_OFFSET_LIMITS = (-10.0, 10.0)
# The value D-Series radiators come with.
PROBE_OFFSET_DEFAULT = 3.5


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
    """Describe a Rointe setting, a temperature by default."""

    device_class: NumberDeviceClass | None = NumberDeviceClass.TEMPERATURE
    native_unit_of_measurement: str | None = UnitOfTemperature.CELSIUS
    native_step: float | None = 0.5
    value_fn: Callable[[RointeDevice], float]
    limits_fn: Callable[[RointeDevice], tuple[float, float]]
    set_fn: Callable[[RointeDeviceManager, RointeDevice, float], Awaitable[bool]]
    exists_fn: Callable[[RointeDevice], bool] = lambda radiator: True
    # The setting it needs, for those not every platform can change.
    setting: str | None = None
    # Help shown in the attributes of the entity.
    attributes: dict[str, Any] | None = None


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
        set_fn=lambda manager, radiator, value: manager.set_user_mode(
            radiator, radiator.user_mode, min_temp=value
        ),
        exists_fn=has_user_mode,
        setting="user_mode",
    ),
    RointeNumberEntityDescription(
        key="user_mode_max_temperature",
        translation_key="user_mode_max_temperature",
        value_fn=lambda radiator: radiator.um_max_temp,
        limits_fn=lambda radiator: USER_MODE_MAX_LIMITS,
        set_fn=lambda manager, radiator, value: manager.set_user_mode(
            radiator, radiator.user_mode, max_temp=value
        ),
        exists_fn=has_user_mode,
        setting="user_mode",
    ),
    RointeNumberEntityDescription(
        key="display_brightness",
        translation_key="display_brightness",
        device_class=None,
        native_unit_of_measurement=None,
        native_step=1,
        value_fn=lambda radiator: radiator.backlight_on,
        limits_fn=lambda radiator: BRIGHTNESS_LIMITS,
        set_fn=lambda manager, radiator, value: manager.set_setting(
            radiator, "backlight_on", int(value)
        ),
        exists_fn=lambda radiator: radiator.backlight_on is not None,
        setting="backlight_on",
    ),
    RointeNumberEntityDescription(
        key="display_standby_brightness",
        translation_key="display_standby_brightness",
        device_class=None,
        native_unit_of_measurement=None,
        native_step=1,
        value_fn=lambda radiator: radiator.backlight,
        limits_fn=lambda radiator: BRIGHTNESS_LIMITS,
        set_fn=lambda manager, radiator, value: manager.set_setting(
            radiator, "backlight", int(value)
        ),
        exists_fn=lambda radiator: radiator.backlight is not None,
        setting="backlight",
    ),
    RointeNumberEntityDescription(
        key="probe_offset",
        translation_key="probe_offset",
        device_class=NumberDeviceClass.TEMPERATURE_DELTA,
        entity_registry_enabled_default=False,
        value_fn=lambda radiator: radiator.offset_probe,
        limits_fn=lambda radiator: PROBE_OFFSET_LIMITS,
        set_fn=lambda manager, radiator, value: manager.set_setting(
            radiator, "offset_probe", value
        ),
        exists_fn=lambda radiator: radiator.offset_probe is not None,
        setting="offset_probe",
        attributes={
            "default": PROBE_OFFSET_DEFAULT,
            "description": (
                "Correction of the temperature probe, subtracted from what it "
                "measures. A higher value makes the radiator measure less and heat "
                "more. A lower value makes it measure more and heat less."
            ),
            "warning": (
                "Change with care: it changes the real temperature of the room. "
                f"The default is {PROBE_OFFSET_DEFAULT} °C."
            ),
        },
    ),
]


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RointeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the number settings from the config entry."""
    coordinator = entry.runtime_data

    coordinator.async_add_device_listener(
        entry,
        async_add_entities,
        lambda device: [
            RointeNumber(device, coordinator, description)
            for description in NUMBER_DESCRIPTIONS
            if description.exists_fn(device)
            and (
                description.setting is None
                or coordinator.device_manager.can_set(description.setting)
            )
        ],
    )


class RointeNumber(RointeRadiatorEntity, NumberEntity):
    """A number setting of a radiator."""

    entity_description: RointeNumberEntityDescription
    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.CONFIG
    _unrecorded_attributes = frozenset({"default", "description", "warning"})

    def __init__(
        self,
        radiator: RointeDevice,
        coordinator: RointeDataUpdateCoordinator,
        description: RointeNumberEntityDescription,
    ) -> None:
        """Initialize the number."""
        super().__init__(
            coordinator,
            radiator,
            unique_id=f"{get_device_unique_id(radiator)}-{description.key}",
        )
        self.entity_description = description
        self._attr_extra_state_attributes = description.attributes or {}

    @property
    def native_value(self) -> float:
        """Return the value."""
        return self.entity_description.value_fn(self._radiator)

    @property
    def native_min_value(self) -> float:
        """Return the lowest value allowed."""
        return self.entity_description.limits_fn(self._radiator)[0]

    @property
    def native_max_value(self) -> float:
        """Return the highest value allowed."""
        return self.entity_description.limits_fn(self._radiator)[1]

    async def async_set_native_value(self, value: float) -> None:
        """Set the value."""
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
