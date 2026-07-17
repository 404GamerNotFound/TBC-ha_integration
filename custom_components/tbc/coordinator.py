"""Data update coordinator polling the TBC REST API."""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import TbcApiClient, TbcApiError, TbcAuthError, TbcConnectionError
from .const import DOMAIN, RECORDINGS_LOOKBACK_LIMIT

LOGGER = logging.getLogger(__name__)


@dataclass
class TbcData:
    """One poll cycle's worth of TBC state."""

    status: dict[str, Any]
    cameras: dict[int, dict[str, Any]]
    detection_settings: dict[int, dict[str, Any]]
    last_recording_by_camera: dict[int, dict[str, Any]]
    storage: list[dict[str, Any]]
    health: dict[str, Any]

    @property
    def can_control(self) -> bool:
        return bool(self.status.get("api_can_control"))


class TbcDataUpdateCoordinator(DataUpdateCoordinator[TbcData]):
    """Polls TBC once per update_interval and fans the result out to entities."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: TbcApiClient,
        update_interval: timedelta,
    ) -> None:
        super().__init__(hass, LOGGER, name=DOMAIN, update_interval=update_interval)
        self.client = client
        self.entry = entry

    async def _async_update_data(self) -> TbcData:
        try:
            status = await self.client.get_status()
            cameras = await self.client.get_cameras()
            recordings = await self.client.get_recordings(limit=RECORDINGS_LOOKBACK_LIMIT)
            storage = await self.client.get_storage()
            health = await self.client.get_health()
            detection_settings_list = await asyncio.gather(
                *(self.client.get_camera_detection_settings(int(camera["id"])) for camera in cameras),
                return_exceptions=True,
            )
        except TbcAuthError as exc:
            raise ConfigEntryAuthFailed(str(exc)) from exc
        except (TbcConnectionError, TbcApiError) as exc:
            raise UpdateFailed(str(exc)) from exc

        cameras_by_id = {int(camera["id"]): camera for camera in cameras}

        detection_settings: dict[int, dict[str, Any]] = {}
        for camera, result in zip(cameras, detection_settings_list):
            camera_id = int(camera["id"])
            if isinstance(result, BaseException):
                LOGGER.debug("Could not fetch detection settings for camera %s: %s", camera_id, result)
                continue
            detection_settings[camera_id] = result

        # /api/v1/recordings is ordered newest-first, so the first entry seen
        # per camera_id is that camera's most recent recording.
        last_recording: dict[int, dict[str, Any]] = {}
        for recording in recordings:
            camera_id = int(recording["camera_id"])
            last_recording.setdefault(camera_id, recording)

        return TbcData(
            status=status,
            cameras=cameras_by_id,
            detection_settings=detection_settings,
            last_recording_by_camera=last_recording,
            storage=storage,
            health=health,
        )
