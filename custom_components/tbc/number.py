"""Number platform for TBC Camera Manager.

Only registered when the configured API token has control (write) access.
"""
from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import TbcDataUpdateCoordinator
from .entity import TbcCameraEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: TbcDataUpdateCoordinator = entry.runtime_data.coordinator
    if not coordinator.data.can_control:
        return
    async_add_entities(
        TbcDetectionConfidenceNumber(coordinator, camera_id) for camera_id in coordinator.data.cameras
    )


class TbcDetectionConfidenceNumber(TbcCameraEntity, NumberEntity):
    """AI detection confidence threshold (0.05-1.0)."""

    _attr_translation_key = "detection_confidence"
    _attr_icon = "mdi:target-account"
    _attr_native_min_value = 0.05
    _attr_native_max_value = 1.0
    _attr_native_step = 0.05
    _attr_mode = NumberMode.SLIDER

    def __init__(self, coordinator: TbcDataUpdateCoordinator, camera_id: int) -> None:
        super().__init__(coordinator, camera_id)
        self._attr_unique_id = f"{coordinator.entry.entry_id}_camera_{camera_id}_detection_confidence"

    @property
    def native_value(self) -> float | None:
        settings = self.coordinator.data.detection_settings.get(self._camera_id, {})
        return settings.get("confidence_threshold")

    async def async_set_native_value(self, value: float) -> None:
        await self.coordinator.client.set_camera_detection(self._camera_id, confidence_threshold=value)
        await self.coordinator.async_request_refresh()
