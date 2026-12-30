"""Rointe app data model."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable
import logging
from typing import Any

from rointesdk import RointeAuthError, RointeClient, RointeError, RointePlatform
from rointesdk.device import RointeDevice, ScheduleMode
from rointesdk.dto import EnergyConsumptionData

from homeassistant.components.climate import PRESET_COMFORT, PRESET_ECO, HVACMode
from homeassistant.exceptions import ConfigEntryAuthFailed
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

    def __init__(self, installation_id: str, client: RointeClient) -> None:
        """Initialize the device manager."""
        self.installation_id = installation_id
        self.client = client

        self.rointe_devices: dict[str, RointeDevice] = {}
        # Last raw API response per device, for diagnostics.
        self.raw_device_data: dict[str, dict] = {}
        # IDs in the installation, including devices that can't be read.
        self.listed_devices: set[str] = set()

        self._failing_devices: set[str] = set()
        # Nexa devices turned off here while following their schedule.
        self._auto_when_on: set[str] = set()

    async def update(self) -> dict[str, RointeDevice]:
        """Update the devices of the user's installation.

        Returns all known devices. Raises UpdateFailed if the device list can't be
        retrieved, and ConfigEntryAuthFailed if the account's password changed.
        """

        LOGGER.debug("Device manager updating")

        try:
            device_ids = await self.client.get_installation_devices(
                self.installation_id
            )
            self.listed_devices = set(device_ids)
            await asyncio.gather(*(self._update_device(id_) for id_ in device_ids))
        except RointeAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except RointeError as err:
            raise UpdateFailed(
                f"Unable to get the installation's devices: {err}"
            ) from err

        return self.rointe_devices

    async def _update_device(self, device_id: str) -> None:
        """Update a device, or mark it as unavailable if its data can't be read."""
        payload, energy_data = await asyncio.gather(
            self.client.get_device(device_id),
            self.client.get_latest_energy_stats(device_id),
            return_exceptions=True,
        )

        for result in (payload, energy_data):
            # Other errors are not expected: let them show up.
            if isinstance(result, BaseException) and (
                isinstance(result, RointeAuthError)
                or not isinstance(result, RointeError)
            ):
                raise result

        if isinstance(payload, BaseException):
            self._set_failed(device_id, f"can't be read: {payload}")
            return

        if isinstance(energy_data, BaseException):
            LOGGER.debug("No energy data for %s: %s", device_id, energy_data)
            energy_data = None

        try:
            device = self._add_or_update_device(payload, energy_data, device_id)
        except (KeyError, TypeError, ValueError, RointeError) as err:
            self._set_failed(device_id, f"has invalid data: {err!r}")
            return

        if device:
            self.rointe_devices[device_id] = device

    def _set_failed(self, device_id: str, problem: str) -> None:
        """Mark a device as unavailable. Log it once, until it works again."""
        level = logging.DEBUG if device_id in self._failing_devices else logging.WARNING
        self._failing_devices.add(device_id)

        device = self.rointe_devices.get(device_id)
        if device:
            device.hass_available = False
        # The ID can be the serial number, and logs are shared in public.
        name = device.name if device else f"with ID ending in {device_id[-4:]}"
        LOGGER.log(level, "Radiator %s %s", name, problem)

    def can_set(self, setting: str) -> bool:
        """Return True if the account's platform can change a setting."""
        return setting in self.client.writable_settings

    async def _send(self, description: str, command: Awaitable[Any]) -> bool:
        """Send a command. Return False if Rointe did not accept it."""
        try:
            await command
        except RointeError as err:
            LOGGER.debug("%s failed: %s", description, err)
            return False
        return True

    def _add_or_update_device(
        self,
        payload: dict[str, Any],
        energy_stats: EnergyConsumptionData | None,
        device_id: str,
    ) -> RointeDevice | None:
        """Process a device from the API and add or update it.

        Return the device if it's new or None if it's an existing one.
        """

        # Kept first: it explains any problem below.
        self.raw_device_data[device_id] = payload

        device_data = self.client.normalize_device(device_id, payload)
        device_data_data = device_data.get("data", None)

        if not device_data_data:
            self._set_failed(device_id, "has no data")
            return None

        # Existing device, update it.
        if device_id in self.rointe_devices:
            target_device = self.rointe_devices[device_id]

            if not target_device.hass_available:
                LOGGER.debug("Restoring device %s", target_device.name)
                target_device.hass_available = True

            target_device.update_data(device_data, energy_stats, None)
            self._failing_devices.discard(device_id)
            if target_device.power:
                self._auto_when_on.discard(device_id)

            LOGGER.debug(
                "Updating existing device [%s]",
                device_data_data.get("name", "N/A"),
            )

            return None

        # New device.
        device_type = device_data["data"]["type"]

        if device_type not in ROINTE_SUPPORTED_DEVICES:
            if device_id not in self._failing_devices:
                LOGGER.warning("Ignoring Rointe device of type %s", device_type)
                self._failing_devices.add(device_id)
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
            if (
                device.mode == RointeOperationMode.AUTO
                or device.id in self._auto_when_on
            ):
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

        if not await self._send(
            "set_device_temp", self.client.set_device_temp(device, new_temp)
        ):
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

        if not await self._send(
            "set_device_mode", self.client.set_device_mode(device, hvac_mode, temp)
        ):
            return False

        # Update the device's internal status
        if hvac_mode == HVACMode.OFF:
            # Off is also manual mode on Nexa, so the schedule must be remembered.
            if (
                self.client.platform is RointePlatform.NEXA
                and device.mode == RointeOperationMode.AUTO
            ):
                self._auto_when_on.add(device.id)
            device.power = False
            device.preset = HVACMode.OFF

        elif hvac_mode == HVACMode.HEAT:
            device.temp = device.comfort_temp if temp is None else temp
            device.power = True
            device.mode = RointeOperationMode.MANUAL.value
            device.preset = RointePreset.NONE

        elif hvac_mode == HVACMode.AUTO:
            current_mode: ScheduleMode = device.get_current_schedule_mode(
                self.client.time_zone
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

        if not await self._send(
            "set_device_preset_temp",
            self.client.set_device_preset_temp(device, preset, temp),
        ):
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

        if not await self._send(
            "set_device_setting", self.client.set_device_setting(device, setting, value)
        ):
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

        try:
            sent = await self.client.set_device_user_mode(
                device, enabled, min_temp, max_temp
            )
        except RointeError as err:
            LOGGER.debug("set_device_user_mode failed: %s", err)
            return False

        # The SDK moved the target, eco and comfort into the user mode range.
        for field, value in sent.items():
            setattr(device, USER_MODE_ATTRIBUTES[field], value)

        return True

    async def _set_device_preset(self, device: RointeDevice, preset: str) -> bool:
        """Set device preset mode."""

        if not await self._send(
            "set_device_preset", self.client.set_device_preset(device, preset)
        ):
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
