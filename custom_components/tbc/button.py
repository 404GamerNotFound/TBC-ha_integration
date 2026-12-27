"""Button platform for TBC Camera Manager."""
from __future__ import annotations

from collections.abc import Iterator

from homeassistant.components.button import ButtonDeviceClass, ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import CAPABILITY_LIVE, DEFAULT_CLIP_SECONDS
from .coordinator import TbcDataUpdateCoordinator
from .entity import (
    EntityFactory,
    TbcCameraEntity,
    TbcControlEntity,
    TbcListItemEntity,
    async_setup_entities,
    describe_controls,
)


def _describe(coordinator: TbcDataUpdateCoordinator) -> Iterator[EntityFactory]:
    data = coordinator.data
    if not data.can_control or data.event_cursor is None:
        return
    for camera_id, camera in data.cameras.items():
        yield f"{camera_id}_refresh", lambda camera_id=camera_id: TbcRefreshButton(coordinator, camera_id)
        if CAPABILITY_LIVE in (camera.get("capabilities") or []):
            yield f"{camera_id}_record", lambda camera_id=camera_id: TbcRecordButton(coordinator, camera_id)
        for zone in data.details.get(camera_id, {}).get("zones", []):
            if zone["mode"] == "line":
                yield (
                    f"{camera_id}_zone_{zone['id']}_reset",
                    lambda camera_id=camera_id, zone=zone: TbcZoneResetButton(coordinator, camera_id, zone),
                )
    yield from describe_controls(coordinator, "button", TbcControlButton)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_setup_entities(entry, async_add_entities, _describe)


class TbcRefreshButton(TbcCameraEntity, ButtonEntity):
    """Makes TBC check the camera right now instead of at its next poll."""

    _attr_translation_key = "refresh"
    _attr_icon = "mdi:refresh"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: TbcDataUpdateCoordinator, camera_id: int) -> None:
        super().__init__(coordinator, camera_id, "refresh")

    async def async_press(self) -> None:
        await self.coordinator.async_command(self.coordinator.client.refresh_camera(self._camera_id))


class TbcRecordButton(TbcCameraEntity, ButtonEntity):
    """Records a clip of default length; the start_recording action takes a duration."""

    _attr_translation_key = "record_clip"
    _attr_icon = "mdi:record"

    def __init__(self, coordinator: TbcDataUpdateCoordinator, camera_id: int) -> None:
        super().__init__(coordinator, camera_id, "record_clip")

    async def async_press(self) -> None:
        await self.coordinator.async_command(
            self.coordinator.client.start_recording(self._camera_id, DEFAULT_CLIP_SECONDS)
        )


class TbcZoneResetButton(TbcListItemEntity, ButtonEntity):
    """Sets both counters of a counting line back to zero."""

    _list_name = "zones"
    _id_field = "id"
    _attr_translation_key = "zone_reset"
    _attr_icon = "mdi:counter"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: TbcDataUpdateCoordinator, camera_id: int, zone: dict) -> None:
        super().__init__(coordinator, camera_id, zone["id"], f"zone_{zone['id']}_reset")
        self._attr_translation_placeholders = {"zone": zone["name"]}

    async def async_press(self) -> None:
        await self.coordinator.async_command(
            self.coordinator.client.reset_zone_counts(self._camera_id, self._item_id)
        )


class TbcControlButton(TbcControlEntity, ButtonEntity):
    """A momentary control of the camera: siren, PTZ step, quick reply, restart."""

    def __init__(self, coordinator: TbcDataUpdateCoordinator, camera_id: int, control: dict) -> None:
        super().__init__(coordinator, camera_id, control)
        if control["key"] == "reboot":
            self._attr_device_class = ButtonDeviceClass.RESTART

    @property
    def assumed_state(self) -> bool:
        return False

    async def async_press(self) -> None:
        await self._async_send()
