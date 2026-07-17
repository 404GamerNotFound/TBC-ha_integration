"""Sensor platform for TBC Camera Manager."""
from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import PERCENTAGE, UnitOfInformation
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import TbcDataUpdateCoordinator
from .entity import TbcCameraEntity, TbcHubEntity
from .util import parse_tbc_timestamp


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: TbcDataUpdateCoordinator = entry.runtime_data.coordinator

    entities: list[SensorEntity] = [
        TbcCameraCountSensor(coordinator),
        TbcCpuUsageSensor(coordinator),
        TbcMemoryUsageSensor(coordinator),
    ]
    for camera_id in coordinator.data.cameras:
        entities.append(TbcLastMotionSensor(coordinator, camera_id))
        entities.append(TbcCameraStatusSensor(coordinator, camera_id))
        entities.append(TbcActiveDetectionsSensor(coordinator, camera_id))
    for target in coordinator.data.storage:
        entities.append(TbcStorageSensor(coordinator, int(target["id"])))

    async_add_entities(entities)


class TbcCameraCountSensor(TbcHubEntity, SensorEntity):
    """Number of cameras configured in TBC."""

    _attr_translation_key = "camera_count"
    _attr_icon = "mdi:cctv"

    def __init__(self, coordinator: TbcDataUpdateCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.entry.entry_id}_camera_count"

    @property
    def native_value(self) -> int:
        return int(self.coordinator.data.status.get("camera_count") or 0)


class TbcCpuUsageSensor(TbcHubEntity, SensorEntity):
    """TBC host's current CPU utilization."""

    _attr_translation_key = "cpu_usage"
    _attr_icon = "mdi:chip"
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_entity_category = "diagnostic"

    def __init__(self, coordinator: TbcDataUpdateCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.entry.entry_id}_cpu_usage"

    @property
    def _system_usage(self) -> dict[str, Any]:
        return self.coordinator.data.health.get("system_usage") or {}

    @property
    def native_value(self) -> float | None:
        return self._system_usage.get("cpu_percent")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        usage = self._system_usage
        return {"cpu_cores": usage.get("cpu_cores"), "load_average": usage.get("load_label")}


class TbcMemoryUsageSensor(TbcHubEntity, SensorEntity):
    """TBC host's current memory utilization."""

    _attr_translation_key = "memory_usage"
    _attr_icon = "mdi:memory"
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_entity_category = "diagnostic"

    def __init__(self, coordinator: TbcDataUpdateCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.entry.entry_id}_memory_usage"

    @property
    def _system_usage(self) -> dict[str, Any]:
        return self.coordinator.data.health.get("system_usage") or {}

    @property
    def native_value(self) -> float | None:
        return self._system_usage.get("memory_percent")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        usage = self._system_usage
        used = usage.get("memory_used_mb")
        total = usage.get("memory_total_mb")
        return {
            "memory_used": f"{used} {UnitOfInformation.MEGABYTES}" if used is not None else None,
            "memory_total": f"{total} {UnitOfInformation.MEGABYTES}" if total is not None else None,
        }


class TbcActiveDetectionsSensor(TbcCameraEntity, SensorEntity):
    """How many of a camera's detection types are currently active."""

    _attr_translation_key = "active_detections"
    _attr_icon = "mdi:eye-check"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator: TbcDataUpdateCoordinator, camera_id: int) -> None:
        super().__init__(coordinator, camera_id)
        self._attr_unique_id = f"{coordinator.entry.entry_id}_camera_{camera_id}_active_detections"

    @property
    def native_value(self) -> int:
        return int(self._camera.get("active_count") or 0)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "configured_detections": self._camera.get("detection_count"),
            "supported_detections": self._camera.get("supported_count"),
        }


class TbcStorageSensor(TbcHubEntity, SensorEntity):
    """A configured TBC storage destination's health status message."""

    _attr_translation_key = "storage"
    _attr_icon = "mdi:harddisk"

    def __init__(self, coordinator: TbcDataUpdateCoordinator, storage_id: int) -> None:
        super().__init__(coordinator)
        self._storage_id = storage_id
        self._attr_unique_id = f"{coordinator.entry.entry_id}_storage_{storage_id}"

    @property
    def _target(self) -> dict[str, Any]:
        for target in self.coordinator.data.storage:
            if int(target["id"]) == self._storage_id:
                return target
        return {}

    @property
    def _health_item(self) -> dict[str, Any] | None:
        for item in self.coordinator.data.health.get("items", []):
            if item.get("component_type") == "storage" and str(item.get("component_id")) == str(self._storage_id):
                return item
        return None

    @property
    def name(self) -> str:
        return self._target.get("name") or f"Storage {self._storage_id}"

    @property
    def native_value(self) -> str | None:
        item = self._health_item
        return item.get("message") if item else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        target = self._target
        item = self._health_item
        return {
            "kind": target.get("kind"),
            "retention_days": target.get("retention_days"),
            "retention_max_gb": target.get("retention_max_gb"),
            "status": item.get("status") if item else None,
        }

    @property
    def available(self) -> bool:
        return super().available and bool(self._target)


class TbcLastMotionSensor(TbcCameraEntity, SensorEntity):
    """Timestamp of a camera's most recent recording."""

    _attr_translation_key = "last_motion"
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:motion-sensor"

    def __init__(self, coordinator: TbcDataUpdateCoordinator, camera_id: int) -> None:
        super().__init__(coordinator, camera_id)
        self._attr_unique_id = f"{coordinator.entry.entry_id}_camera_{camera_id}_last_motion"

    @property
    def _recording(self) -> dict[str, Any] | None:
        return self.coordinator.data.last_recording_by_camera.get(self._camera_id)

    @property
    def native_value(self):
        recording = self._recording
        if not recording:
            return None
        return parse_tbc_timestamp(recording.get("started_at"))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        recording = self._recording
        if not recording:
            return {}
        return {
            "event_label": recording.get("label"),
            "detection_key": recording.get("detection_key"),
            "recording_id": recording.get("id"),
            "snapshot_url": recording.get("snapshot_url"),
        }


class TbcCameraStatusSensor(TbcCameraEntity, SensorEntity):
    """A camera's last connectivity probe status."""

    _attr_translation_key = "camera_status"
    _attr_icon = "mdi:connection"

    def __init__(self, coordinator: TbcDataUpdateCoordinator, camera_id: int) -> None:
        super().__init__(coordinator, camera_id)
        self._attr_unique_id = f"{coordinator.entry.entry_id}_camera_{camera_id}_status"

    @property
    def native_value(self) -> str | None:
        return self._camera.get("status")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"status_message": self._camera.get("status_message")}
