"""Binary sensor platform for TBC Camera Manager.

Instant per-camera motion binary sensors are intentionally not duplicated
here - TBC already publishes those directly via its built-in MQTT/Home
Assistant discovery feature, which reacts immediately rather than on this
integration's poll interval. See the README for details.
"""
from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import TbcDataUpdateCoordinator
from .entity import TbcHubEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: TbcDataUpdateCoordinator = entry.runtime_data.coordinator
    entities: list[BinarySensorEntity] = [TbcUpdateAvailableBinarySensor(coordinator)]
    if any(item.get("component_type") == "mqtt" for item in coordinator.data.health.get("items", [])):
        entities.append(TbcMqttConnectedBinarySensor(coordinator))
    async_add_entities(entities)


class TbcUpdateAvailableBinarySensor(TbcHubEntity, BinarySensorEntity):
    """Whether a newer TBC release is available."""

    _attr_translation_key = "update_available"
    _attr_device_class = BinarySensorDeviceClass.UPDATE
    _attr_entity_category = "diagnostic"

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
    _attr_entity_category = "diagnostic"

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
