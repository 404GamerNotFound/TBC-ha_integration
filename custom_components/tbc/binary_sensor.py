"""Binary sensor platform for TBC Camera Manager.

Detections follow TBC's event feed and switch immediately. With a TBC version
before 0.14, which has no feed, they are as current as the last poll.
"""
from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import TbcDataUpdateCoordinator
from .entity import EntityFactory, TbcCameraEntity, TbcHubEntity, TbcListItemEntity, async_setup_entities
from .names import detection_device_class, detection_name


def _describe(coordinator: TbcDataUpdateCoordinator) -> Iterator[EntityFactory]:
    data = coordinator.data
    yield "update_available", lambda: TbcUpdateAvailableBinarySensor(coordinator)
    yield "problem", lambda: TbcProblemBinarySensor(coordinator)
    if any(item.get("component_type") == "mqtt" for item in data.health.get("items", [])):
        yield "mqtt_connected", lambda: TbcMqttConnectedBinarySensor(coordinator)
    for camera_id in data.cameras:
        yield f"{camera_id}_online", lambda camera_id=camera_id: TbcCameraOnlineBinarySensor(coordinator, camera_id)
        details = data.details.get(camera_id, {})
        if "recording_now" in details:
            yield (
                f"{camera_id}_recording_now",
                lambda camera_id=camera_id: TbcRecordingBinarySensor(coordinator, camera_id),
            )
        for detection in details.get("detections", []):
            if detection["supported"]:
                yield (
                    f"{camera_id}_detection_{detection['key']}",
                    lambda camera_id=camera_id, detection=detection: TbcDetectionBinarySensor(
                        coordinator, camera_id, detection
                    ),
                )


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_setup_entities(entry, async_add_entities, _describe)


class TbcDetectionBinarySensor(TbcListItemEntity, BinarySensorEntity):
    """Whether the camera, or TBC's local AI, currently detects something."""

    _list_name = "detections"

    def __init__(self, coordinator: TbcDataUpdateCoordinator, camera_id: int, detection: dict[str, Any]) -> None:
        key = detection["key"]
        super().__init__(coordinator, camera_id, key, f"detection_{key}")
        channels = {channel["index"]: channel["name"] for channel in self._details.get("channels", [])}
        self._attr_name = detection_name(key, detection.get("label"), channels)
        self._attr_device_class = detection_device_class(key)

    @property
    def is_on(self) -> bool:
        return bool(self._item.get("active"))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"detection_key": self._item_id, "source": self._item.get("source")}


class TbcCameraOnlineBinarySensor(TbcCameraEntity, BinarySensorEntity):
    """Whether TBC reached the camera at its last check."""

    _attr_translation_key = "online"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: TbcDataUpdateCoordinator, camera_id: int) -> None:
        super().__init__(coordinator, camera_id, "online")

    @property
    def is_on(self) -> bool | None:
        status = self._camera.get("status")
        # "warn" and "warning": reachable, but something is off. Before the first check there is no status.
        return {"ok": True, "active": True, "warn": True, "warning": True, "error": False}.get(status)


class TbcRecordingBinarySensor(TbcCameraEntity, BinarySensorEntity):
    """Whether an event or manual clip is being recorded right now."""

    _attr_translation_key = "recording_now"
    _attr_device_class = BinarySensorDeviceClass.RUNNING

    def __init__(self, coordinator: TbcDataUpdateCoordinator, camera_id: int) -> None:
        super().__init__(coordinator, camera_id, "recording_now")

    @property
    def is_on(self) -> bool | None:
        return self._details.get("recording_now")


class TbcProblemBinarySensor(TbcHubEntity, BinarySensorEntity):
    """Whether any of TBC's health checks (cameras, storage, MQTT) reports a problem."""

    _attr_translation_key = "problem"
    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: TbcDataUpdateCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.entry.entry_id}_problem"

    @property
    def _problems(self) -> list[str]:
        items = self.coordinator.data.health.get("items", [])
        return [f"{item.get('component_type')}: {item.get('message')}" for item in items if item.get("status") != "ok"]

    @property
    def is_on(self) -> bool:
        return bool(self._problems)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"problems": self._problems}


class TbcUpdateAvailableBinarySensor(TbcHubEntity, BinarySensorEntity):
    """Whether a newer TBC release is available."""

    _attr_translation_key = "update_available"
    _attr_device_class = BinarySensorDeviceClass.UPDATE
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: TbcDataUpdateCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.entry.entry_id}_update_available"

    @property
    def is_on(self) -> bool:
        return bool(self.coordinator.data.status.get("update_available"))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "installed_version": self.coordinator.data.status.get("app_version"),
            "latest_version": self.coordinator.data.status.get("latest_version"),
        }


class TbcMqttConnectedBinarySensor(TbcHubEntity, BinarySensorEntity):
    """Whether TBC's own MQTT broker connection is healthy.

    Only created when TBC reports an MQTT health item at all (i.e. MQTT is
    configured in TBC), since an installation that never enabled MQTT has
    nothing meaningful to show here.
    """

    _attr_translation_key = "mqtt_connected"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: TbcDataUpdateCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.entry.entry_id}_mqtt_connected"

    @property
    def _health_item(self) -> dict[str, Any] | None:
        for item in self.coordinator.data.health.get("items", []):
            if item.get("component_type") == "mqtt":
                return item
        return None

    @property
    def is_on(self) -> bool:
        item = self._health_item
        return bool(item and item.get("status") == "ok")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        item = self._health_item
        return {"message": item.get("message") if item else None}
