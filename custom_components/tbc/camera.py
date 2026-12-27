"""Camera platform for TBC Camera Manager."""
from __future__ import annotations

import logging
from collections.abc import Iterator
from typing import Any

import voluptuous as vol
from homeassistant.components.camera import Camera, CameraEntityFeature
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceResponse, SupportsResponse
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.entity_platform import AddEntitiesCallback, async_get_current_platform

from .api import TbcApiError
from .const import CAPABILITY_LIVE, DEFAULT_CLIP_SECONDS
from .coordinator import TbcDataUpdateCoordinator
from .entity import EntityFactory, TbcCameraEntity, TbcHubEntity, async_setup_entities

LOGGER = logging.getLogger(__name__)

PTZ_COMMANDS = {
    "up": "Up",
    "down": "Down",
    "left": "Left",
    "right": "Right",
    "up_left": "LeftUp",
    "down_left": "LeftDown",
    "up_right": "RightUp",
    "down_right": "RightDown",
    "zoom_in": "ZoomInc",
    "zoom_out": "ZoomDec",
    "stop": "Stop",
}


def _describe(coordinator: TbcDataUpdateCoordinator) -> Iterator[EntityFactory]:
    data = coordinator.data
    for camera_id, camera in data.cameras.items():
        yield str(camera_id), lambda camera_id=camera_id: TbcCamera(coordinator, camera_id)
        channels = [channel for channel in data.details.get(camera_id, {}).get("channels", []) if channel["enabled"]]
        # The only channel of a normal camera is the camera itself.
        if len(channels) < 2 or CAPABILITY_LIVE not in (camera.get("capabilities") or []):
            continue
        for channel in channels:
            if channel["has_stream"]:
                yield (
                    f"channel_{channel['id']}",
                    lambda camera_id=camera_id, channel=channel: TbcChannelCamera(coordinator, camera_id, channel),
                )
    if data.birdseye.get("enabled"):
        yield "birdseye", lambda: TbcBirdseyeCamera(coordinator)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_setup_entities(entry, async_add_entities, _describe)

    platform = async_get_current_platform()
    platform.async_register_entity_service(
        "ptz",
        {
            vol.Required("move"): vol.In(PTZ_COMMANDS),
            vol.Optional("speed"): vol.All(vol.Coerce(int), vol.Range(min=1, max=100)),
        },
        "async_ptz",
    )
    platform.async_register_entity_service(
        "start_recording",
        {vol.Optional("duration", default=DEFAULT_CLIP_SECONDS): vol.All(vol.Coerce(int), vol.Range(min=5, max=3600))},
        "async_start_recording",
        supports_response=SupportsResponse.OPTIONAL,
    )
    platform.async_register_entity_service(
        "get_recordings",
        {
            vol.Optional("detection_key"): cv.string,
            vol.Optional("date_from"): cv.date,
            vol.Optional("date_to"): cv.date,
            vol.Optional("limit", default=20): vol.All(vol.Coerce(int), vol.Range(min=1, max=200)),
        },
        "async_get_recordings",
        supports_response=SupportsResponse.ONLY,
    )
    platform.async_register_entity_service(
        "set_recording_lock",
        {vol.Required("recording_id"): cv.positive_int, vol.Required("locked"): cv.boolean},
        "async_set_recording_lock",
    )


class TbcStreamCamera(Camera):
    """What all TBC cameras have in common: a still image, a stream, and the actions."""

    coordinator: TbcDataUpdateCoordinator

    async def _async_fetch_image(self) -> bytes:
        raise NotImplementedError

    async def async_camera_image(self, width: int | None = None, height: int | None = None) -> bytes | None:
        try:
            return await self._async_fetch_image()
        except TbcApiError:
            LOGGER.debug("Snapshot fetch failed for %s", self.entity_id, exc_info=True)
            return None

    def _require_camera(self) -> int:
        raise ServiceValidationError("This action needs a single camera, not the Birdseye overview")

    async def async_ptz(self, move: str, speed: int | None = None) -> None:
        camera_id = self._require_camera()
        channel = getattr(self, "_channel_index", 0)
        await self.coordinator.async_command(
            self.coordinator.client.ptz(camera_id, PTZ_COMMANDS[move], speed=speed, channel=channel), refresh=False
        )

    async def async_start_recording(self, duration: int) -> ServiceResponse:
        camera_id = self._require_camera()
        if getattr(self, "_channel_index", 0):
            raise ServiceValidationError("TBC records the main stream of a device, not single channels")
        recording_id = await self.coordinator.async_command(
            self.coordinator.client.start_recording(camera_id, duration)
        )
        return {"recording_id": recording_id}

    async def async_get_recordings(self, limit: int, **filters: Any) -> ServiceResponse:
        camera_id = self._require_camera()
        params = {key: str(value) for key, value in filters.items()}
        recordings = await self.coordinator.async_command(
            self.coordinator.client.get_recordings(limit=limit, camera_id=camera_id, **params), refresh=False
        )
        prefix = f"media-source://tbc/{self.coordinator.entry.entry_id}/recording"
        return {"recordings": [{**item, "media_content_id": f"{prefix}/{item['id']}"} for item in recordings]}

    async def async_set_recording_lock(self, recording_id: int, locked: bool) -> None:
        camera_id = self._require_camera()
        client = self.coordinator.client
        recording = await self.coordinator.async_command(client.get_recording(recording_id), refresh=False)
        if int(recording["camera_id"]) != camera_id:
            raise ServiceValidationError(f"Recording {recording_id} belongs to another camera")
        await self.coordinator.async_command(client.set_recording_lock(recording_id, locked), refresh=False)


