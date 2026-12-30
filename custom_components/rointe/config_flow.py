"""Config flow for Rointe Heaters integration."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from rointesdk import (
    RointeAccountNotFoundError,
    RointeAuthError,
    RointeError,
    RointePlatform,
    create_client,
)
import voluptuous as vol

from homeassistant.config_entries import (
    SOURCE_RECONFIGURE,
    ConfigFlow,
    ConfigFlowResult,
)
from homeassistant.helpers.aiohttp_client import async_get_clientsession
import homeassistant.helpers.config_validation as cv
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from .const import (
    CONF_INSTALLATION,
    CONF_PASSWORD,
    CONF_PLATFORM,
    CONF_USERNAME,
    DOMAIN,
    LOGGER,
)

STEP_USER_DATA_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_PLATFORM, default=RointePlatform.CONNECT.value): (
            SelectSelector(
                SelectSelectorConfig(
                    options=[platform.value for platform in RointePlatform],
                    mode=SelectSelectorMode.LIST,
                    translation_key="platform",
                )
            )
        ),
        vol.Required(CONF_USERNAME): cv.string,
        vol.Required(CONF_PASSWORD): cv.string,
    }
)
STEP_REAUTH_DATA_SCHEMA = vol.Schema({vol.Required(CONF_PASSWORD): cv.string})


class RointeConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the config flow for Rointe Heaters."""

    VERSION = 1

    def __init__(self) -> None:
        """Config flow init."""
        self._account: dict[str, Any] = {}
        self._installations: dict[str, str] = {}

    async def _async_check_account(self, account: Mapping[str, Any]) -> str | None:
        """Log in and get the installations. Return an error code if it fails.

        The only place that picks the platform.
        """
        client = create_client(
            account.get(CONF_PLATFORM, RointePlatform.CONNECT),
            async_get_clientsession(self.hass),
            account[CONF_USERNAME],
            account[CONF_PASSWORD],
        )

        try:
            await client.login()
        except RointeAccountNotFoundError:
            return "account_not_found"
        except RointeAuthError:
            return "invalid_auth"
        except RointeError as err:
            LOGGER.error("Error logging in to Rointe: %s", err)
            return "cannot_connect"

        try:
            self._installations = await client.get_installations()
        except RointeError as err:
            LOGGER.error("Error retrieving installations: %s", err)
            return "unable_get_installations"

        return None

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Step: account platform and credentials."""
        return await self._async_step_account("user", user_input, {})

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Step: change the account, for example after moving it to Rointe Nexa."""
        entry = self._get_reconfigure_entry()
        return await self._async_step_account(
            "reconfigure",
            user_input,
            {
                CONF_PLATFORM: entry.data.get(
                    CONF_PLATFORM, RointePlatform.CONNECT.value
                ),
                CONF_USERNAME: entry.data[CONF_USERNAME],
            },
        )

    async def _async_step_account(
        self,
        step_id: str,
        user_input: dict[str, Any] | None,
        suggested_values: dict[str, Any],
    ) -> ConfigFlowResult:
        """Ask for an account until it works, then for its installation."""
        errors: dict[str, str] = {}

        if user_input is not None:
            if error := await self._async_check_account(user_input):
                errors["base"] = error
                suggested_values = user_input
            else:
                self._account = user_input
                return await self.async_step_installation()

        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(
                STEP_USER_DATA_SCHEMA, suggested_values
            ),
            errors=errors,
        )

    async def async_step_installation(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Select the installation."""
        if not user_input:
            if not self._installations:
                return self.async_abort(reason="no_installations")

            installation_choices = [
                SelectOptionDict(value=key, label=name)
                for key, name in self._installations.items()
            ]

            return self.async_show_form(
                step_id="installation",
                data_schema=vol.Schema(
                    {
                        vol.Required(CONF_INSTALLATION): SelectSelector(
                            SelectSelectorConfig(
                                options=installation_choices,
                                mode=SelectSelectorMode.DROPDOWN,
                            )
                        )
                    }
                ),
            )

        installation_id = user_input[CONF_INSTALLATION]
        data = {**self._account, CONF_INSTALLATION: installation_id}
        entry = await self.async_set_unique_id(installation_id)

        if self.source == SOURCE_RECONFIGURE:
            # The installation can be the entry's own, but not another entry's.
            reconfigure_entry = self._get_reconfigure_entry()
            if entry and entry.entry_id != reconfigure_entry.entry_id:
                return self.async_abort(reason="already_configured")

            # Radiators are identified by serial number, so their entities and
            # history stay if the new account reports the same ones.
            return self.async_update_reload_and_abort(
                reconfigure_entry, unique_id=installation_id, data=data
            )

        self._abort_if_unique_id_configured()
        return self.async_create_entry(
            title=self._installations[installation_id], data=data
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Start a new login after Rointe rejected the password."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the account's new password."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}

        if user_input is not None:
            account = {**entry.data, **user_input}
            if error := await self._async_check_account(account):
                errors["base"] = error
            elif entry.data[CONF_INSTALLATION] not in self._installations:
                errors["base"] = "installation_not_found"
            else:
                return self.async_update_reload_and_abort(
                    entry, data_updates=user_input
                )

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=STEP_REAUTH_DATA_SCHEMA,
            errors=errors,
            description_placeholders={"username": entry.data[CONF_USERNAME]},
        )
