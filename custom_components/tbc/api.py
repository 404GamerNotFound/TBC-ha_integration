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


class TbcApiError(Exception):
    """Base error for any problem talking to TBC."""


class TbcAuthError(TbcApiError):
    """The API token was rejected (401) or lacks control access (403)."""


class TbcConnectionError(TbcApiError):
    """TBC could not be reached at all."""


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
        try:
            async with self._session.request(
                method,
                url,
                headers=self._headers(),
                timeout=_TIMEOUT,
                ssl=None if self._verify_ssl else False,
                **kwargs,
            ) as response:
                if response.status == 401:
                    raise TbcAuthError("TBC rejected the API token")
                if response.status == 403:
                    raise TbcAuthError("This API token does not have control (write) access")
                if response.status == 404:
                    raise TbcApiError(f"{method} {path} was not found (404)")
                response.raise_for_status()
                content_type = response.headers.get("Content-Type", "")
                if "application/json" in content_type:
                    return await response.json()
                return await response.read()
        except TbcApiError:
            raise
        except aiohttp.ClientConnectionError as exc:
            raise TbcConnectionError(f"Could not connect to TBC at {self._base}") from exc
        except aiohttp.ClientResponseError as exc:
            raise TbcApiError(f"{method} {path} failed: {exc.status} {exc.message}") from exc
        except TimeoutError as exc:
            raise TbcConnectionError(f"Timed out talking to TBC at {self._base}") from exc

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

    async def get_recordings(self, *, limit: int = 100) -> list[dict[str, Any]]:
        data = await self._request("GET", "/api/v1/recordings", params={"limit": limit})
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

    # --- Live stream ------------------------------------------------------

    def stream_url(self, camera_id: int) -> str:
        """HLS playlist URL, self-authenticating via ?api_key= for the video pipeline.

        Home Assistant's stream integration fetches this (and the segment
        URLs referenced inside it) directly with ffmpeg/PyAV, which cannot
        attach a custom Authorization header per request.
        """
        return self._url(f"/api/v1/cameras/{camera_id}/stream/index.m3u8?api_key={self._token}")

    async def stop_camera_stream(self, camera_id: int) -> None:
        await self._request("POST", f"/api/v1/cameras/{camera_id}/stream/stop")