class TbcCamera(TbcCameraEntity, TbcStreamCamera):
    """A TBC camera, shown as a still image that refreshes on demand and, for
    cameras with live capability, as a live HLS stream."""

    _attr_name = None  # use the device name
    _attr_translation_key = "camera"

    def __init__(self, coordinator: TbcDataUpdateCoordinator, camera_id: int) -> None:
        TbcCameraEntity.__init__(self, coordinator, camera_id, "camera")
        Camera.__init__(self)
        if self._is_live:
            self._attr_supported_features = CameraEntityFeature.STREAM

    @property
    def _is_live(self) -> bool:
        return CAPABILITY_LIVE in (self._camera.get("capabilities") or [])

    @property
    def is_streaming(self) -> bool:
        return self._is_live

    @property
    def is_recording(self) -> bool:
        return bool(self._details.get("recording_now"))

    def _require_camera(self) -> int:
        return self._camera_id

    async def _async_fetch_image(self) -> bytes:
        return await self.coordinator.client.get_camera_snapshot(self._camera_id)

    async def stream_source(self) -> str | None:
        return self.coordinator.client.stream_url(self._camera_id) if self._is_live else None


class TbcChannelCamera(TbcCameraEntity, TbcStreamCamera):
    """One channel of an NVR or multi-lens camera."""

    _attr_supported_features = CameraEntityFeature.STREAM
    _attr_is_streaming = True

    def __init__(self, coordinator: TbcDataUpdateCoordinator, camera_id: int, channel: dict[str, Any]) -> None:
        TbcCameraEntity.__init__(self, coordinator, camera_id, f"channel_{channel['id']}")
        Camera.__init__(self)
        self._channel_id = channel["id"]
        self._channel_index = channel["index"]
        self._attr_name = channel["name"]

    @property
    def available(self) -> bool:
        channels = self._details.get("channels", [])
        return super().available and any(item["id"] == self._channel_id and item["enabled"] for item in channels)

    def _require_camera(self) -> int:
        return self._camera_id

    async def _async_fetch_image(self) -> bytes:
        return await self.coordinator.client.get_image(f"/api/v1/channels/{self._channel_id}/snapshot")

    async def stream_source(self) -> str | None:
        return self.coordinator.client.channel_stream_url(self._channel_id)


class TbcBirdseyeCamera(TbcHubEntity, TbcStreamCamera):
    """TBC's mosaic of several cameras in one stream."""

    _attr_translation_key = "birdseye"
    _attr_icon = "mdi:view-grid"
    _attr_supported_features = CameraEntityFeature.STREAM
    _attr_is_streaming = True

    def __init__(self, coordinator: TbcDataUpdateCoordinator) -> None:
        TbcHubEntity.__init__(self, coordinator)
        Camera.__init__(self)
        self._attr_unique_id = f"{coordinator.entry.entry_id}_birdseye"

    @property
    def available(self) -> bool:
        return super().available and bool(self.coordinator.data.birdseye.get("enabled"))

    async def async_camera_image(self, width: int | None = None, height: int | None = None) -> bytes | None:
        """TBC has no still image of the mosaic, and starting its transcoding just for a
        dashboard tile would be expensive - so only while somebody is watching anyway."""
        if self.stream is None:
            return None
        return await self.stream.async_get_image(width=width, height=height)

    async def stream_source(self) -> str | None:
        return self.coordinator.client.birdseye_stream_url()
