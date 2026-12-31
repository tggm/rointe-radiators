"""Config flow for Rointe Heaters integration."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

import probatio
from rointesdk import (
    RointeAccountNotFoundError,
    RointeAccountNotMigratedError,
    RointeAuthError,
    RointeClient,
    RointeError,
    RointeLoginError,
    RointePlatform,
    RointeResponseError,
    create_client,
)

from homeassistant.config_entries import (
    SOURCE_RECONFIGURE,
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
)
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .const import (
    CONF_INSTALLATION,
    CONF_PASSWORD,
    CONF_PLATFORM,
    CONF_USERNAME,
    DOMAIN,
    LOGGER,
    ROINTE_SUPPORTED_DEVICES,
)

PASSWORD_SELECTOR = TextSelector(
    TextSelectorConfig(type=TextSelectorType.PASSWORD, autocomplete="current-password")
)
STEP_USER_DATA_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_PLATFORM, default=RointePlatform.CONNECT.value): (
            SelectSelector(
                SelectSelectorConfig(
                    options=[platform.value for platform in RointePlatform],
                    mode=SelectSelectorMode.LIST,
                    translation_key="platform",
                )
            )
        ),
        probatio.Required(CONF_USERNAME): TextSelector(
            TextSelectorConfig(type=TextSelectorType.EMAIL, autocomplete="username")
        ),
        probatio.Required(probatio.Secret(CONF_PASSWORD)): PASSWORD_SELECTOR,
    }
)
STEP_REAUTH_DATA_SCHEMA = probatio.Schema(
    {probatio.Required(probatio.Secret(CONF_PASSWORD)): PASSWORD_SELECTOR}
)


class RadiatorChanges:
    """What changing the account does to the radiators of an entry."""

    def __init__(self) -> None:
        """Start without radiators."""
        self.kept: list[str] = []
        self.added: list[str] = []
        self.missing: list[str] = []
        self.unread = 0

    @property
    def any(self) -> bool:
        """Return True if the entry would not have the same radiators."""
        return bool(self.added or self.missing or self.unread)


class RointeConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the config flow for Rointe Heaters."""

    VERSION = 1

    def __init__(self) -> None:
        """Config flow init."""
        self._account: dict[str, Any] = {}
        self._installations: dict[str, str] = {}
        self._client: RointeClient | None = None
        self._data: dict[str, Any] = {}
        self._changes = RadiatorChanges()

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
        except RointeAccountNotMigratedError:
            return "account_not_migrated"
        except RointeResponseError as err:
            # Not debug: Rointe may have changed its answer to a wrong password.
            LOGGER.warning("Rointe refused the login: %s", err)
            if isinstance(err, RointeLoginError):
                return "login_refused"
            return "cannot_connect"
        except RointeError as err:
            LOGGER.debug("Error logging in to Rointe: %s", err)
            return "cannot_connect"
        except Exception:  # noqa: BLE001
            LOGGER.exception("Unexpected error logging in to Rointe")
            return "unknown"

        try:
            self._installations = await client.get_installations()
        except RointeError as err:
            LOGGER.debug("Error retrieving installations: %s", err)
            return "unable_get_installations"
        except Exception:  # noqa: BLE001
            LOGGER.exception("Unexpected error retrieving installations")
            return "unknown"

        self._client = client
        return None

    async def _async_compare_radiators(
        self, entry: ConfigEntry, installation_id: str
    ) -> RadiatorChanges:
        """Compare an installation's radiators with those the entry has now."""
        if TYPE_CHECKING:
            assert self._client is not None
        changes = RadiatorChanges()
        entry_devices = {
            device.id: device
            for device in dr.async_entries_for_config_entry(
                dr.async_get(self.hass), entry.entry_id
            )
        }

        for device_id in await self._client.get_installation_devices(installation_id):
            try:
                payload = self._client.normalize_device(
                    device_id, await self._client.get_device(device_id)
                )
                data = payload["data"]
                serial = payload.get("serialnumber") or device_id
                name, supported = data["name"], data["type"] in ROINTE_SUPPORTED_DEVICES
            except RointeAuthError:
                raise
            except (RointeError, KeyError, TypeError) as err:
                LOGGER.debug("Can't read a radiator of the new account: %r", err)
                changes.unread += 1
                continue
            if not supported:
                continue

            identifiers = {(DOMAIN, str(serial)), (DOMAIN, device_id)}
            for device in entry_devices.values():
                if identifiers & device.identifiers:
                    changes.kept.append(device.name_by_user or device.name or name)
                    del entry_devices[device.id]
                    break
            else:
                changes.added.append(name)

        changes.missing = [
            device.name_by_user or device.name or "?"
            for device in entry_devices.values()
        ]
        return changes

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
            return self._show_installation_form()

        installation_id = user_input[CONF_INSTALLATION]
        data = {**self._account, CONF_INSTALLATION: installation_id}
        entry = await self.async_set_unique_id(installation_id)

        if self.source == SOURCE_RECONFIGURE:
            # The installation can be the entry's own, but not another entry's.
            reconfigure_entry = self._get_reconfigure_entry()
            if entry and entry.entry_id != reconfigure_entry.entry_id:
                return self.async_abort(reason="already_configured")

            self._data = data
            try:
                self._changes = await self._async_compare_radiators(
                    reconfigure_entry, installation_id
                )
            except RointeError as err:
                LOGGER.debug("Error reading the new installation: %s", err)
                return self._show_installation_form("cannot_connect")

            if not self._changes.kept and not self._changes.added:
                if self._changes.unread:
                    return self._show_installation_form("cannot_connect")
                return self.async_abort(reason="no_supported_devices")

            old_platform = reconfigure_entry.data.get(
                CONF_PLATFORM, RointePlatform.CONNECT
            )
            if data[CONF_PLATFORM] == old_platform and not self._changes.any:
                return self._async_change_account()
            return await self.async_step_reconfigure_confirm()

        self._abort_if_unique_id_configured()
        return self.async_create_entry(
            title=self._installations[installation_id], data=data
        )

    def _show_installation_form(self, error: str | None = None) -> ConfigFlowResult:
        """Show the installations of the account."""
        return self.async_show_form(
            step_id="installation",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_INSTALLATION): SelectSelector(
                        SelectSelectorConfig(
                            options=[
                                SelectOptionDict(value=key, label=name)
                                for key, name in self._installations.items()
                            ],
                            mode=SelectSelectorMode.DROPDOWN,
                        )
                    )
                }
            ),
            errors={"base": error} if error else {},
        )

    async def async_step_reconfigure_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show which radiators keep their history before changing the account."""
        if user_input is not None:
            return self._async_change_account()

        return self.async_show_form(
            step_id="reconfigure_confirm",
            description_placeholders={
                "kept": ", ".join(self._changes.kept) or "-",
                "added": ", ".join(self._changes.added) or "-",
                "missing": ", ".join(self._changes.missing) or "-",
                "unread": str(self._changes.unread),
            },
        )

    def _async_change_account(self) -> ConfigFlowResult:
        """Change the account of the entry.

        Radiators are identified by serial number, so their entities and history
        stay if the new account reports the same ones.
        """
        return self.async_update_reload_and_abort(
            self._get_reconfigure_entry(),
            unique_id=self._data[CONF_INSTALLATION],
            data=self._data,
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
