"""Shared base entity classes for TBC platforms."""
from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER
from .coordinator import TbcDataUpdateCoordinator


class TbcHubEntity(CoordinatorEntity[TbcDataUpdateCoordinator]):
    """Base class for entities describing the TBC server itself."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: TbcDataUpdateCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.entry.entry_id)},
            manufacturer=MANUFACTURER,
            name=coordinator.data.status.get("app_name") or "TBC Camera Manager",
            model="TBC Camera Manager",
            sw_version=coordinator.data.status.get("app_version"),
            configuration_url=coordinator.client.base_url,
        )


class TbcCameraEntity(CoordinatorEntity[TbcDataUpdateCoordinator]):
    """Base class for entities tied to a single TBC camera."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: TbcDataUpdateCoordinator, camera_id: int) -> None:
        super().__init__(coordinator)
        self._camera_id = camera_id
        camera = coordinator.data.cameras.get(camera_id, {})
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{coordinator.entry.entry_id}_camera_{camera_id}")},
            manufacturer=camera.get("manufacturer") or MANUFACTURER,
            model=camera.get("model") or camera.get("module_label"),
            name=camera.get("name") or f"Camera {camera_id}",
            sw_version=camera.get("firmware"),
            via_device=(DOMAIN, coordinator.entry.entry_id),
        )

    @property
    def _camera(self) -> dict:
        return self.coordinator.data.cameras.get(self._camera_id, {})

    @property
    def available(self) -> bool:
        return super().available and self._camera_id in self.coordinator.data.cameras
