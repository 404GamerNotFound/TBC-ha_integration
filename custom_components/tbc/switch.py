"""Switch platform for TBC Camera Manager.

Only registered when the configured API token has control (write) access -
see GET /api/v1/status's api_can_control flag. A read-only token simply gets
no switch entities.
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterator
from dataclasses import dataclass
from typing import Any

from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import TbcApiClient
from .coordinator import TbcDataUpdateCoordinator
from .entity import (
    EntityFactory,
    TbcCameraEntity,
    TbcControlEntity,
    TbcHubEntity,
    async_setup_entities,
    describe_controls,
)


@dataclass(frozen=True, kw_only=True)
class TbcSwitchDescription(SwitchEntityDescription):
    """`is_on` gets the camera and its details; None if this TBC version lacks the setting."""

    is_on: Callable[[dict[str, Any], dict[str, Any]], bool | None]
    write: Callable[[TbcApiClient, int, bool], Awaitable[Any]]


SWITCHES = (
    TbcSwitchDescription(
        key="recording",
        translation_key="recording",
        icon="mdi:record-rec",
        is_on=lambda camera, details: camera.get("recording_enabled"),
        write=lambda client, camera_id, on: client.set_camera_recording(camera_id, enabled=on),
    ),
    TbcSwitchDescription(
        key="continuous_recording",
        translation_key="continuous_recording",
        icon="mdi:record-circle",
        is_on=lambda camera, details: camera.get("continuous_recording_enabled"),
        write=lambda client, camera_id, on: client.set_camera_continuous_recording(camera_id, enabled=on),
    ),
    TbcSwitchDescription(
        key="ai_detection",
        translation_key="ai_detection",
        icon="mdi:motion-sensor",
        is_on=lambda camera, details: details.get("detection_settings", {}).get("enabled"),
        write=lambda client, camera_id, on: client.set_camera_detection(camera_id, enabled=on),
    ),
    TbcSwitchDescription(
        key="audio_detection",
        translation_key="audio_detection",
        icon="mdi:ear-hearing",
        is_on=lambda camera, details: details.get("audio_detection_settings", {}).get("enabled"),
        write=lambda client, camera_id, on: client.set_camera_audio_detection(camera_id, enabled=on),
    ),
    TbcSwitchDescription(
        key="recording_snapshot",
        translation_key="recording_snapshot",
        icon="mdi:image-plus",
        entity_category=EntityCategory.CONFIG,
        is_on=lambda camera, details: camera.get("snapshot_enabled"),
        write=lambda client, camera_id, on: client.set_camera_recording(camera_id, snapshot_enabled=on),
    ),
)


def _describe(coordinator: TbcDataUpdateCoordinator) -> Iterator[EntityFactory]:
    data = coordinator.data
    if not data.can_control:
        return
    for camera_id, camera in data.cameras.items():
        for description in SWITCHES:
            if description.is_on(camera, data.details.get(camera_id, {})) is not None:
                yield (
                    f"{camera_id}_{description.key}",
                    lambda camera_id=camera_id, description=description: TbcCameraSwitch(
                        coordinator, camera_id, description
                    ),
                )
    for rule_id in data.automations:
        yield f"automation_{rule_id}", lambda rule_id=rule_id: TbcAutomationSwitch(coordinator, rule_id)
    yield from describe_controls(coordinator, "switch", TbcControlSwitch)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_setup_entities(entry, async_add_entities, _describe)


class TbcCameraSwitch(TbcCameraEntity, SwitchEntity):
    """A camera setting of TBC, on/off."""

    entity_description: TbcSwitchDescription

    def __init__(
        self, coordinator: TbcDataUpdateCoordinator, camera_id: int, description: TbcSwitchDescription
    ) -> None:
        super().__init__(coordinator, camera_id, description.key)
        self.entity_description = description

    @property
    def is_on(self) -> bool | None:
        return self.entity_description.is_on(self._camera, self._details)

    async def _async_set(self, enabled: bool) -> None:
        await self.coordinator.async_command(
            self.entity_description.write(self.coordinator.client, self._camera_id, enabled)
        )

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._async_set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._async_set(False)


class TbcAutomationSwitch(TbcHubEntity, SwitchEntity):
    """Enables or disables one of TBC's own automation rules."""

    _attr_translation_key = "automation"
    _attr_icon = "mdi:robot"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: TbcDataUpdateCoordinator, rule_id: int) -> None:
        super().__init__(coordinator)
        self._rule_id = rule_id
        self._attr_unique_id = f"{coordinator.entry.entry_id}_automation_{rule_id}"
        self._attr_translation_placeholders = {"name": self._rule["name"]}

    @property
    def _rule(self) -> dict[str, Any]:
        return self.coordinator.data.automations.get(self._rule_id, {})

    @property
    def available(self) -> bool:
        return super().available and bool(self._rule)

    @property
    def is_on(self) -> bool | None:
        return self._rule.get("enabled")

    async def _async_set(self, enabled: bool) -> None:
        await self.coordinator.async_command(self.coordinator.client.set_automation_enabled(self._rule_id, enabled))

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._async_set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._async_set(False)


class TbcControlSwitch(TbcControlEntity, SwitchEntity):
    """A switch of the camera itself, such as HDR or a PTZ patrol."""

    @property
    def is_on(self) -> bool | None:
        return self._value

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._async_send(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._async_send(False)
