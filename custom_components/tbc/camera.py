"""Camera platform for TBC Camera Manager."""
from __future__ import annotations

import logging

from homeassistant.components.camera import Camera, CameraEntityFeature
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import CAPABILITY_LIVE
from .coordinator import TbcDataUpdateCoordinator
from .entity import TbcCameraEntity

LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: TbcDataUpdateCoordinator = entry.runtime_data.coordinator
    async_add_entities(TbcCamera(coordinator, camera_id) for camera_id in coordinator.data.cameras)


class TbcCamera(TbcCameraEntity, Camera):
    """A TBC camera, shown as a still image that refreshes on demand and, for
    cameras with live capability, as a live HLS stream."""

    _attr_name = None  # use the device name
    _attr_translation_key = "camera"

    def __init__(self, coordinator: TbcDataUpdateCoordinator, camera_id: int) -> None:
        TbcCameraEntity.__init__(self, coordinator, camera_id)
        Camera.__init__(self)
        self._attr_unique_id = f"{coordinator.entry.entry_id}_camera_{camera_id}_camera"
        if CAPABILITY_LIVE in (self._camera.get("capabilities") or []):
            self._attr_supported_features = CameraEntityFeature.STREAM

    @property
    def is_streaming(self) -> bool:
        return CAPABILITY_LIVE in (self._camera.get("capabilities") or [])

    async def async_camera_image(self, width: int | None = None, height: int | None = None) -> bytes | None:
        try:
            return await self.coordinator.client.get_camera_snapshot(self._camera_id)
        except Exception:  # noqa: BLE001 - snapshot failures shouldn't crash the entity
            LOGGER.debug("Snapshot fetch failed for camera %s", self._camera_id, exc_info=True)
            return None

    async def stream_source(self) -> str | None:
        if CAPABILITY_LIVE not in (self._camera.get("capabilities") or []):
            return None
        return self.coordinator.client.stream_url(self._camera_id)
