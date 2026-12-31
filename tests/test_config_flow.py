"""Tests for the Rointe Heaters config flow."""

from unittest.mock import ANY, AsyncMock, MagicMock

import pytest
from pytest_homeassistant.common import MockConfigEntry
from rointesdk import (
    RointeAccountNotFoundError,
    RointeAccountNotMigratedError,
    RointeAuthError,
    RointeConnectionError,
    RointeLoginError,
    RointeResponseError,
)

from custom_components.rointe.const import (
    CONF_INSTALLATION,
    CONF_PASSWORD,
    CONF_PLATFORM,
    CONF_USERNAME,
    DOMAIN,
)
from homeassistant.components.climate import HVACMode
from homeassistant.config_entries import SOURCE_USER, ConfigFlowResult
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr, entity_registry as er

from . import setup_integration
from .conftest import (
    INSTALLATION_ID,
    INSTALLATION_NAME,
    PASSWORD,
    USERNAME,
    nexa_payload,
    use_nexa,
)

USER_INPUT = {
    CONF_PLATFORM: "connect",
    CONF_USERNAME: USERNAME,
    CONF_PASSWORD: PASSWORD,
}
NEXA_INPUT = {
    CONF_PLATFORM: "nexa",
    CONF_USERNAME: "nexa@example.com",
    CONF_PASSWORD: "nexa-password",
}
NEXA_INSTALLATION_ID = "nexa-home"
BEDROOM_SERIAL = "00000000000121"
OFFICE_SERIAL = "00000000000122"


@pytest.mark.parametrize("account", [USER_INPUT, NEXA_INPUT], ids=["connect", "nexa"])
async def test_full_flow(
    hass: HomeAssistant,
    mock_setup_entry: AsyncMock,
    mock_rointe_api: MagicMock,
    account: dict[str, str],
) -> None:
    """Test the full user flow creates an entry."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert not result["errors"]

    result = await hass.config_entries.flow.async_configure(result["flow_id"], account)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "installation"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_INSTALLATION: INSTALLATION_ID}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == INSTALLATION_NAME
    assert result["data"] == {**account, CONF_INSTALLATION: INSTALLATION_ID}
    mock_rointe_api.create.assert_called_once_with(
        account[CONF_PLATFORM], ANY, account[CONF_USERNAME], account[CONF_PASSWORD]
    )
    assert result["result"].unique_id == INSTALLATION_ID
    assert len(mock_setup_entry.mock_calls) == 1


@pytest.mark.parametrize(
    ("method", "exception", "error"),
    [
        ("login", RointeAuthError("rejected"), "invalid_auth"),
        ("login", RointeAccountNotFoundError("no account"), "account_not_found"),
        ("login", RointeConnectionError("offline"), "cannot_connect"),
        ("login", RointeResponseError("returned 418", 418), "cannot_connect"),
        ("login", RointeLoginError("returned 411", 411), "login_refused"),
        (
            "login",
            RointeAccountNotMigratedError("returned 410", 410),
            "account_not_migrated",
        ),
        (
            "get_installations",
            RointeResponseError("server error"),
            "unable_get_installations",
        ),
        ("login", RuntimeError("bug"), "unknown"),
        ("get_installations", RuntimeError("bug"), "unknown"),
    ],
)
async def test_user_step_errors(
    hass: HomeAssistant,
    mock_setup_entry: AsyncMock,
    mock_rointe_api: MagicMock,
    method: str,
    exception: Exception,
    error: str,
) -> None:
    """Test errors in the user step and recovery from them."""
    getattr(mock_rointe_api, method).side_effect = exception

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert result["errors"] == {"base": error}

    getattr(mock_rointe_api, method).side_effect = None

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "installation"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_INSTALLATION: INSTALLATION_ID}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == INSTALLATION_NAME
    assert result["result"].unique_id == INSTALLATION_ID
    assert len(mock_setup_entry.mock_calls) == 1


async def test_no_installations(
    hass: HomeAssistant, mock_rointe_api: MagicMock
) -> None:
    """Test the flow aborts when the account has no installations."""
    mock_rointe_api.get_installations.return_value = {}

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "no_installations"


@pytest.mark.usefixtures("mock_rointe_api")
async def test_already_configured(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test the flow aborts when the installation is already configured."""
    mock_config_entry.add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "installation"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_INSTALLATION: INSTALLATION_ID}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def _reconfigure(
    hass: HomeAssistant, entry: MockConfigEntry, account: dict[str, str]
) -> ConfigFlowResult:
    """Choose an account in the reconfigure flow."""
    result = await entry.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure"

    return await hass.config_entries.flow.async_configure(result["flow_id"], account)


async def _choose_nexa_installation(
    hass: HomeAssistant, entry: MockConfigEntry
) -> ConfigFlowResult:
    """Reconfigure an entry with the Nexa account, up to its installation."""
    result = await _reconfigure(hass, entry, NEXA_INPUT)
    assert result["step_id"] == "installation"
    return await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_INSTALLATION: NEXA_INSTALLATION_ID}
    )


