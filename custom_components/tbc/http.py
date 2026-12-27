"""Passes recordings from TBC through Home Assistant.

Browsers can neither send TBC's API token nor always reach TBC, for example when Home
Assistant is opened from outside the home network.
"""
from __future__ import annotations

import aiohttp
from aiohttp import web
from homeassistant.components.http import HomeAssistantView
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers.http import KEY_HASS

from .const import DOMAIN

FORWARDED_RESPONSE_HEADERS = ("Content-Type", "Content-Length", "Content-Range", "Accept-Ranges")


def recording_path(entry_id: str, recording_id: int, kind: str = "media") -> str:
    return f"/api/{DOMAIN}/{entry_id}/recordings/{recording_id}/{kind}"


class TbcRecordingView(HomeAssistantView):
    """A recording's clip or preview image."""

    url = "/api/" + DOMAIN + "/{entry_id}/recordings/{recording_id:\\d+}/{kind:media|snapshot}"
    name = f"api:{DOMAIN}:recording"

    async def get(self, request: web.Request, entry_id: str, recording_id: str, kind: str) -> web.StreamResponse:
        entry = request.app[KEY_HASS].config_entries.async_get_entry(entry_id)
        if entry is None or entry.domain != DOMAIN or entry.state is not ConfigEntryState.LOADED:
            raise web.HTTPNotFound
        headers = {"Range": request.headers["Range"]} if "Range" in request.headers else {}
        client = entry.runtime_data.client
        try:
            async with client.open_media(f"/api/v1/recordings/{recording_id}/{kind}", headers) as upstream:
                if upstream.status not in (200, 206):
                    raise web.HTTPNotFound if upstream.status == 404 else web.HTTPBadGateway
                response = web.StreamResponse(status=upstream.status)
                for name in FORWARDED_RESPONSE_HEADERS:
                    if name in upstream.headers:
                        response.headers[name] = upstream.headers[name]
                await response.prepare(request)
                async for chunk in upstream.content.iter_chunked(64 * 1024):
                    await response.write(chunk)
                await response.write_eof()
                return response
        except (aiohttp.ClientError, TimeoutError) as exc:
            raise web.HTTPBadGateway from exc
