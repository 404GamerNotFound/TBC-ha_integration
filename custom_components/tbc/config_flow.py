"""Config flow for the TBC Camera Manager integration."""
from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_HOST
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import TbcApiClient, TbcApiError, TbcAuthError, TbcConnectionError
from .const import (
    CONF_API_TOKEN,
    CONF_VERIFY_SSL,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_VERIFY_SSL,
    DOMAIN,
    MIN_SCAN_INTERVAL,
    OPTION_SCAN_INTERVAL,
)

LOGGER = logging.getLogger(__name__)


def _normalize_host(raw_host: str) -> str:
    """Add a scheme (default http://) if the user left it out, and strip trailing slashes.

    Deliberately checks for "://" rather than relying on urlparse().scheme: a
    bare "host:port" input such as "tbc.local:8732" gets misparsed by
    urlparse as scheme="tbc.local", path="8732" (schemes aren't required to
    contain "//"), which would skip normalization for exactly the most
    common input shape here.
    """
    value = raw_host.strip().rstrip("/")
    if "://" not in value:
        value = f"http://{value}"
    return value


def _base_schema(defaults: dict[str, Any] | None = None) -> vol.Schema:
    defaults = defaults or {}
    return vol.Schema(
        {
            vol.Required(CONF_HOST, default=defaults.get(CONF_HOST, "")): TextSelector(
                TextSelectorConfig(type=TextSelectorType.URL)
            ),
            vol.Required(CONF_API_TOKEN, default=defaults.get(CONF_API_TOKEN, "")): TextSelector(
                TextSelectorConfig(type=TextSelectorType.PASSWORD)
            ),
            vol.Required(
                CONF_VERIFY_SSL, default=defaults.get(CONF_VERIFY_SSL, DEFAULT_VERIFY_SSL)
            ): BooleanSelector(),
        }
    )


class TbcConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for TBC Camera Manager."""

    VERSION = 1

    def __init__(self) -> None:
        self._reauth_entry: ConfigEntry | None = None

    async def _validate(self, host: str, token: str, verify_ssl: bool) -> tuple[dict[str, str], dict[str, Any] | None]:
        """Try GET /api/v1/status with the given credentials.

        Returns (errors, status) - status is None if validation failed.
        """
        session = async_get_clientsession(self.hass, verify_ssl=verify_ssl)
        client = TbcApiClient(session, host, token, verify_ssl=verify_ssl)
        try:
            status = await client.get_status()
        except TbcAuthError:
            return {"base": "invalid_auth"}, None
        except TbcConnectionError:
            return {"base": "cannot_connect"}, None
        except TbcApiError:
            LOGGER.exception("Unexpected error validating TBC connection")
            return {"base": "unknown"}, None
        return {}, status

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            host = _normalize_host(user_input[CONF_HOST])
            token = user_input[CONF_API_TOKEN].strip()
            verify_ssl = user_input[CONF_VERIFY_SSL]

            errors, status = await self._validate(host, token, verify_ssl)
            if not errors and status is not None:
                await self.async_set_unique_id(host)
                self._abort_if_unique_id_configured()
                title = status.get("app_name") or "TBC Camera Manager"
                return self.async_create_entry(
                    title=title,
                    data={CONF_HOST: host, CONF_API_TOKEN: token, CONF_VERIFY_SSL: verify_ssl},
                )

        return self.async_show_form(
            step_id="user",
            data_schema=_base_schema(user_input),
            errors=errors,
            description_placeholders={"example_url": "http://tbc.local:8732"},
        )

    async def async_step_reauth(self, entry_data: dict[str, Any]) -> ConfigFlowResult:
        self._reauth_entry = self.hass.config_entries.async_get_entry(self.context["entry_id"])
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        assert self._reauth_entry is not None
        if user_input is not None:
            token = user_input[CONF_API_TOKEN].strip()
            host = self._reauth_entry.data[CONF_HOST]
            verify_ssl = self._reauth_entry.data.get(CONF_VERIFY_SSL, DEFAULT_VERIFY_SSL)

            errors, status = await self._validate(host, token, verify_ssl)
            if not errors and status is not None:
                self.hass.config_entries.async_update_entry(
                    self._reauth_entry,
                    data={**self._reauth_entry.data, CONF_API_TOKEN: token},
                )
                await self.hass.config_entries.async_reload(self._reauth_entry.entry_id)
                return self.async_abort(reason="reauth_successful")

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_API_TOKEN): TextSelector(
                        TextSelectorConfig(type=TextSelectorType.PASSWORD)
                    ),
                }
            ),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> TbcOptionsFlow:
        return TbcOptionsFlow(config_entry)


class TbcOptionsFlow(OptionsFlow):
    """Lets the user adjust the polling interval after setup."""

    def __init__(self, config_entry: ConfigEntry) -> None:
        self._config_entry = config_entry

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)

        current = self._config_entry.options.get(OPTION_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        schema = vol.Schema(
            {
                vol.Required(OPTION_SCAN_INTERVAL, default=current): NumberSelector(
                    NumberSelectorConfig(
                        min=MIN_SCAN_INTERVAL, max=600, step=5, mode=NumberSelectorMode.BOX, unit_of_measurement="s"
                    )
                ),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
