"""Select platform for TBC Camera Manager: camera modes, codecs, and PTZ presets."""
from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import TbcControlEntity, async_setup_entities, describe_controls


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_setup_entities(
        entry, async_add_entities, lambda coordinator: describe_controls(coordinator, "select", TbcControlSelect)
    )


class TbcControlSelect(TbcControlEntity, SelectEntity):
    """One of several modes of the camera."""

    @property
    def options(self) -> list[str]:
        return self._item.get("options", [])

    @property
    def current_option(self) -> str | None:
        return self._value if self._value in self.options else None

    async def async_select_option(self, option: str) -> None:
        await self._async_send(option)
