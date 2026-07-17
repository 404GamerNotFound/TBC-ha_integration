"""Tests for the TBC config flow."""
from unittest.mock import patch

from homeassistant import config_entries
from homeassistant.const import CONF_HOST
from homeassistant.data_entry_flow import FlowResultType

from custom_components.tbc.api import TbcAuthError, TbcConnectionError
from custom_components.tbc.const import CONF_API_TOKEN, CONF_VERIFY_SSL, DOMAIN

VALID_STATUS = {
    "app_name": "TBC",
    "app_version": "0.5.0",
    "update_available": False,
    "latest_version": None,
    "camera_count": 2,
    "api_can_control": True,
}

USER_INPUT = {
    CONF_HOST: "tbc.local:8732",
    CONF_API_TOKEN: "tbc_faketoken1234567890",
    CONF_VERIFY_SSL: True,
}


async def test_user_flow_success(hass):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "user"

    # Creating the entry also triggers a real async_setup_entry (and thus a
    # coordinator refresh) via the flow manager - stub that out here since
    # this test only cares about the flow's own result, not full entry setup
    # (covered separately by the coordinator tests).
    with (
        patch(
            "custom_components.tbc.config_flow.TbcApiClient.get_status",
            return_value=VALID_STATUS,
        ),
        patch("custom_components.tbc.async_setup_entry", return_value=True),
    ):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)

    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["title"] == "TBC"
    assert result["data"][CONF_HOST] == "http://tbc.local:8732"
    assert result["data"][CONF_API_TOKEN] == USER_INPUT[CONF_API_TOKEN]


async def test_user_flow_invalid_auth(hass):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})

    with patch(
        "custom_components.tbc.config_flow.TbcApiClient.get_status",
        side_effect=TbcAuthError("nope"),
    ):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)

    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}


async def test_user_flow_cannot_connect(hass):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})

    with patch(
        "custom_components.tbc.config_flow.TbcApiClient.get_status",
        side_effect=TbcConnectionError("down"),
    ):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)

    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}


async def test_host_without_scheme_defaults_to_http(hass):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    with (
        patch(
            "custom_components.tbc.config_flow.TbcApiClient.get_status",
            return_value=VALID_STATUS,
        ),
        patch("custom_components.tbc.async_setup_entry", return_value=True),
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {**USER_INPUT, CONF_HOST: "192.168.1.50:8732"}
        )
    assert result["data"][CONF_HOST] == "http://192.168.1.50:8732"


async def test_host_with_https_scheme_is_kept(hass):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    with (
        patch(
            "custom_components.tbc.config_flow.TbcApiClient.get_status",
            return_value=VALID_STATUS,
        ),
        patch("custom_components.tbc.async_setup_entry", return_value=True),
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {**USER_INPUT, CONF_HOST: "https://tbc.example.com/"}
        )
    assert result["data"][CONF_HOST] == "https://tbc.example.com"


async def test_duplicate_host_aborts(hass):
    with (
        patch(
            "custom_components.tbc.config_flow.TbcApiClient.get_status",
            return_value=VALID_STATUS,
        ),
        patch("custom_components.tbc.async_setup_entry", return_value=True),
    ):
        first = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
        await hass.config_entries.flow.async_configure(first["flow_id"], USER_INPUT)

        second = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
        result = await hass.config_entries.flow.async_configure(second["flow_id"], USER_INPUT)

    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "already_configured"
