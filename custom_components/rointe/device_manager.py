"""Rointe app data model."""

from __future__ import annotations

import asyncio
from datetime import datetime

from rointesdk.device import RointeDevice, ScheduleMode
from rointesdk.dto import EnergyConsumptionData
from rointesdk.rointe_api import ApiResponse, RointeAPI

from homeassistant.components.climate import PRESET_COMFORT, PRESET_ECO, HVACMode
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import UpdateFailed

from .const import (
    LOGGER,
    RADIATOR_DEFAULT_TEMPERATURE,
    ROINTE_SUPPORTED_DEVICES,
    RointeCommand,
    RointeOperationMode,
    RointePreset,
)


def get_device_unique_id(device: RointeDevice) -> str:
    """Return the device's serial number, or its API ID if it has none.

    Rointe Connect and Rointe Nexa use different API IDs for the same device.
    """
    return device.serialnumber or device.id


# Fields set_device_user_mode sends, and their device attributes.
USER_MODE_ATTRIBUTES = {
    "user_mode": "user_mode",
    "um_min_temp": "um_min_temp",
    "um_max_temp": "um_max_temp",
    "temp": "temp",
    "eco": "eco_temp",
    "comfort": "comfort_temp",
}


def has_user_mode(device: RointeDevice) -> bool:
    """Return True if the device reports user mode and its limits.

    rointesdk reads missing user mode limits as 0.
    """
    return device.user_mode_supported() and device.um_max_temp > 0


