"""Config flow for Roost."""
from __future__ import annotations

import logging
from typing import Any
from urllib.parse import urlparse

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, OptionsFlow

try:
    from homeassistant.config_entries import ConfigFlowResult
except ImportError:  # Home Assistant < 2024.4
    from homeassistant.data_entry_flow import FlowResult as ConfigFlowResult
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import (
    CONF_SCAN_INTERVAL,
    CONF_TOKEN,
    CONF_URL,
    CONF_VERIFY_SSL,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_URL,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
)
from .coordinator import RoostApiClient, RoostAuthError, RoostConnectionError

_LOGGER = logging.getLogger(__name__)


def _normalize_url(url: str) -> str:
    url = (url or "").strip().rstrip("/")
    if url and "://" not in url:
        url = "http://" + url
    return url


def _valid_url(url: str) -> bool:
    parsed = urlparse(url)
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


async def _validate(hass, url: str, token: str | None, verify_ssl: bool) -> dict[str, Any]:
    client = RoostApiClient(async_get_clientsession(hass), url, token, verify_ssl)
    return await client.async_get_state()


class RoostConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Roost."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            url = _normalize_url(user_input.get(CONF_URL, ""))
            token = (user_input.get(CONF_TOKEN) or "").strip()
            verify_ssl = bool(user_input.get(CONF_VERIFY_SSL, True))
            if not _valid_url(url):
                errors[CONF_URL] = "invalid_url"
            else:
                try:
                    state = await _validate(self.hass, url, token, verify_ssl)
                except RoostAuthError:
                    errors["base"] = "invalid_auth"
                except RoostConnectionError:
                    errors["base"] = "cannot_connect"
                except Exception:  # noqa: BLE001
                    _LOGGER.exception("Unexpected error validating Roost")
                    errors["base"] = "unknown"
                else:
                    camera_name = str((state.get("camera") or {}).get("name") or "birdfeeder")
                    await self.async_set_unique_id(f"roost_{url.lower()}")
                    self._abort_if_unique_id_configured()
                    return self.async_create_entry(
                        title=f"Roost ({camera_name})",
                        data={
                            CONF_URL: url,
                            CONF_TOKEN: token,
                            CONF_VERIFY_SSL: verify_ssl,
                            CONF_SCAN_INTERVAL: int(user_input.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)),
                        },
                    )

        schema = vol.Schema(
            {
                vol.Required(CONF_URL, default=(user_input or {}).get(CONF_URL, DEFAULT_URL)): str,
                vol.Optional(CONF_TOKEN, default=(user_input or {}).get(CONF_TOKEN, "")): str,
                vol.Optional(
                    CONF_SCAN_INTERVAL,
                    default=(user_input or {}).get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
                ): vol.All(vol.Coerce(int), vol.Range(min=MIN_SCAN_INTERVAL, max=MAX_SCAN_INTERVAL)),
                vol.Optional(CONF_VERIFY_SSL, default=True): bool,
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_reauth(self, entry_data: dict[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        entry = self._get_reauth_entry()
        if user_input is not None:
            token = (user_input.get(CONF_TOKEN) or "").strip()
            try:
                await _validate(self.hass, entry.data[CONF_URL], token, bool(entry.data.get(CONF_VERIFY_SSL, True)))
            except RoostAuthError:
                errors["base"] = "invalid_auth"
            except RoostConnectionError:
                errors["base"] = "cannot_connect"
            else:
                return self.async_update_reload_and_abort(entry, data_updates={CONF_TOKEN: token})
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Optional(CONF_TOKEN, default=""): str}),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry) -> OptionsFlow:
        return RoostOptionsFlow(config_entry)


class RoostOptionsFlow(OptionsFlow):
    """Options: poll interval."""

    def __init__(self, config_entry=None) -> None:
        # Newer Home Assistant injects config_entry; older versions need it passed in.
        self._entry = config_entry

    @property
    def _roost_entry(self):
        if self._entry is not None:
            return self._entry
        return self.config_entry

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)
        entry = self._roost_entry
        current_interval = entry.options.get(
            CONF_SCAN_INTERVAL, entry.data.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        )
        schema = vol.Schema(
            {
                vol.Optional(CONF_SCAN_INTERVAL, default=int(current_interval)): vol.All(
                    vol.Coerce(int), vol.Range(min=MIN_SCAN_INTERVAL, max=MAX_SCAN_INTERVAL)
                ),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
