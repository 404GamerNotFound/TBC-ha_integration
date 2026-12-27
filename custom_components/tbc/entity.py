"""Shared base entity classes for TBC platforms."""
from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.device_registry import async_get as async_get_device_registry
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER
from .coordinator import TbcDataUpdateCoordinator
from .names import control_category, control_icon, control_name

CONTROL_SETTLE_SECONDS = 25

# A stable key for the entity, and a function that creates it.
EntityFactory = tuple[str, Callable[[], Entity]]


@callback
def async_setup_entities(
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
    describe: Callable[[TbcDataUpdateCoordinator], Iterator[EntityFactory]],
) -> None:
    """Add all entities `describe` yields now, and new ones as they appear in TBC.

    Cameras, zones, or controls can turn up at any time - controls for example only once
    TBC has reached the camera - and should not need a reload of the integration.
    """
    coordinator: TbcDataUpdateCoordinator = entry.runtime_data.coordinator
    known: set[str] = set()

    @callback
    def add_new() -> None:
        new = {key: create for key, create in describe(coordinator) if key not in known}
        if new:
            known.update(new)
            async_add_entities([create() for create in new.values()])

    add_new()
    entry.async_on_unload(coordinator.async_add_listener(add_new))


def hub_device_info(coordinator: TbcDataUpdateCoordinator) -> DeviceInfo:
    status = coordinator.data.status
    return DeviceInfo(
        identifiers={(DOMAIN, coordinator.entry.entry_id)},
        manufacturer=MANUFACTURER,
        name=status.get("app_name") or "TBC Camera Manager",
        model="TBC Camera Manager",
        sw_version=status.get("app_version"),
        configuration_url=coordinator.client.base_url,
    )


def _via_hub(coordinator: TbcDataUpdateCoordinator) -> DeviceInfo:
    """Link a camera to its TBC server. Newer Home Assistant versions replace via_device by via_device_id."""
    if "via_device_id" not in DeviceInfo.__annotations__:
        return DeviceInfo(via_device=(DOMAIN, coordinator.entry.entry_id))
    # Returns the existing device if there is one already.
    hub = async_get_device_registry(coordinator.hass).async_get_or_create(
        config_entry_id=coordinator.entry.entry_id, **hub_device_info(coordinator)
    )
    return DeviceInfo(via_device_id=hub.id)


class TbcHubEntity(CoordinatorEntity[TbcDataUpdateCoordinator]):
    """Base class for entities describing the TBC server itself."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: TbcDataUpdateCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_device_info = hub_device_info(coordinator)


class TbcCameraEntity(CoordinatorEntity[TbcDataUpdateCoordinator]):
    """Base class for entities tied to a single TBC camera."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: TbcDataUpdateCoordinator, camera_id: int, key: str | None = None) -> None:
        super().__init__(coordinator)
        self._camera_id = camera_id
        if key is not None:
            self._attr_unique_id = f"{coordinator.entry.entry_id}_camera_{camera_id}_{key}"
        camera = coordinator.data.cameras.get(camera_id, {})
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{coordinator.entry.entry_id}_camera_{camera_id}")},
            manufacturer=camera.get("manufacturer") or MANUFACTURER,
            model=camera.get("model") or camera.get("module_label"),
            name=camera.get("name") or f"Camera {camera_id}",
            sw_version=camera.get("firmware"),
            configuration_url=f"{coordinator.client.base_url}/cameras/{camera_id}",
            **_via_hub(coordinator),
        )

    @property
    def _camera(self) -> dict[str, Any]:
        return self.coordinator.data.cameras.get(self._camera_id, {})

    @property
    def _details(self) -> dict[str, Any]:
        return self.coordinator.data.details.get(self._camera_id, {})

    @property
    def available(self) -> bool:
        return super().available and self._camera_id in self.coordinator.data.cameras


class TbcListItemEntity(TbcCameraEntity):
    """An entity for one item of a list in the camera's details, such as a detection."""

    _list_name: str
    _id_field = "key"

    def __init__(
        self, coordinator: TbcDataUpdateCoordinator, camera_id: int, item_id: Any, unique_key: str
    ) -> None:
        super().__init__(coordinator, camera_id, unique_key)
        self._item_id = item_id

    @property
    def _item(self) -> dict[str, Any]:
        for item in self._details.get(self._list_name, []):
            if item[self._id_field] == self._item_id:
                return item
        return {}

    @property
    def available(self) -> bool:
        return super().available and bool(self._item)


class TbcControlEntity(TbcListItemEntity):
    """A control of the camera itself (light, siren, PTZ, image settings, ...)."""

    _list_name = "controls"

    def __init__(self, coordinator: TbcDataUpdateCoordinator, camera_id: int, control: dict[str, Any]) -> None:
        key = control["key"]
        super().__init__(coordinator, camera_id, key, f"control_{key}")
        self._attr_name = control_name(control)
        self._attr_icon = control_icon(key)
        self._attr_entity_category = control_category(control)
        self._sent_value: Any = None
        self._sent_at: float | None = None

    @property
    def _value(self) -> Any:
        """The camera's value. What was last sent wins if the camera does not report one, and
        shortly after a command, until TBC has read the new value back from the camera."""
        value = self._item.get("value")
        just_sent = self._sent_at is not None and time.monotonic() - self._sent_at < CONTROL_SETTLE_SECONDS
        return self._sent_value if value is None or just_sent else value

    @property
    def assumed_state(self) -> bool:
        return self._item.get("value") is None

    async def _async_send(self, value: Any = None) -> None:
        await self.coordinator.async_command(
            self.coordinator.client.send_control(self._camera_id, self._item_id, value), refresh=False
        )
        self._sent_value = value
        self._sent_at = time.monotonic()
        self.async_write_ha_state()


def describe_controls(
    coordinator: TbcDataUpdateCoordinator, kind: str, entity_class: type[TbcControlEntity]
) -> Iterator[EntityFactory]:
    if not coordinator.data.can_control:
        return
    for camera_id, details in coordinator.data.details.items():
        for control in details.get("controls", []):
            if control["type"] == kind:
                yield (
                    f"{camera_id}_control_{control['key']}",
                    lambda camera_id=camera_id, control=control: entity_class(coordinator, camera_id, control),
                )