async def test_move_account_to_nexa(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_rointe_api: MagicMock,
    entity_registry: er.EntityRegistry,
) -> None:
    """Moving to Nexa keeps the entities of radiators with the same serial number."""
    await setup_integration(hass, mock_config_entry)
    old_entity = entity_registry.async_get("climate.bedroom")
    old_data = dict(mock_config_entry.data)

    use_nexa(
        mock_rointe_api,
        NEXA_INSTALLATION_ID,
        {
            BEDROOM_SERIAL: nexa_payload("Bedroom"),
            "new-serial": nexa_payload("Office"),
            "broken": RointeResponseError("denied"),
            "heater": nexa_payload("Storage", product_type=5),
        },
    )
    result = await _choose_nexa_installation(hass, mock_config_entry)

    # Nothing changes until the user sees what happens to each radiator.
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure_confirm"
    assert result["description_placeholders"] == {
        "kept": "bedroom",
        "added": "Office",
        "missing": "office",
        "unread": "1",
    }
    assert mock_config_entry.data == old_data

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert mock_config_entry.unique_id == NEXA_INSTALLATION_ID
    assert mock_config_entry.data == {
        **NEXA_INPUT,
        CONF_INSTALLATION: NEXA_INSTALLATION_ID,
    }
    entity = entity_registry.async_get("climate.bedroom")
    assert entity.id == old_entity.id
    assert entity.device_id == old_entity.device_id
    assert hass.states.get("climate.bedroom").state == HVACMode.HEAT
    assert hass.states.get("climate.bedroom").attributes["temperature"] == 20.5
    assert hass.states.get("sensor.bedroom_heating_element").state == "full_power"
    # Only what Nexa supports is provided.
    assert (
        hass.states.get("switch.bedroom_open_window_detection").state
        != STATE_UNAVAILABLE
    )
    for entity_id in (
        "switch.bedroom_panel_lock",
        "switch.bedroom_remote_panel_lock",
        "switch.bedroom_anti_frost",
        "switch.bedroom_user_mode",
        "number.bedroom_display_brightness",
        "select.bedroom_display_color",
        "sensor.bedroom_energy_consumption",
    ):
        assert entity_registry.async_get(entity_id) is not None, entity_id
        assert hass.states.get(entity_id).state == STATE_UNAVAILABLE, entity_id


async def test_move_without_supported_radiators(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_rointe_api: MagicMock,
) -> None:
    """An account without supported radiators is refused."""
    await setup_integration(hass, mock_config_entry)
    old_data = dict(mock_config_entry.data)
    use_nexa(
        mock_rointe_api,
        NEXA_INSTALLATION_ID,
        {"heater": nexa_payload("Storage", product_type=5)},
    )

    result = await _choose_nexa_installation(hass, mock_config_entry)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "no_supported_devices"
    assert mock_config_entry.data == old_data


@pytest.mark.parametrize("method", ["get_device", "get_installation_devices"])
async def test_move_during_outage(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_rointe_api: MagicMock,
    method: str,
) -> None:
    """If the radiators can't be read, the user can try again."""
    await setup_integration(hass, mock_config_entry)
    old_data = dict(mock_config_entry.data)
    use_nexa(
        mock_rointe_api, NEXA_INSTALLATION_ID, {BEDROOM_SERIAL: nexa_payload("Bedroom")}
    )
    working = getattr(mock_rointe_api, method).side_effect
    getattr(mock_rointe_api, method).side_effect = RointeConnectionError("offline")

    result = await _choose_nexa_installation(hass, mock_config_entry)
    assert result["step_id"] == "installation"
    assert result["errors"] == {"base": "cannot_connect"}
    assert mock_config_entry.data == old_data

    getattr(mock_rointe_api, method).side_effect = working
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_INSTALLATION: NEXA_INSTALLATION_ID}
    )
    assert result["step_id"] == "reconfigure_confirm"


@pytest.mark.usefixtures("mock_setup_entry")
async def test_reconfigure_same_installation(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_rointe_api: MagicMock,
) -> None:
    """The entry's own installation needs no confirmation, also after an error."""
    mock_config_entry.add_to_hass(hass)
    device_registry = dr.async_get(hass)
    for serial in (BEDROOM_SERIAL, OFFICE_SERIAL):
        device_registry.async_get_or_create(
            config_entry_id=mock_config_entry.entry_id, identifiers={(DOMAIN, serial)}
        )
    mock_rointe_api.login.side_effect = RointeAuthError("rejected")

    result = await _reconfigure(hass, mock_config_entry, USER_INPUT)
    assert result["step_id"] == "reconfigure"
    assert result["errors"] == {"base": "invalid_auth"}

    mock_rointe_api.login.side_effect = None
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_INSTALLATION: INSTALLATION_ID}
    )
    assert result["reason"] == "reconfigure_successful"


async def test_reconfigure_other_entry(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_rointe_api: MagicMock,
) -> None:
    """An installation of another entry is refused."""
    mock_config_entry.add_to_hass(hass)
    MockConfigEntry(domain=DOMAIN, unique_id=NEXA_INSTALLATION_ID).add_to_hass(hass)
    mock_rointe_api.get_installations.return_value = {NEXA_INSTALLATION_ID: "Home"}

    result = await _reconfigure(hass, mock_config_entry, NEXA_INPUT)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_INSTALLATION: NEXA_INSTALLATION_ID}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert mock_config_entry.unique_id == INSTALLATION_ID


@pytest.mark.usefixtures("mock_setup_entry")
async def test_reauth(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_rointe_api: MagicMock,
) -> None:
    """Reauthentication only changes the password, and recovers from errors."""
    mock_config_entry.add_to_hass(hass)
    old_data = dict(mock_config_entry.data)
    result = await mock_config_entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"

    mock_rointe_api.login.side_effect = RointeAuthError("rejected")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_PASSWORD: "wrong"}
    )
    assert result["errors"] == {"base": "invalid_auth"}

    mock_rointe_api.login.side_effect = None
    mock_rointe_api.get_installations.return_value = {"other": "Other"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_PASSWORD: "new"}
    )
    assert result["errors"] == {"base": "installation_not_found"}

    mock_rointe_api.get_installations.return_value = {INSTALLATION_ID: "Home"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_PASSWORD: "new"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert mock_config_entry.data == {**old_data, CONF_PASSWORD: "new"}
