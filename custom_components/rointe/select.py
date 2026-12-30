"""Display color of Rointe radiators."""

from __future__ import annotations

from rointesdk.device import RointeDevice

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN
from .coordinator import RointeConfigEntry, RointeDataUpdateCoordinator
from .device_manager import get_device_unique_id
from .entity import RointeRadiatorEntity

# The colors of the Rointe app. The radiator accepts any other, but doesn't adapt
# the text to it: on white, for example, the display is unreadable.
DISPLAY_COLORS = {
    "black": "#000000",
    "blue": "#0000ff",
    "green": "#0dff00",
    "lime": "#93e800",
    "orange": "#ffa600",
    "pink": "#ff0080",
    "purple": "#cc00ff",
    "red": "#f20000",
    "turquoise": "#0fd1a0",
    "yellow": "#f2ff00",
}
DISPLAY_COLOR_NAMES = {color: name for name, color in DISPLAY_COLORS.items()}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RointeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the display color from the config entry."""
    coordinator = entry.runtime_data

    coordinator.async_add_device_listener(
        entry,
        async_add_entities,
        lambda device: (
            [RointeDisplayColor(device, coordinator)]
            if device.color is not None and coordinator.device_manager.can_set("color")
            else []
        ),
    )


class RointeDisplayColor(RointeRadiatorEntity, SelectEntity):
    """The display color of a radiator."""

    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.CONFIG
    _attr_translation_key = "display_color"

    def __init__(
        self, radiator: RointeDevice, coordinator: RointeDataUpdateCoordinator
    ) -> None:
        """Initialize the display color."""
        super().__init__(
            coordinator,
            radiator,
            unique_id=f"{get_device_unique_id(radiator)}-display_color",
        )
        self._attr_options = list(DISPLAY_COLORS)

    @property
    def current_option(self) -> str | None:
        """Return the color, or None if it isn't one of the app's."""
        return DISPLAY_COLOR_NAMES.get((self._radiator.color or "").lower())

    async def async_select_option(self, option: str) -> None:
        """Set the color."""
        if not await self.device_manager.set_setting(
            self._radiator, "color", DISPLAY_COLORS[option]
        ):
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="set_setting_failed",
                translation_placeholders={"name": self._radiator.name},
            )

        self.async_write_ha_state()
