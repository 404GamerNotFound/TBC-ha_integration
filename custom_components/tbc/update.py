"""Update platform for TBC Camera Manager."""
from __future__ import annotations

from homeassistant.components.update import UpdateEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import TbcDataUpdateCoordinator
from .entity import TbcHubEntity

RELEASES_URL = "https://github.com/404GamerNotFound/TBC-camera-manager/releases"


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities([TbcServerUpdate(entry.runtime_data.coordinator)])


class TbcServerUpdate(TbcHubEntity, UpdateEntity):
    """Shows a new TBC release. Installing it is up to Docker or the Home Assistant app."""

    _attr_translation_key = "server"
    _attr_title = "TBC Camera Manager"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_release_url = RELEASES_URL

    def __init__(self, coordinator: TbcDataUpdateCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.entry.entry_id}_server_update"

    @property
    def installed_version(self) -> str | None:
        return self.coordinator.data.status.get("app_version")

    @property
    def latest_version(self) -> str | None:
        # Unknown until TBC has checked for updates; then the installed version is the latest known.
        status = self.coordinator.data.status
        latest = status.get("latest_version")
        return str(latest).removeprefix("v") if status.get("update_available") and latest else self.installed_version