class RointeDeviceManager:
    """Device Manager."""

    def __init__(
        self,
        username: str,
        password: str,
        installation_id: str,
        hass: HomeAssistant,
        rointe_api: RointeAPI,
    ) -> None:
        """Initialize the device manager."""
        self.username = username
        self.password = password
        self.installation_id = installation_id
        self.rointe_api = rointe_api

        self.hass = hass
        self.auth_token = None
        self.auth_token_expire_date: datetime | None = None

        self.rointe_devices: dict[str, RointeDevice] = {}
        # Last raw API response per device, for diagnostics.
        self.raw_device_data: dict[str, dict] = {}

    async def update(self) -> dict[str, RointeDevice]:
        """Update the devices of the user's installation.

        Returns all known devices. Raises UpdateFailed if the device list can't be
        retrieved.
        """

        LOGGER.debug("Device manager updating")

        installation_devices_response: ApiResponse = (
            await self.hass.async_add_executor_job(
                self.rointe_api.get_installation_devices, self.installation_id
            )
        )

        if not installation_devices_response.success:
            raise UpdateFailed(
                "Unable to get the installation's devices: "
                f"{installation_devices_response.error_message}"
            )

        user_device_ids: list[str] = installation_devices_response.data

        # device_id -> (base data future, energy data future)
        device_data_futures: dict[str, tuple[asyncio.Future, asyncio.Future]] = {}
        pending_futures: list[asyncio.Future] = []

        # Dispatch API calls for all devices, in all zones. Each device requires a call
        # to retrieve its base data and another one for energy data.
        for device_id in user_device_ids:
            LOGGER.debug("Found device ID: %s", device_id)
            futures = (
                self.hass.async_add_executor_job(self.rointe_api.get_device, device_id),
                self.hass.async_add_executor_job(
                    self.rointe_api.get_latest_energy_stats, device_id
                ),
            )

            pending_futures.extend([futures[0], futures[1]])
            device_data_futures[device_id] = futures

        # Gather all futures.
        await asyncio.gather(*pending_futures)

        # Process all completed device data futures.
        for device_id, device_futures in device_data_futures.items():
            base_data_response: ApiResponse = device_futures[0].result()
            energy_data_response: ApiResponse = device_futures[1].result()

            try:
                new_device = await self._process_api_data(
                    base_data_response, device_id, energy_data_response
                )
            except (KeyError, TypeError, ValueError) as err:
                LOGGER.warning("Invalid data for device %s: %r", device_id, err)
                if device_id in self.rointe_devices:
                    self.rointe_devices[device_id].hass_available = False
                continue

            if new_device:
                self.rointe_devices[device_id] = new_device

        return self.rointe_devices

    async def _process_api_data(
        self,
        base_data_response: ApiResponse,
        device_id: str,
        energy_data_response: ApiResponse,
    ) -> RointeDevice | None:
        """Process the data related to a single device."""

        LOGGER.debug("Processing data for device ID: %s", device_id)

        if base_data_response.success:
            base_data = base_data_response.data
        else:
            LOGGER.warning(
                "Failed getting device status for %s. Error: %s",
                device_id,
                base_data_response.error_message,
            )

            # Mark the device as unavailable on our existing devices cache.
            if device_id in self.rointe_devices:
                self.rointe_devices[device_id].hass_available = False

            return None

        if energy_data_response.success:
            energy_data = energy_data_response.data
        else:
            energy_data = None

        return self._add_or_update_device(base_data, energy_data, device_id)

    def _add_or_update_device(
        self,
        device_data,
        energy_stats: EnergyConsumptionData,
        device_id: str,
    ) -> RointeDevice:
        """Process a device from the API and add or update it.

        Return the device if it's new or None if it's an existing one.
        """

        device_data_data = device_data.get("data", None)

        if not device_data_data:
            LOGGER.warning("Device ID %s has no valid data", device_id)
            if device_id in self.rointe_devices:
                self.rointe_devices[device_id].hass_available = False
            return None

        self.raw_device_data[device_id] = device_data

        # Existing device, update it.
        if device_id in self.rointe_devices:
            target_device = self.rointe_devices[device_id]

            if not target_device.hass_available:
                LOGGER.debug("Restoring device %s", target_device.name)
                target_device.hass_available = True

            target_device.update_data(device_data, energy_stats, None)

            LOGGER.debug(
                "Updating existing device [%s]",
                device_data_data.get("name", "N/A"),
            )

            return None

        # New device.
        device_type = device_data["data"]["type"]

        if device_type not in ROINTE_SUPPORTED_DEVICES:
            LOGGER.warning("Ignoring Rointe device of type %s", device_type)
            return None

        firmware_data = device_data.get("firmware", None)
        LOGGER.debug(
            "Found new device %s [%s] - %s. FW: %s",
            device_data_data.get("name", "N/A"),
            device_data_data.get("type", "N/A"),
            device_data_data.get("product_version", "N/A"),
            firmware_data.get("firmware_version_device", "N/A")
            if firmware_data
            else "N/A",
        )

        return RointeDevice(
            device_info=device_data,
            device_id=device_id,
            energy_data=energy_stats,
            latest_fw=None,
        )

    async def send_command(
        self, device: RointeDevice, command: RointeCommand, arg
    ) -> bool:
        """Send command to the device."""

        LOGGER.debug(
            "Sending command [%s] to device ID [%s]. Args: %s",
            command,
            device.name,
            arg,
        )

        if command == RointeCommand.SET_TEMP:
            return await self._set_device_temp(device, arg)

        if command == RointeCommand.SET_PRESET:
            return await self._set_device_preset(device, arg)

        if command == RointeCommand.TURN_ON:
            if device.mode == RointeOperationMode.AUTO:
                return await self._set_device_mode(device, HVACMode.AUTO)
            arg = HVACMode.HEAT

        if command in (RointeCommand.SET_HVAC_MODE, RointeCommand.TURN_ON):
            if arg == HVACMode.HEAT and device.mode == RointeOperationMode.MANUAL:
                # The radiator keeps its manual target while off.
                return await self._set_device_mode(device, arg, device.temp)
            return await self._set_device_mode(device, arg)

        LOGGER.warning("Ignoring unsupported command: %s", command)
        return False

    async def _set_device_temp(self, device: RointeDevice, new_temp: float) -> bool:
        """Set device temperature."""

        result: ApiResponse = await self.hass.async_add_executor_job(
            self.rointe_api.set_device_temp, device, new_temp
        )

        if not result.success:
            LOGGER.debug("_set_device_temp failed: %s", result.error_message)
            return False

        # Update the device internal status
        device.temp = new_temp
        device.mode = RointeOperationMode.MANUAL.value
        device.power = True

        if new_temp == device.comfort_temp:
            device.preset = RointePreset.COMFORT
        elif new_temp == device.eco_temp:
            device.preset = RointePreset.ECO
        elif new_temp == device.ice_temp:
            device.preset = RointePreset.ICE
        else:
            device.preset = RointePreset.NONE

        return True

    async def _set_device_mode(
        self, device: RointeDevice, hvac_mode: str, temp: float | None = None
    ) -> bool:
        """Set the device hvac mode, with an optional target for heat mode."""

        result = await self.hass.async_add_executor_job(
            self.rointe_api.set_device_mode, device, hvac_mode, temp
        )

        if not result.success:
            LOGGER.debug("_set_device_mode failed: %s", result.error_message)
            return False

        # Update the device's internal status
        if hvac_mode == HVACMode.OFF:
            device.power = False
            device.preset = HVACMode.OFF

        elif hvac_mode == HVACMode.HEAT:
            device.temp = device.comfort_temp if temp is None else temp
            device.power = True
            device.mode = RointeOperationMode.MANUAL.value
            device.preset = RointePreset.NONE

        elif hvac_mode == HVACMode.AUTO:
            current_mode: ScheduleMode = device.get_current_schedule_mode(
                self.rointe_api.time_zone
            )

            # Set the appropriate temperature and preset according to the schedule.
            if current_mode == ScheduleMode.COMFORT:
                device.temp = device.comfort_temp
                device.preset = RointePreset.COMFORT
            elif current_mode == ScheduleMode.ECO:
                device.temp = device.eco_temp
                device.preset = RointePreset.ECO
            elif device.ice_mode:
                device.temp = device.ice_temp
                device.preset = RointePreset.ICE
            else:
                device.temp = RADIATOR_DEFAULT_TEMPERATURE

            device.power = True
            device.mode = RointeOperationMode.AUTO.value

        return True

    async def set_preset_temp(
        self, device: RointeDevice, preset: RointePreset, temp: float
    ) -> bool:
        """Set the comfort or eco temperature."""

        result: ApiResponse = await self.hass.async_add_executor_job(
            self.rointe_api.set_device_preset_temp, device, preset, temp
        )

        if not result.success:
            LOGGER.debug("set_preset_temp failed: %s", result.error_message)
            return False

        # Same rule as the SDK: a radiator running the preset gets the new target.
        if device.power and device.preset == preset:
            device.temp = temp

        if preset == RointePreset.COMFORT:
            device.comfort_temp = temp
        else:
            device.eco_temp = temp

        return True

    async def set_setting(
        self, device: RointeDevice, setting: str, value: bool | float | str
    ) -> bool:
        """Change a setting, named as its device attribute and API field."""

        result: ApiResponse = await self.hass.async_add_executor_job(
            self.rointe_api.set_device_setting, device, setting, value
        )

        if not result.success:
            LOGGER.debug("set_setting %s failed: %s", setting, result.error_message)
            return False

        setattr(device, setting, value)
        return True

    async def set_user_mode(
        self,
        device: RointeDevice,
        enabled: bool,
        min_temp: float | None = None,
        max_temp: float | None = None,
    ) -> bool:
        """Turn user mode on or off, optionally with new limits."""

        result: ApiResponse = await self.hass.async_add_executor_job(
            self.rointe_api.set_device_user_mode, device, enabled, min_temp, max_temp
        )

        if not result.success:
            LOGGER.debug("set_user_mode failed: %s", result.error_message)
            return False

        # The SDK moved the target, eco and comfort into the user mode range.
        for field, value in result.data.items():
            setattr(device, USER_MODE_ATTRIBUTES[field], value)

        return True

    async def _set_device_preset(self, device: RointeDevice, preset: str) -> bool:
        """Set device preset mode."""

        result = await self.hass.async_add_executor_job(
            self.rointe_api.set_device_preset, device, preset
        )

        if not result.success:
            LOGGER.debug("_set_device_preset failed: %s", result.error_message)
            return False

        # Update the device internal status
        if preset == PRESET_COMFORT:
            device.power = True
            device.temp = device.comfort_temp
            device.mode = RointeOperationMode.MANUAL.value
            device.preset = RointePreset.COMFORT
        elif preset == PRESET_ECO:
            device.power = True
            device.temp = device.eco_temp
            device.mode = RointeOperationMode.MANUAL.value
            device.preset = RointePreset.ECO
        elif preset == RointePreset.ICE:
            device.power = True
            device.temp = device.ice_temp
            device.mode = RointeOperationMode.MANUAL.value
            device.preset = RointePreset.ICE

        return True
