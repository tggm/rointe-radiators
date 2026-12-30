"""Tests for the Rointe Heaters config flow."""

from unittest.mock import ANY, AsyncMock, MagicMock

import pytest
from pytest_homeassistant.common import MockConfigEntry
from rointesdk import (
    RointeAccountNotFoundError,
    RointeAuthError,
    RointeConnectionError,
    RointeResponseError,
)
from rointesdk.nexa import NexaClient

from custom_components.rointe.const import (
    CONF_INSTALLATION,
    CONF_PASSWORD,
    CONF_PLATFORM,
    CONF_USERNAME,
    DOMAIN,
)
from homeassistant.config_entries import SOURCE_USER, ConfigFlowResult
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er

from . import setup_integration
from .conftest import INSTALLATION_ID, INSTALLATION_NAME, PASSWORD, USERNAME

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
        (
            "get_installations",
            RointeResponseError("server error"),
            "unable_get_installations",
        ),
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


async def test_move_account_to_nexa(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_rointe_api: MagicMock,
    device_data: dict[str, dict],
    entity_registry: er.EntityRegistry,
) -> None:
    """Moving to Nexa keeps the entities of radiators with the same serial number."""
    await setup_integration(hass, mock_config_entry)
    old_entity = entity_registry.async_get("climate.bedroom")

    # Nexa identifies installations and radiators by other IDs.
    mock_rointe_api.get_installations.return_value = {NEXA_INSTALLATION_ID: "Home"}
    mock_rointe_api.get_installation_devices.return_value = ["00000000000121"]
    device_data["00000000000121"] = device_data.pop("device-1")
    mock_rointe_api.writable_settings = NexaClient.writable_settings
    mock_rointe_api.supports_energy = NexaClient.supports_energy

    result = await _reconfigure(hass, mock_config_entry, NEXA_INPUT)
    assert result["step_id"] == "installation"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_INSTALLATION: NEXA_INSTALLATION_ID}
    )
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
    assert hass.states.get("climate.bedroom").state != STATE_UNAVAILABLE
    # Only what Nexa supports is provided.
    assert hass.states.get("switch.bedroom_panel_lock").state != STATE_UNAVAILABLE
    for entity_id in (
        "switch.bedroom_remote_panel_lock",
        "switch.bedroom_anti_frost",
        "switch.bedroom_user_mode",
        "number.bedroom_display_brightness",
        "select.bedroom_display_color",
        "sensor.bedroom_energy_consumption",
    ):
        assert entity_registry.async_get(entity_id) is not None, entity_id
        assert hass.states.get(entity_id).state == STATE_UNAVAILABLE, entity_id


@pytest.mark.usefixtures("mock_setup_entry")
async def test_reconfigure_same_installation(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_rointe_api: MagicMock,
) -> None:
    """The entry's own installation can be chosen again, after an error."""
    mock_config_entry.add_to_hass(hass)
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
