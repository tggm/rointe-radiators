"""On/off settings of Rointe radiators."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from rointesdk.device import RointeDevice

from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN
from .coordinator import RointeConfigEntry, RointeDataUpdateCoordinator
from .device_manager import RointeDeviceManager, get_device_unique_id, has_user_mode
from .entity import RointeRadiatorEntity


@dataclass(frozen=True, kw_only=True)
class RointeSwitchEntityDescription(SwitchEntityDescription):
    """Describe a Rointe on/off setting."""

    setting: str
    exists_fn: Callable[[RointeDevice], bool]
    # Defaults to set_setting with the setting.
    set_fn: (
        Callable[[RointeDeviceManager, RointeDevice, bool], Awaitable[bool]] | None
    ) = None


SWITCH_DESCRIPTIONS = [
    # Can be unlocked on the control panel, or remotely.
    RointeSwitchEntityDescription(
        key="panel_lock",
        translation_key="panel_lock",
        setting="block_local",
        exists_fn=lambda radiator: radiator.block_local is not None,
    ),
    # Can only be unlocked remotely.
    RointeSwitchEntityDescription(
        key="remote_panel_lock",
        translation_key="remote_panel_lock",
        setting="block_remote",
        exists_fn=lambda radiator: radiator.block_remote is not None,
    ),
    RointeSwitchEntityDescription(
        key="anti_frost",
        translation_key="anti_frost",
        setting="ice_mode",
        exists_fn=lambda radiator: True,
    ),
    RointeSwitchEntityDescription(
        key="user_mode",
        translation_key="user_mode",
        setting="user_mode",
        exists_fn=has_user_mode,
        set_fn=lambda manager, radiator, value: manager.set_user_mode(radiator, value),
    ),
    RointeSwitchEntityDescription(
        key="open_window_detection",
        translation_key="open_window_detection",
        setting="windows_open_mode",
        exists_fn=lambda radiator: radiator.windows_open_mode is not None,
    ),
    RointeSwitchEntityDescription(
        key="panel_sound",
        translation_key="panel_sound",
        setting="buzzer",
        exists_fn=lambda radiator: radiator.buzzer is not None,
    ),
]


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RointeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the on/off settings from the config entry."""
    coordinator = entry.runtime_data

    coordinator.async_add_device_listener(
        entry,
        async_add_entities,
        lambda device: [
            RointeSettingSwitch(device, coordinator, description)
            for description in SWITCH_DESCRIPTIONS
            if description.exists_fn(device)
            and coordinator.device_manager.can_set(description.setting)
        ],
    )


class RointeSettingSwitch(RointeRadiatorEntity, SwitchEntity):
    """An on/off setting of a radiator."""

    entity_description: RointeSwitchEntityDescription
    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(
        self,
        radiator: RointeDevice,
        coordinator: RointeDataUpdateCoordinator,
        description: RointeSwitchEntityDescription,
    ) -> None:
        """Initialize the setting."""
        super().__init__(
            coordinator,
            radiator,
            unique_id=f"{get_device_unique_id(radiator)}-{description.key}",
        )
        self.entity_description = description

    @property
    def is_on(self) -> bool:
        """Return True if the setting is on."""
        return bool(getattr(self._radiator, self.entity_description.setting))

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the setting on."""
        await self._async_set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the setting off."""
        await self._async_set(False)

    async def _async_set(self, value: bool) -> None:
        """Send the setting and update the radiator's entities."""
        description = self.entity_description
        if description.set_fn:
            success = await description.set_fn(
                self.device_manager, self._radiator, value
            )
        else:
            success = await self.device_manager.set_setting(
                self._radiator, description.setting, value
            )
        if not success:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="set_setting_failed",
                translation_placeholders={"name": self._radiator.name},
            )

        # User mode changes the limits of the climate and number entities.
        self.coordinator.async_update_listeners()
