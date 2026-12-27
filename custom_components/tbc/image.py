"""Image platform for TBC Camera Manager: pictures of the latest events."""
from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime
from typing import Any

from homeassistant.components.image import ImageEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import TbcApiError
from .coordinator import TbcDataUpdateCoordinator
from .entity import EntityFactory, TbcCameraEntity, async_setup_entities
from .util import parse_tbc_timestamp

ICONS = {"recording": "mdi:image", "face": "mdi:face-recognition", "plate": "mdi:car-info"}


def _describe(coordinator: TbcDataUpdateCoordinator) -> Iterator[EntityFactory]:
    for camera_id in coordinator.data.cameras:
        recognized = coordinator.data.details.get(camera_id, {}).get("last_recognition", {})
        for kind in ("recording", *recognized):
            yield (
                f"{camera_id}_{kind}",
                lambda camera_id=camera_id, kind=kind: TbcEventImage(coordinator, camera_id, kind),
            )


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_setup_entities(entry, async_add_entities, _describe)


class TbcEventImage(TbcCameraEntity, ImageEntity):
    """The preview image of the last clip, or the last recognized face or license plate."""

    _attr_content_type = "image/jpeg"

    def __init__(self, coordinator: TbcDataUpdateCoordinator, camera_id: int, kind: str) -> None:
        TbcCameraEntity.__init__(self, coordinator, camera_id, f"last_{kind}_image")
        ImageEntity.__init__(self, coordinator.hass)
        self._kind = kind
        self._attr_translation_key = f"last_{kind}"
        self._attr_icon = ICONS[kind]
        self._path: str | None = None
        self._bytes: bytes | None = None
        self._update_source()

    @property
    def _source(self) -> dict[str, Any]:
        if self._kind == "recording":
            return self.coordinator.data.last_recording_by_camera.get(self._camera_id, {})
        return self._details.get("last_recognition", {}).get(self._kind, {})

    def _update_source(self) -> None:
        source = self._source
        path = source.get("snapshot_url")
        # A clip has no image until it is finished; keep showing the previous one.
        if path and path != self._path:
            self._path = path
            self._bytes = None
            self._attr_image_last_updated = self._timestamp(source)

    @staticmethod
    def _timestamp(source: dict[str, Any]) -> datetime | None:
        return parse_tbc_timestamp(source.get("started_at") or source.get("created_at"))

    @callback
    def _handle_coordinator_update(self) -> None:
        self._update_source()
        super()._handle_coordinator_update()

    async def async_image(self) -> bytes | None:
        if self._bytes is None and self._path:
            try:
                self._bytes = await self.coordinator.client.get_image(self._path)
            except TbcApiError:
                return None
        return self._bytes
