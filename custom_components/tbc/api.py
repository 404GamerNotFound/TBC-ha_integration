"""Thin async client for the TBC Camera Manager REST API (/api/v1/...).

See https://github.com/404GamerNotFound/TBC-camera-manager/blob/main/docs/api.md
for the full endpoint reference this client wraps.
"""
from __future__ import annotations

import logging
from typing import Any

import aiohttp

LOGGER = logging.getLogger(__name__)

_TIMEOUT = aiohttp.ClientTimeout(total=15)
# TBC itself waits up to 20 seconds for a camera to answer.
_CAMERA_TIMEOUT = aiohttp.ClientTimeout(total=30)


class TbcApiError(Exception):
    """Base error for any problem talking to TBC."""


class TbcAuthError(TbcApiError):
    """The API token was rejected (401) or lacks control access (403)."""


class TbcNotFoundError(TbcApiError):
    """The endpoint or object does not exist (404), e.g. on an older TBC version."""


class TbcConnectionError(TbcApiError):
    """TBC could not be reached at all."""


async def _error_message(response: aiohttp.ClientResponse) -> str:
    """TBC explains rejected commands in an "error" field; fall back to the HTTP status."""
    try:
        message = (await response.json()).get("error")
    except (aiohttp.ClientError, ValueError, AttributeError):
        message = None
    return str(message or f"TBC answered with HTTP {response.status}")


