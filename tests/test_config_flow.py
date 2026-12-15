"""Tests for the Rointe Heaters config flow."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from pytest_homeassistant.common import MockConfigEntry
from rointesdk.rointe_api import ApiResponse

from custom_components.rointe.const import (
    CONF_INSTALLATION,
    CONF_PASSWORD,
    CONF_USERNAME,
    DOMAIN,
)
from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from .conftest import INSTALLATION_ID, INSTALLATION_NAME, PASSWORD, USERNAME

USER_INPUT = {CONF_USERNAME: USERNAME, CONF_PASSWORD: PASSWORD}


@pytest.mark.usefixtures("mock_rointe_api")
async def test_full_flow(hass: HomeAssistant, mock_setup_entry: AsyncMock) -> None:
    """Test the full user flow creates an entry."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert not result["errors"]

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
    assert result["data"] == {
        CONF_INSTALLATION: INSTALLATION_ID,
        CONF_USERNAME: USERNAME,
        CONF_PASSWORD: PASSWORD,
    }
    assert result["result"].unique_id == INSTALLATION_ID
    assert len(mock_setup_entry.mock_calls) == 1


@pytest.mark.parametrize(
    ("login_response", "logged_in", "installations_response", "error"),
    [
        pytest.param(
            ApiResponse(False, None, "Authentication returned 400 (INVALID_PASSWORD)"),
            True,
            ApiResponse(True, {INSTALLATION_ID: INSTALLATION_NAME}, None),
            "invalid_auth",
            id="login_failed",
        ),
        pytest.param(
            ApiResponse(False, None, None),
            True,
            ApiResponse(True, {INSTALLATION_ID: INSTALLATION_NAME}, None),
            "invalid_auth",
            id="login_failed_no_message",
        ),
        pytest.param(
            ApiResponse(True, None, None),
            False,
            ApiResponse(True, {INSTALLATION_ID: INSTALLATION_NAME}, None),
            "invalid_auth",
            id="not_logged_in",
        ),
        pytest.param(
            ApiResponse(False, None, "Authentication returned 400 (EMAIL_NOT_FOUND)"),
            True,
            ApiResponse(True, {INSTALLATION_ID: INSTALLATION_NAME}, None),
            "account_not_found",
            id="email_not_found",
        ),
        pytest.param(
            ApiResponse(True, None, None),
            True,
            ApiResponse(False, None, "Error retrieving installations"),
            "unable_get_installations",
            id="installations_failed",
        ),
    ],
)
async def test_user_step_errors(
    hass: HomeAssistant,
    mock_setup_entry: AsyncMock,
    mock_rointe_api: MagicMock,
    login_response: ApiResponse,
    logged_in: bool,
    installations_response: ApiResponse,
    error: str,
) -> None:
    """Test errors in the user step and recovery from them."""
    mock_rointe_api.initialize_authentication.return_value = login_response
    mock_rointe_api.is_logged_in.return_value = logged_in
    mock_rointe_api.get_installations.return_value = installations_response

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert result["errors"] == {"base": error}

    mock_rointe_api.initialize_authentication.return_value = ApiResponse(
        True, None, None
    )
    mock_rointe_api.is_logged_in.return_value = True
    mock_rointe_api.get_installations.return_value = ApiResponse(
        True, {INSTALLATION_ID: INSTALLATION_NAME}, None
    )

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
    mock_rointe_api.get_installations.return_value = ApiResponse(True, {}, None)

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
