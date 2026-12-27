"""Event platform for TBC Camera Manager."""
from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from homeassistant.components.event import EventEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import TbcDataUpdateCoordinator
from .entity import EntityFactory, TbcCameraEntity, async_setup_entities

EVENT_TYPES = [
    "detection_started",
    "detection_ended",
    "recording_started",
    "recording_finished",
    "recording_failed",
    "recording_skipped",
    "face_recognized",
    "plate_recognized",
]
ATTRIBUTES = ("detection_key", "source", "label", "known", "recognition_id", "recording_id")


def _describe(coordinator: TbcDataUpdateCoordinator) -> Iterator[EntityFactory]:
    if coordinator.data.event_cursor is None:
        return
    for camera_id in coordinator.data.cameras:
        yield str(camera_id), lambda camera_id=camera_id: TbcCameraEvent(coordinator, camera_id)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_setup_entities(entry, async_add_entities, _describe)


class TbcCameraEvent(TbcCameraEntity, EventEntity):
    """Everything that happens on a camera, the moment it happens."""

    _attr_translation_key = "activity"
    _attr_icon = "mdi:cctv"
    _attr_event_types = EVENT_TYPES

    def __init__(self, coordinator: TbcDataUpdateCoordinator, camera_id: int) -> None:
        super().__init__(coordinator, camera_id, "activity")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self.coordinator.async_add_event_listener(self._camera_id, self._handle_event))

    @callback
    def _handle_event(self, event: dict[str, Any]) -> None:
        if event["type"] not in EVENT_TYPES:
            return
        attributes = {key: event[key] for key in ATTRIBUTES if event.get(key) is not None}
        self._trigger_event(event["type"], attributes)
        self.async_write_ha_state()
