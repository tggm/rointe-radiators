"""A sensor for the current Rointe radiator temperature."""

from __future__ import annotations

from datetime import datetime

from rointesdk.device import RointeDevice, ScheduleMode

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import (
    EntityCategory,
    UnitOfEnergy,
    UnitOfPower,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import StateType
from homeassistant.util import dt as dt_util

from .const import RointeOperationMode
from .coordinator import (
    RointeConfigEntry,
    RointeDataUpdateCoordinator,
    RointeSensorEntityDescription,
)
from .device_manager import get_device_unique_id
from .entity import RointeRadiatorEntity


def _get_energy_last_reset(radiator) -> datetime | None:
    """Get energy cycle last reset date."""
    if radiator.energy_data:
        return radiator.energy_data.start

    return None


def _get_energy_consumption(radiator) -> float | None:
    """Return device's consumption."""
    if radiator.energy_data:
        return radiator.energy_data.kwh

    return None


def _get_effective_power(radiator) -> float | None:
    """Return device's effective power."""
    if radiator.energy_data:
        return radiator.energy_data.effective_power

    return None


# status_warming values, shown on the control panel as no icon, heating and FZL.
HEATING_ELEMENT_STATES = {0: "idle", 1: "full_power", 2: "fuzzy_logic"}

SCHEDULE_PERIODS = {
    ScheduleMode.COMFORT: "comfort",
    ScheduleMode.ECO: "eco",
    ScheduleMode.NONE: "off",
}
SCHEDULE_NOT_IN_USE = "not_in_use"


def _get_schedule_period(radiator: RointeDevice) -> str:
    """Return the current schedule period, if the radiator follows the schedule."""
    if not radiator.power or radiator.mode != RointeOperationMode.AUTO:
        return SCHEDULE_NOT_IN_USE

    return SCHEDULE_PERIODS[
        radiator.get_current_schedule_mode(dt_util.get_default_time_zone())
    ]


SENSOR_DESCRIPTIONS = [
    # Current room temperature sensor (probe value).
    RointeSensorEntityDescription(
        key="current_temperature",
        translation_key="current_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda radiator: radiator.temp_probe,
        last_reset_fn=lambda radiator: None,
    ),
    # Energy usage in Kw/h.
    RointeSensorEntityDescription(
        key="energy_consumption",
        translation_key="energy_consumption",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        # Hourly values are often a few Wh, which rounds to 0.00 kWh.
        suggested_display_precision=3,
        state_class=SensorStateClass.TOTAL,
        value_fn=_get_energy_consumption,
        last_reset_fn=_get_energy_last_reset,
    ),
    # Effective power usage in W.
    RointeSensorEntityDescription(
        key="power",
        translation_key="effective_power",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.WATT,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=_get_effective_power,
        last_reset_fn=lambda radiator: None,
    ),
    RointeSensorEntityDescription(
        key="heating_element",
        translation_key="heating_element",
        device_class=SensorDeviceClass.ENUM,
        options=list(HEATING_ELEMENT_STATES.values()),
        value_fn=lambda radiator: HEATING_ELEMENT_STATES.get(radiator.status_warming),
        last_reset_fn=lambda radiator: None,
        exists_fn=lambda radiator: radiator.status_warming is not None,
    ),
    RointeSensorEntityDescription(
        key="schedule_period",
        translation_key="schedule_period",
        device_class=SensorDeviceClass.ENUM,
        options=[*SCHEDULE_PERIODS.values(), SCHEDULE_NOT_IN_USE],
        value_fn=_get_schedule_period,
        last_reset_fn=lambda radiator: None,
    ),
    RointeSensorEntityDescription(
        key="nominal_power",
        translation_key="nominal_power",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.WATT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda radiator: radiator.nominal_power,
        last_reset_fn=lambda radiator: None,
        exists_fn=lambda radiator: radiator.nominal_power > 0,
    ),
]

# Sensors that read the hourly energy records.
ENERGY_SENSORS = ("energy_consumption", "power")


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RointeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the radiator sensors from the config entry."""
    coordinator = entry.runtime_data

    coordinator.async_add_device_listener(
        entry,
        async_add_entities,
        lambda device: [
            RointeGenericSensor(device, coordinator, description)
            for description in SENSOR_DESCRIPTIONS
            if description.exists_fn(device)
            and (
                description.key not in ENERGY_SENSORS
                or coordinator.device_manager.client.supports_energy
            )
        ],
    )


class RointeGenericSensor(RointeRadiatorEntity, SensorEntity):
    """Generic radiator sensor."""

    entity_description: RointeSensorEntityDescription
    _attr_has_entity_name = True

    def __init__(
        self,
        radiator: RointeDevice,
        coordinator: RointeDataUpdateCoordinator,
        description: RointeSensorEntityDescription,
    ) -> None:
        """Initialize a generic sensor."""
        super().__init__(
            coordinator,
            radiator,
            unique_id=f"{get_device_unique_id(radiator)}-{description.key}",
        )

        self.entity_description = description

    @property
    def native_value(self) -> StateType:
        """Return the sensor value."""
        return self.entity_description.value_fn(self._radiator)

    @property
    def last_reset(self) -> datetime | None:
        """Return the last time the sensor was initialized, if relevant."""
        return self.entity_description.last_reset_fn(self._radiator)
