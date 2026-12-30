"""Rointe devices entity model."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, ROINTE_MANUFACTURER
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

        if self._radiator.nominal_power > 0:
            product_name = f"{product_name} ({self._radiator.nominal_power} W)"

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
