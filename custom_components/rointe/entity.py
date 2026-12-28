"""Rointe devices entity model."""

from __future__ import annotations

from datetime import datetime

from homeassistant.core import CALLBACK_TYPE, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, ROINTE_MANUFACTURER

# The radiator applies a change from the cloud within a couple of seconds.
DEVICE_SYNC_DELAY = 5
from .coordinator import RointeDataUpdateCoordinator
from .device_manager import RointeDevice, RointeDeviceManager, get_device_unique_id


class RointeBaseEntity(CoordinatorEntity):
    """Rointe entity base class."""

    def __init__(
        self, coordinator: RointeDataUpdateCoordinator, unique_id: str
    ) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        self._attr_unique_id = unique_id

    @property
    def device_manager(self) -> RointeDeviceManager:
        """Return the device manager."""
        return self.coordinator.device_manager


class RointeRadiatorEntity(RointeBaseEntity):
    """Base class for entities that support a Radiator device (climate and sensors)."""

    def __init__(
        self,
        coordinator: RointeDataUpdateCoordinator,
        radiator: RointeDevice,
        unique_id: str,
    ) -> None:
        """Initialize the entity."""
        super().__init__(coordinator, unique_id)
        self._radiator = radiator
        self._cancel_refresh: CALLBACK_TYPE | None = None

    @callback
    def async_refresh_after_device_sync(self) -> None:
        """Refresh once the radiator applied a change that it adjusts other values for."""
        if self._cancel_refresh:
            self._cancel_refresh()
        self._cancel_refresh = async_call_later(
            self.hass, DEVICE_SYNC_DELAY, self._async_refresh
        )

    async def _async_refresh(self, _now: datetime) -> None:
        """Refresh the radiators."""
        self._cancel_refresh = None
        await self.coordinator.async_request_refresh()

    async def async_will_remove_from_hass(self) -> None:
        """Cancel a pending refresh."""
        if self._cancel_refresh:
            self._cancel_refresh()
        await super().async_will_remove_from_hass()

    @property
    def device_info(self) -> DeviceInfo:
        """Return a device description for device registry."""

        if self._radiator.rointe_product:
            product_name = self._radiator.rointe_product.product_name
        else:
            product_name = (
                f"{self._radiator.type.capitalize()} "
                f"{self._radiator.product_version.capitalize()}"
            )

        return DeviceInfo(
            # The API ID links to the device registered by versions before 2.7.0.
            identifiers={
                (DOMAIN, get_device_unique_id(self._radiator)),
                (DOMAIN, self._radiator.id),
            },
            manufacturer=ROINTE_MANUFACTURER,
            name=self._radiator.name,
            model=product_name,
            serial_number=self._radiator.serialnumber or None,
            sw_version=self._radiator.firmware_version,
        )

    @property
    def available(self) -> bool:
        """Return True if entity is available."""
        return super().available and self._radiator.hass_available