class TbcApiClient:
    """Wraps TBC's /api/v1/... REST API with an aiohttp session owned by HA."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        host: str,
        token: str,
        *,
        verify_ssl: bool = True,
    ) -> None:
        self._session = session
        self._base = host.rstrip("/")
        self._token = token
        self._verify_ssl = verify_ssl

    @property
    def base_url(self) -> str:
        return self._base

    def _url(self, path: str) -> str:
        return f"{self._base}{path}"

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._token}"}

    async def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        url = self._url(path)
        kwargs.setdefault("timeout", _TIMEOUT)
        try:
            async with self._session.request(
                method,
                url,
                headers=self._headers(),
                ssl=None if self._verify_ssl else False,
                **kwargs,
            ) as response:
                if response.status == 401:
                    raise TbcAuthError("TBC rejected the API token")
                if response.status == 403:
                    raise TbcAuthError("This API token does not have control (write) access")
                if response.status == 404:
                    raise TbcNotFoundError(f"{method} {path} was not found (404)")
                if response.status >= 400:
                    raise TbcApiError(await _error_message(response))
                content_type = response.headers.get("Content-Type", "")
                if "application/json" in content_type:
                    return await response.json()
                return await response.read()
        except TbcApiError:
            raise
        except TimeoutError as exc:
            raise TbcConnectionError(f"Timed out talking to TBC at {self._base}") from exc
        except aiohttp.ClientError as exc:
            raise TbcConnectionError(f"Could not connect to TBC at {self._base}") from exc

    # --- Read endpoints -------------------------------------------------

    async def get_status(self) -> dict[str, Any]:
        return await self._request("GET", "/api/v1/status")

    async def get_cameras(self) -> list[dict[str, Any]]:
        data = await self._request("GET", "/api/v1/cameras")
        return data.get("cameras", [])

    async def get_camera(self, camera_id: int) -> dict[str, Any]:
        return await self._request("GET", f"/api/v1/cameras/{camera_id}")

    async def get_camera_snapshot(self, camera_id: int) -> bytes:
        return await self._request("GET", f"/api/v1/cameras/{camera_id}/snapshot")

    async def get_camera_detection_settings(self, camera_id: int) -> dict[str, Any]:
        return await self._request("GET", f"/api/v1/cameras/{camera_id}/detection-settings")

    async def get_camera_detections(self, camera_id: int) -> list[dict[str, Any]]:
        data = await self._request("GET", f"/api/v1/cameras/{camera_id}/detections")
        return data.get("detections", [])

    async def get_overview(self) -> dict[str, Any]:
        """Everything about all cameras in one call. Needs TBC 0.14."""
        return await self._request("GET", "/api/v1/overview")

    async def get_events(self, cursor: str, *, wait: int) -> dict[str, Any]:
        """Changes since `cursor`; TBC holds the request for up to `wait` seconds."""
        return await self._request("GET", "/api/v1/events", params={"cursor": cursor, "wait": wait})

    async def get_image(self, path: str) -> bytes:
        return await self._request("GET", path)

    async def get_recording(self, recording_id: int) -> dict[str, Any]:
        return await self._request("GET", f"/api/v1/recordings/{recording_id}")

    async def get_recordings(self, *, limit: int = 100, **filters: Any) -> list[dict[str, Any]]:
        params = {"limit": limit, **{key: value for key, value in filters.items() if value is not None}}
        data = await self._request("GET", "/api/v1/recordings", params=params)
        return data.get("recordings", [])

    async def get_storage(self) -> list[dict[str, Any]]:
        data = await self._request("GET", "/api/v1/storage")
        return data.get("storage_targets", [])

    async def get_health(self) -> dict[str, Any]:
        return await self._request("GET", "/api/v1/health")

    # --- Write endpoints (require a control-scoped token) ---------------

    async def set_camera_recording(self, camera_id: int, **fields: Any) -> dict[str, Any]:
        return await self._request("POST", f"/api/v1/cameras/{camera_id}/recording", json=fields)

    async def set_camera_continuous_recording(self, camera_id: int, **fields: Any) -> dict[str, Any]:
        return await self._request(
            "POST", f"/api/v1/cameras/{camera_id}/continuous-recording", json=fields
        )

    async def set_camera_detection(self, camera_id: int, **fields: Any) -> dict[str, Any]:
        return await self._request("POST", f"/api/v1/cameras/{camera_id}/detection", json=fields)

    async def set_camera_audio_detection(self, camera_id: int, **fields: Any) -> None:
        await self._request("POST", f"/api/v1/cameras/{camera_id}/audio-detection", json=fields)

    async def send_control(self, camera_id: int, key: str, value: Any = None) -> None:
        await self._request(
            "POST", f"/api/v1/cameras/{camera_id}/controls/{key}", json={"value": value}, timeout=_CAMERA_TIMEOUT
        )

    async def ptz(self, camera_id: int, command: str, *, speed: int | None, channel: int) -> None:
        body = {"command": command, "speed": speed, "channel": channel}
        await self._request("POST", f"/api/v1/cameras/{camera_id}/ptz", json=body, timeout=_CAMERA_TIMEOUT)

    async def start_recording(self, camera_id: int, duration: int) -> int:
        body = {"duration_seconds": duration}
        return (await self._request("POST", f"/api/v1/cameras/{camera_id}/record", json=body))["recording_id"]

    async def refresh_camera(self, camera_id: int) -> None:
        await self._request("POST", f"/api/v1/cameras/{camera_id}/refresh", timeout=_CAMERA_TIMEOUT)

    async def reset_zone_counts(self, camera_id: int, zone_id: int) -> None:
        await self._request("POST", f"/api/v1/cameras/{camera_id}/zones/{zone_id}/reset")

    async def set_recording_lock(self, recording_id: int, locked: bool) -> None:
        await self._request("POST", f"/api/v1/recordings/{recording_id}/lock", json={"locked": locked})

    async def set_automation_enabled(self, rule_id: int, enabled: bool) -> None:
        await self._request("POST", f"/api/v1/automations/{rule_id}", json={"enabled": enabled})

    # --- Media --------------------------------------------------------------

    def open_media(self, path: str, headers: dict[str, str]) -> Any:
        """Unbuffered response for proxying a clip; use as an async context manager."""
        return self._session.get(
            self._url(path),
            headers={**headers, **self._headers()},
            timeout=aiohttp.ClientTimeout(total=None, connect=15, sock_read=60),
            ssl=None if self._verify_ssl else False,
        )

    # --- Live stream ------------------------------------------------------

    def stream_url(self, camera_id: int) -> str:
        """HLS playlist URL, self-authenticating via ?api_key= for the video pipeline.

        Home Assistant's stream integration fetches this (and the segment
        URLs referenced inside it) directly with ffmpeg/PyAV, which cannot
        attach a custom Authorization header per request.
        """
        return self._stream_url(f"cameras/{camera_id}")

    def channel_stream_url(self, channel_id: int) -> str:
        return self._stream_url(f"channels/{channel_id}")

    def birdseye_stream_url(self) -> str:
        return self._stream_url("birdseye")

    def _stream_url(self, source: str) -> str:
        return self._url(f"/api/v1/{source}/stream/index.m3u8?api_key={self._token}")

    async def stop_camera_stream(self, camera_id: int) -> None:
        await self._request("POST", f"/api/v1/cameras/{camera_id}/stream/stop")
