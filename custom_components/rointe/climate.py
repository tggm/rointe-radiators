"""Support for Rointe Climate."""

from __future__ import annotations

from typing import Any

from rointesdk.device import RointeDevice

from homeassistant.components.climate import (
    PRESET_COMFORT,
    PRESET_ECO,
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import LOGGER, RointeCommand, RointeOperationMode, RointePreset
from .coordinator import RointeConfigEntry, RointeDataUpdateCoordinator
from .device_manager import get_device_unique_id
from .entity import RointeRadiatorEntity

AVAILABLE_HVAC_MODES: list[HVACMode] = [HVACMode.OFF, HVACMode.HEAT, HVACMode.AUTO]
AVAILABLE_PRESETS: list[str] = [
    RointePreset.ECO,
    RointePreset.COMFORT,
    RointePreset.ICE,
]

ROINTE_HASS_MAP = {
    RointePreset.ECO: PRESET_ECO,
    RointePreset.COMFORT: PRESET_COMFORT,
    RointePreset.ICE: RointePreset.ICE,
}

RADIATOR_TEMP_STEP = 0.5
RADIATOR_TEMP_MIN = 7.0
RADIATOR_TEMP_MAX = 30.0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RointeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the radiator climate entity from the config entry."""
    coordinator = entry.runtime_data

    coordinator.async_add_device_listener(
        entry, async_add_entities, lambda device: [RointeHaClimate(device, coordinator)]
    )


class RointeHaClimate(RointeRadiatorEntity, ClimateEntity):
    """Climate entity."""

    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.PRESET_MODE
        | ClimateEntityFeature.TURN_ON
        | ClimateEntityFeature.TURN_OFF
    )
    _attr_target_temperature_step = RADIATOR_TEMP_STEP
    _attr_hvac_modes = AVAILABLE_HVAC_MODES
    _attr_preset_modes = AVAILABLE_PRESETS

    _attr_has_entity_name = True
    _attr_name = None
    _attr_translation_key = "radiator"

    def __init__(
        self,
        radiator: RointeDevice,
        coordinator: RointeDataUpdateCoordinator,
    ) -> None:
        """Init the Climate entity."""

        super().__init__(
            coordinator, radiator, unique_id=get_device_unique_id(radiator)
        )

    @property
    def native_target_temperature(self) -> float | None:
        """Return the target temperature, or None if the device is off."""
        target = self._stored_target_temperature()
        if (
            target is None
            or not (self._radiator.user_mode_supported() and self._radiator.user_mode)
            or self._radiator.preset == RointePreset.ICE
        ):
            return target

        # In user mode the radiator limits itself, but a change made on the panel
        # or by another app can leave the stored target outside the range.
        return min(max(target, self.min_temp), self.max_temp)

    def _stored_target_temperature(self) -> float | None:
        """Return the target temperature stored in the cloud."""

        if (
            self._radiator.mode == RointeOperationMode.MANUAL
            and not self._radiator.power
        ) or (
            self._radiator.mode == RointeOperationMode.AUTO
            and self._radiator.preset == RointePreset.OFF
        ):
            return None

        if self._radiator.mode == RointeOperationMode.AUTO:
            if self._radiator.preset == RointePreset.ECO:
                return self._radiator.eco_temp
            if self._radiator.preset == RointePreset.COMFORT:
                return self._radiator.comfort_temp
            if self._radiator.preset == RointePreset.ICE:
                return self._radiator.ice_temp

        return self._radiator.temp

    @property
    def native_current_temperature(self) -> float:
        """Get current temperature (Probe)."""
        return self._radiator.temp_probe

    @property
    def max_temp(self) -> float:
        """Max selectable temperature."""
        if self._radiator.user_mode_supported() and self._radiator.user_mode:
            return self._radiator.um_max_temp

        return RADIATOR_TEMP_MAX

    @property
    def min_temp(self) -> float:
        """Minimum selectable temperature."""
        if self._radiator.user_mode_supported() and self._radiator.user_mode:
            return self._radiator.um_min_temp

        return RADIATOR_TEMP_MIN

    @property
    def hvac_mode(self) -> HVACMode:
        """Return the current HVAC mode."""
        if not self._radiator.power:
            return HVACMode.OFF

        if self._radiator.mode == RointeOperationMode.AUTO:
            return HVACMode.AUTO

        return HVACMode.HEAT

    @property
    def hvac_action(self) -> HVACAction:
        """Return the current HVAC action."""

        # Check power first: in auto mode Rointe reports status "off" both when the
        # radiator is turned off and when it waits for the next schedule slot.
        if not self._radiator.power:
            return HVACAction.OFF

        # On, waiting for the schedule to activate.
        if (
            self._radiator.mode == RointeOperationMode.AUTO.value
            and self._radiator.preset == HVACMode.OFF
        ):
            return HVACAction.IDLE

        # Otherwise, it's heating.
        return HVACAction.HEATING

    @property
    def preset_mode(self) -> str | None:
        """Convert the device's preset to HA preset modes."""

        # Also captures "none" (man mode, temperature outside presets)
        return ROINTE_HASS_MAP.get(self._radiator.preset)

    async def async_set_temperature(self, **kwargs: Any) -> None:
        """Set new target temperature."""

        target_temperature = kwargs[ATTR_TEMPERATURE]

        LOGGER.debug("Setting temperature to %s", target_temperature)

        # Round to the nearest half value.
        rounded_temp = round(target_temperature * 2) / 2

        if not await self.device_manager.send_command(
            self._radiator, RointeCommand.SET_TEMP, rounded_temp
        ):
            raise HomeAssistantError(
                f"Failed to set temperature for {self._radiator.name}"
            )

        await self._signal_thermostat_update()

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        """Set new target hvac mode."""

        LOGGER.debug("Setting HVAC mode to %s", hvac_mode)

        if not await self.device_manager.send_command(
            self._radiator, RointeCommand.SET_HVAC_MODE, hvac_mode
        ):
            raise HomeAssistantError(
                f"Failed to set HVAC mode for {self._radiator.name}"
            )

        await self._signal_thermostat_update()

    async def async_turn_on(self) -> None:
        """Turn on in the previous mode, keeping the manual target temperature."""
        LOGGER.debug("Turning on")

        if not await self.device_manager.send_command(
            self._radiator, RointeCommand.TURN_ON, None
        ):
            raise HomeAssistantError(f"Failed to turn on {self._radiator.name}")

        await self._signal_thermostat_update()

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        """Set new target preset mode."""
        LOGGER.debug("Setting preset mode: %s", preset_mode)

        if not await self.device_manager.send_command(
            self._radiator, RointeCommand.SET_PRESET, preset_mode
        ):
            raise HomeAssistantError(
                f"Failed to set HVAC preset for {self._radiator.name}"
            )

        await self._signal_thermostat_update()

    async def _signal_thermostat_update(self) -> None:
        """Signal a radiator change."""

        # Update the data
        await self.coordinator.async_refresh()
