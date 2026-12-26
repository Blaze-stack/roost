"""Data update coordinator for Roost."""
from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from typing import Any

import aiohttp
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    API_COMMAND,
    API_STATE,
    CONF_SCAN_INTERVAL,
    CONF_TOKEN,
    CONF_URL,
    CONF_VERIFY_SSL,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    REQUEST_TIMEOUT,
    SNAPSHOT_PATHS,
)

_LOGGER = logging.getLogger(__name__)


class RoostAuthError(Exception):
    """Raised when Roost rejects the bearer token."""


class RoostConnectionError(Exception):
    """Raised when Roost cannot be reached or returns an error."""


class RoostApiClient:
    """Small aiohttp client for the Roost Home Assistant API."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        url: str,
        token: str | None = None,
        verify_ssl: bool = True,
    ) -> None:
        self._session = session
        self.base_url = url.rstrip("/")
        self._token = (token or "").strip()
        self._verify_ssl = verify_ssl

    @property
    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        return headers

    def url(self, path: str) -> str:
        if path.startswith("http://") or path.startswith("https://"):
            return path
        return f"{self.base_url}/{path.lstrip('/')}"

    async def _request(self, method: str, path: str, json_body: dict | None = None) -> aiohttp.ClientResponse:
        try:
            resp = await self._session.request(
                method,
                self.url(path),
                json=json_body,
                headers=self._headers,
                ssl=None if self._verify_ssl else False,
                timeout=aiohttp.ClientTimeout(total=REQUEST_TIMEOUT),
            )
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            raise RoostConnectionError(str(err)) from err
        if resp.status in (401, 403):
            resp.release()
            raise RoostAuthError("authentication failed")
        return resp

    async def async_get_state(self) -> dict[str, Any]:
        resp = await self._request("GET", API_STATE)
        async with resp:
            if resp.status != 200:
                raise RoostConnectionError(f"unexpected status {resp.status}")
            try:
                data = await resp.json(content_type=None)
            except ValueError as err:
                raise RoostConnectionError("invalid JSON from Roost") from err
        if not isinstance(data, dict) or "camera" not in data:
            raise RoostConnectionError("unexpected response from Roost")
        return data

    async def async_command(self, command: str, value: Any = None) -> dict[str, Any]:
        body: dict[str, Any] = {"command": command}
        if value is not None:
            body["value"] = value
        resp = await self._request("POST", API_COMMAND, body)
        async with resp:
            try:
                data = await resp.json(content_type=None)
            except ValueError:
                data = {}
            if resp.status != 200 or not (isinstance(data, dict) and data.get("ok")):
                message = data.get("error") if isinstance(data, dict) else None
                raise RoostConnectionError(message or f"command failed ({resp.status})")
            return data

    async def async_get_snapshot(self, preferred: str | None = None) -> bytes | None:
        paths = [preferred] if preferred else []
        paths += [p for p in SNAPSHOT_PATHS if p != preferred]
        for path in paths:
            if not path:
                continue
            try:
                resp = await self._request("GET", path)
            except RoostConnectionError:
                return None
            async with resp:
                if resp.status == 200:
                    return await resp.read()
        return None


class RoostCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Polls GET /api/ha/state."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: RoostApiClient) -> None:
        seconds = int(
            entry.options.get(CONF_SCAN_INTERVAL, entry.data.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL))
        )
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(seconds=seconds),
            config_entry=entry,
        )
        self.client = client
        self.entry = entry

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            return await self.client.async_get_state()
        except RoostAuthError as err:
            from homeassistant.exceptions import ConfigEntryAuthFailed

            raise ConfigEntryAuthFailed(str(err)) from err
        except RoostConnectionError as err:
            raise UpdateFailed(f"Error communicating with Roost: {err}") from err

    async def async_command(self, command: str, value: Any = None) -> None:
        """Send a command, then refresh state."""
        from homeassistant.exceptions import HomeAssistantError

        try:
            result = await self.client.async_command(command, value)
        except (RoostAuthError, RoostConnectionError) as err:
            raise HomeAssistantError(f"Roost command {command} failed: {err}") from err
        state = result.get("state")
        if isinstance(state, dict) and "camera" in state:
            self.async_set_updated_data(state)
        else:
            await self.async_request_refresh()


def client_from_entry(hass: HomeAssistant, entry: ConfigEntry) -> RoostApiClient:
    return RoostApiClient(
        async_get_clientsession(hass),
        entry.data[CONF_URL],
        entry.data.get(CONF_TOKEN) or entry.options.get(CONF_TOKEN),
        bool(entry.data.get(CONF_VERIFY_SSL, True)),
    )
