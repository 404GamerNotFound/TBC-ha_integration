"""Switch platform for TBC Camera Manager.

Only registered when the configured API token has control (write) access -
see GET /api/v1/status's api_can_control flag. A read-only token simply gets
no switch entities; re-add/reload the integration after upgrading a token's
scope in TBC for these to appear.
"""
from __future__ import annotations

import logging

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import TbcDataUpdateCoordinator
from .entity import TbcCameraEntity

LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: TbcDataUpdateCoordinator = entry.runtime_data.coordinator
    if not coordinator.data.can_control:
        return

    entities: list[SwitchEntity] = []
    for camera_id in coordinator.data.cameras:
        entities.append(TbcRecordingSwitch(coordinator, camera_id))
        entities.append(TbcContinuousRecordingSwitch(coordinator, camera_id))
        entities.append(TbcDetectionSwitch(coordinator, camera_id))
    async_add_entities(entities)


class _TbcCameraSwitch(TbcCameraEntity, SwitchEntity):
    """Common optimistic-update plumbing for the camera setting switches."""

    async def _async_set(self, enabled: bool) -> None:
        try:
            await self._async_write(enabled)
        except Exception:
            LOGGER.exception("Failed to update %s for camera %s", self.translation_key, self._camera_id)
            raise
        finally:
            await self.coordinator.async_request_refresh()

    async def _async_write(self, enabled: bool) -> None:
        raise NotImplementedError

    async def async_turn_on(self, **kwargs) -> None:
        await self._async_set(True)

    async def async_turn_off(self, **kwargs) -> None:
        await self._async_set(False)


class TbcRecordingSwitch(_TbcCameraSwitch):
    """Event-triggered recording, on/off."""

    _attr_translation_key = "recording"
    _attr_icon = "mdi:record-rec"

    def __init__(self, coordinator: TbcDataUpdateCoordinator, camera_id: int) -> None:
        super().__init__(coordinator, camera_id)
        self._attr_unique_id = f"{coordinator.entry.entry_id}_camera_{camera_id}_recording"

    @property
    def is_on(self) -> bool:
        return bool(self._camera.get("recording_enabled"))

    async def _async_write(self, enabled: bool) -> None:
        await self.coordinator.client.set_camera_recording(self._camera_id, enabled=enabled)


class TbcContinuousRecordingSwitch(_TbcCameraSwitch):
    """24/7 continuous recording, on/off."""

    _attr_translation_key = "continuous_recording"
    _attr_icon = "mdi:record-circle"

    def __init__(self, coordinator: TbcDataUpdateCoordinator, camera_id: int) -> None:
        super().__init__(coordinator, camera_id)
        self._attr_unique_id = f"{coordinator.entry.entry_id}_camera_{camera_id}_continuous_recording"

    @property
    def is_on(self) -> bool:
        return bool(self._camera.get("continuous_recording_enabled"))

    async def _async_write(self, enabled: bool) -> None:
        await self.coordinator.client.set_camera_continuous_recording(self._camera_id, enabled=enabled)


class TbcDetectionSwitch(_TbcCameraSwitch):
    """Local AI detection, on/off."""

    _attr_translation_key = "ai_detection"
    _attr_icon = "mdi:motion-sensor"

    def __init__(self, coordinator: TbcDataUpdateCoordinator, camera_id: int) -> None:
        super().__init__(coordinator, camera_id)
        self._attr_unique_id = f"{coordinator.entry.entry_id}_camera_{camera_id}_ai_detection"

    @property
    def is_on(self) -> bool:
        settings = self.coordinator.data.detection_settings.get(self._camera_id, {})
        return bool(settings.get("enabled"))

    async def _async_write(self, enabled: bool) -> None:
        await self.coordinator.client.set_camera_detection(self._camera_id, enabled=enabled)
