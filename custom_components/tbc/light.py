"""Light platform for TBC Camera Manager: camera floodlights."""
from __future__ import annotations

from typing import Any

from homeassistant.components.light import ColorMode, LightEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import TbcControlEntity, async_setup_entities, describe_controls


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_setup_entities(
        entry, async_add_entities, lambda coordinator: describe_controls(coordinator, "light", TbcControlLight)
    )


class TbcControlLight(TbcControlEntity, LightEntity):
    """A camera's floodlight."""

    _attr_color_mode = ColorMode.ONOFF
    _attr_supported_color_modes = {ColorMode.ONOFF}  # noqa: RUF012

    @property
    def is_on(self) -> bool | None:
        return self._value

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._async_send(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._async_send(False)
