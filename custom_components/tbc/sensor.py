"""Sensor platform for TBC Camera Manager."""
from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfInformation, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import TbcDataUpdateCoordinator
from .entity import EntityFactory, TbcCameraEntity, TbcHubEntity, TbcListItemEntity, async_setup_entities
from .util import parse_tbc_timestamp


@dataclass(frozen=True, kw_only=True)
class TbcCameraSensorDescription(SensorEntityDescription):
    """A value directly from the camera's details, which TBC before 0.14 does not have."""


CAMERA_SENSORS = (
    TbcCameraSensorDescription(
        key="recordings_today",
        translation_key="recordings_today",
        icon="mdi:filmstrip",
        state_class=SensorStateClass.TOTAL_INCREASING,
    ),
    TbcCameraSensorDescription(
        key="recordings_size_bytes",
        translation_key="recordings_size",
        icon="mdi:harddisk",
        device_class=SensorDeviceClass.DATA_SIZE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfInformation.BYTES,
        suggested_unit_of_measurement=UnitOfInformation.GIGABYTES,
        suggested_display_precision=1,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
)

# Values the camera reports about itself, by TBC's key.
DEVICE_SENSORS = {
    description.key: description
    for description in (
        SensorEntityDescription(
            key="battery",
            device_class=SensorDeviceClass.BATTERY,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=PERCENTAGE,
        ),
        SensorEntityDescription(
            key="battery_temperature",
            device_class=SensorDeviceClass.TEMPERATURE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        ),
        SensorEntityDescription(key="battery_status", icon="mdi:battery-charging"),
        SensorEntityDescription(
            key="wifi_signal",
            icon="mdi:wifi",
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=PERCENTAGE,
        ),
        SensorEntityDescription(key="sdcard_status", icon="mdi:micro-sd"),
        SensorEntityDescription(
            key="sdcard_free",
            icon="mdi:micro-sd",
            device_class=SensorDeviceClass.DATA_SIZE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfInformation.MEGABYTES,
        ),
        SensorEntityDescription(
            key="sdcard_capacity",
            icon="mdi:micro-sd",
            device_class=SensorDeviceClass.DATA_SIZE,
            native_unit_of_measurement=UnitOfInformation.MEGABYTES,
        ),
    )
}


def _describe(coordinator: TbcDataUpdateCoordinator) -> Iterator[EntityFactory]:
    data = coordinator.data
    yield "camera_count", lambda: TbcCameraCountSensor(coordinator)
    yield "cpu_usage", lambda: TbcCpuUsageSensor(coordinator)
    yield "memory_usage", lambda: TbcMemoryUsageSensor(coordinator)
    for target in data.storage:
        storage_id = int(target["id"])
        yield f"storage_{storage_id}", lambda storage_id=storage_id: TbcStorageSensor(coordinator, storage_id)
        if data.storage_usage is not None:
            yield (
                f"storage_{storage_id}_used",
                lambda storage_id=storage_id: TbcStorageUsedSensor(coordinator, storage_id),
            )
    for camera_id in data.cameras:
        yield from _describe_camera(coordinator, camera_id)


def _describe_camera(coordinator: TbcDataUpdateCoordinator, camera_id: int) -> Iterator[EntityFactory]:
    details = coordinator.data.details.get(camera_id, {})
    basics: tuple[Callable[..., SensorEntity], ...] = (
        TbcLastMotionSensor,
        TbcCameraStatusSensor,
        TbcActiveDetectionsSensor,
    )
    for sensor in basics:
        yield f"{camera_id}_{sensor.__name__}", lambda sensor=sensor: sensor(coordinator, camera_id)
    for description in CAMERA_SENSORS:
        if description.key in details:
            yield (
                f"{camera_id}_{description.key}",
                lambda description=description: TbcCameraValueSensor(coordinator, camera_id, description),
            )
    # Only for installations that use recognition: from the first recognized face/plate on.
    for kind in details.get("last_recognition", {}):
        yield f"{camera_id}_last_{kind}", lambda kind=kind: TbcLastRecognitionSensor(coordinator, camera_id, kind)
    for item in details.get("sensors", []):
        if item["key"] in DEVICE_SENSORS:
            yield (
                f"{camera_id}_device_{item['key']}",
                lambda key=item["key"]: TbcDeviceSensor(coordinator, camera_id, key),
            )
    for zone in details.get("zones", []):
        if zone["mode"] != "line":
            continue
        for direction in ("in", "out"):
            yield (
                f"{camera_id}_zone_{zone['id']}_{direction}",
                lambda zone=zone, direction=direction: TbcLineCounterSensor(coordinator, camera_id, zone, direction),
            )


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_setup_entities(entry, async_add_entities, _describe)


class TbcCameraValueSensor(TbcCameraEntity, SensorEntity):
    """A value from the camera's details."""

    def __init__(
        self, coordinator: TbcDataUpdateCoordinator, camera_id: int, description: TbcCameraSensorDescription
    ) -> None:
        super().__init__(coordinator, camera_id, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> int | None:
        return self._details.get(self.entity_description.key)


class TbcDeviceSensor(TbcListItemEntity, SensorEntity):
    """A value the camera reports about itself: battery, WiFi, SD card."""

    _list_name = "sensors"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: TbcDataUpdateCoordinator, camera_id: int, key: str) -> None:
        super().__init__(coordinator, camera_id, key, f"device_{key}")
        self.entity_description = DEVICE_SENSORS[key]
        self._attr_translation_key = f"device_{key}"

    @property
    def native_value(self) -> Any:
        return self._item.get("value")


class TbcLineCounterSensor(TbcListItemEntity, SensorEntity):
    """How often a counting line was crossed in one direction."""

    _list_name = "zones"
    _id_field = "id"
    _attr_state_class = SensorStateClass.TOTAL_INCREASING

    def __init__(
        self, coordinator: TbcDataUpdateCoordinator, camera_id: int, zone: dict[str, Any], direction: str
    ) -> None:
        super().__init__(coordinator, camera_id, zone["id"], f"zone_{zone['id']}_{direction}")
        self._direction = direction
        self._attr_translation_key = f"line_{direction}"
        self._attr_translation_placeholders = {"zone": zone["name"]}
        self._attr_icon = "mdi:location-enter" if direction == "in" else "mdi:location-exit"

    @property
    def native_value(self) -> int | None:
        return self._item.get(f"crossing_{self._direction}")


class TbcLastRecognitionSensor(TbcCameraEntity, SensorEntity):
    """The name of the last recognized face, or the last license plate."""

    def __init__(self, coordinator: TbcDataUpdateCoordinator, camera_id: int, kind: str) -> None:
        super().__init__(coordinator, camera_id, f"last_{kind}")
        self._kind = kind
        self._attr_translation_key = f"last_{kind}"
        self._attr_icon = "mdi:face-recognition" if kind == "face" else "mdi:car-info"

    @property
    def _event(self) -> dict[str, Any]:
        return self._details.get("last_recognition", {}).get(self._kind, {})

    @property
    def native_value(self) -> str | None:
        return self._event.get("label")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        event = self._event
        return {
            "known": event.get("known"),
            "confidence": event.get("confidence"),
            "recognized_at": parse_tbc_timestamp(event.get("created_at")),
            "recording_id": event.get("recording_id"),
        }


class TbcStorageUsedSensor(TbcHubEntity, SensorEntity):
    """Bytes of all recordings on a storage destination."""

    _attr_translation_key = "storage_used"
    _attr_icon = "mdi:harddisk"
    _attr_device_class = SensorDeviceClass.DATA_SIZE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfInformation.BYTES
    _attr_suggested_unit_of_measurement = UnitOfInformation.GIGABYTES
    _attr_suggested_display_precision = 1

    def __init__(self, coordinator: TbcDataUpdateCoordinator, storage_id: int) -> None:
        super().__init__(coordinator)
        self._storage_id = storage_id
        self._attr_unique_id = f"{coordinator.entry.entry_id}_storage_{storage_id}_used"
        self._attr_translation_placeholders = {"name": self._target.get("name") or str(storage_id)}

    @property
    def _target(self) -> dict[str, Any]:
        targets = self.coordinator.data.storage
        return next((target for target in targets if int(target["id"]) == self._storage_id), {})

    @property
    def available(self) -> bool:
        return super().available and bool(self._target)

    @property
    def native_value(self) -> int:
        return (self.coordinator.data.storage_usage or {}).get(str(self._storage_id), 0)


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
    _attr_entity_category = EntityCategory.DIAGNOSTIC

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
    _attr_entity_category = EntityCategory.DIAGNOSTIC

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
