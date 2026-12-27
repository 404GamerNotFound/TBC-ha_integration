"""Number platform for TBC Camera Manager.

Only registered when the configured API token has control (write) access.
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterator
from dataclasses import dataclass
from typing import Any

from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberEntityDescription, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import TbcApiClient
from .coordinator import TbcDataUpdateCoordinator
from .entity import EntityFactory, TbcCameraEntity, TbcControlEntity, async_setup_entities, describe_controls


@dataclass(frozen=True, kw_only=True)
class TbcNumberDescription(NumberEntityDescription):
    """Where the value is in the camera's details, and how it is written."""

    section: str
    field: str
    write: Callable[[TbcApiClient, int, float], Awaitable[Any]]


def _recording_seconds(field: str, minimum: int, maximum: int, icon: str) -> TbcNumberDescription:
    return TbcNumberDescription(
        key=f"recording_{field}",
        translation_key=f"recording_{field}",
        icon=icon,
        section="recording_settings",
        field=field,
        native_min_value=minimum,
        native_max_value=maximum,
        native_step=1,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        device_class=NumberDeviceClass.DURATION,
        mode=NumberMode.BOX,
        entity_category=EntityCategory.CONFIG,
        write=lambda client, camera_id, value: client.set_camera_recording(camera_id, **{field: int(value)}),
    )


NUMBERS = (
    TbcNumberDescription(
        key="detection_confidence",
        translation_key="detection_confidence",
        icon="mdi:target-account",
        section="detection_settings",
        field="confidence_threshold",
        native_min_value=0.05,
        native_max_value=1.0,
        native_step=0.05,
        mode=NumberMode.SLIDER,
        write=lambda client, camera_id, value: client.set_camera_detection(camera_id, confidence_threshold=value),
    ),
    TbcNumberDescription(
        key="detection_fps",
        translation_key="detection_fps",
        icon="mdi:speedometer",
        section="detection_settings",
        field="sample_fps",
        native_min_value=0.2,
        native_max_value=10,
        native_step=0.1,
        native_unit_of_measurement="fps",
        mode=NumberMode.BOX,
        entity_category=EntityCategory.CONFIG,
        write=lambda client, camera_id, value: client.set_camera_detection(camera_id, sample_fps=value),
    ),
    TbcNumberDescription(
        key="audio_confidence",
        translation_key="audio_confidence",
        icon="mdi:ear-hearing",
        section="audio_detection_settings",
        field="confidence_threshold",
        native_min_value=0.05,
        native_max_value=1.0,
        native_step=0.05,
        mode=NumberMode.SLIDER,
        entity_category=EntityCategory.CONFIG,
        write=lambda client, camera_id, value: client.set_camera_audio_detection(
            camera_id, confidence_threshold=value
        ),
    ),
    _recording_seconds("duration_seconds", 5, 3600, "mdi:timer-outline"),
    _recording_seconds("pre_seconds", 0, 120, "mdi:rewind"),
    _recording_seconds("post_seconds", 0, 600, "mdi:fast-forward"),
    _recording_seconds("cooldown_seconds", 0, 86400, "mdi:timer-sand"),
)


def _describe(coordinator: TbcDataUpdateCoordinator) -> Iterator[EntityFactory]:
    if not coordinator.data.can_control:
        return
    for camera_id, details in coordinator.data.details.items():
        for description in NUMBERS:
            if description.section in details:
                yield (
                    f"{camera_id}_{description.key}",
                    lambda camera_id=camera_id, description=description: TbcCameraNumber(
                        coordinator, camera_id, description
                    ),
                )
    yield from describe_controls(coordinator, "number", TbcControlNumber)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_setup_entities(entry, async_add_entities, _describe)


class TbcCameraNumber(TbcCameraEntity, NumberEntity):
    """A numeric camera setting of TBC."""

    entity_description: TbcNumberDescription

    def __init__(
        self, coordinator: TbcDataUpdateCoordinator, camera_id: int, description: TbcNumberDescription
    ) -> None:
        super().__init__(coordinator, camera_id, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> float | None:
        return self._details.get(self.entity_description.section, {}).get(self.entity_description.field)

    async def async_set_native_value(self, value: float) -> None:
        await self.coordinator.async_command(
            self.entity_description.write(self.coordinator.client, self._camera_id, value)
        )


class TbcControlNumber(TbcControlEntity, NumberEntity):
    """A numeric setting of the camera itself, such as volume or zoom."""

    _attr_native_step = 1

    @property
    def native_min_value(self) -> float:
        return self._item.get("min", 0)

    @property
    def native_max_value(self) -> float:
        return self._item.get("max", 100)

    @property
    def native_value(self) -> float | None:
        return self._value

    async def async_set_native_value(self, value: float) -> None:
        await self._async_send(int(value))
