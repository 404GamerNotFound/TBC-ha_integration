"""Makes TBC's recordings available in Home Assistant's media browser."""
from __future__ import annotations

from typing import Any

from homeassistant.components.media_player import MediaClass, MediaType
from homeassistant.components.media_source import (
    BrowseMediaSource,
    MediaSource,
    MediaSourceItem,
    PlayMedia,
    Unresolvable,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .api import TbcApiError
from .const import DOMAIN
from .http import recording_path
from .names import detection_name
from .util import parse_tbc_timestamp

# The most TBC returns at once. Older clips are still available in TBC itself.
MAX_RECORDINGS = 1000


async def async_get_media_source(hass: HomeAssistant) -> MediaSource:
    return TbcMediaSource(hass)


class TbcMediaSource(MediaSource):
    """TBC server / camera / day / clip. Identifier: entry_id/camera_id/day or entry_id/recording/id."""

    name = "TBC Camera Manager"

    def __init__(self, hass: HomeAssistant) -> None:
        super().__init__(DOMAIN)
        self.hass = hass

    def _entry(self, entry_id: str) -> ConfigEntry:
        for entry in self.hass.config_entries.async_loaded_entries(DOMAIN):
            if entry.entry_id == entry_id:
                return entry
        raise Unresolvable("This TBC server is not connected")

    async def async_resolve_media(self, item: MediaSourceItem) -> PlayMedia:
        entry_id, _, rest = item.identifier.partition("/")
        kind, _, recording_id = rest.partition("/")
        if kind != "recording" or not recording_id.isdecimal():
            raise Unresolvable("Not a recording")
        self._entry(entry_id)
        return PlayMedia(recording_path(entry_id, int(recording_id)), "video/mp4")

    async def async_browse_media(self, item: MediaSourceItem) -> BrowseMediaSource:
        entries = self.hass.config_entries.async_loaded_entries(DOMAIN)
        if not item.identifier:
            if len(entries) != 1:
                servers = [_folder(entry.entry_id, entry.title) for entry in entries]
                return _folder(None, self.name, servers)
            return self._browse_server(entries[0], title=self.name)
        entry_id, _, rest = item.identifier.partition("/")
        entry = self._entry(entry_id)
        if not rest:
            return self._browse_server(entry, title=entry.title)
        camera_id, _, day = rest.partition("/")
        if not camera_id.isdecimal():
            raise Unresolvable("Unknown folder")
        return await self._browse_camera(entry, int(camera_id), day)

    def _browse_server(self, entry: ConfigEntry, title: str) -> BrowseMediaSource:
        cameras = entry.runtime_data.coordinator.data.cameras
        folders = [_folder(f"{entry.entry_id}/{camera_id}", camera["name"]) for camera_id, camera in cameras.items()]
        return _folder(entry.entry_id, title, folders)

    async def _browse_camera(self, entry: ConfigEntry, camera_id: int, day: str) -> BrowseMediaSource:
        camera = entry.runtime_data.coordinator.data.cameras.get(camera_id)
        if camera is None:
            raise Unresolvable("This camera no longer exists in TBC")
        try:
            recordings = await entry.runtime_data.client.get_recordings(limit=MAX_RECORDINGS, camera_id=camera_id)
        except TbcApiError as exc:
            raise Unresolvable(str(exc)) from exc
        # TBC stores UTC; the days people look for are local ones.
        by_day: dict[str, list[BrowseMediaSource]] = {}
        for recording in recordings:
            started_at = parse_tbc_timestamp(recording.get("started_at"))
            if recording.get("status") != "ready" or started_at is None:
                continue
            local = dt_util.as_local(started_at)
            by_day.setdefault(local.date().isoformat(), []).append(_clip(entry.entry_id, recording, f"{local:%H:%M:%S}"))
        identifier = f"{entry.entry_id}/{camera_id}"
        if day:
            return _folder(f"{identifier}/{day}", f"{camera['name']} – {day}", by_day.get(day, []))
        return _folder(identifier, camera["name"], [_folder(f"{identifier}/{key}", key) for key in by_day])


def _folder(
    identifier: str | None, title: str, children: list[BrowseMediaSource] | None = None
) -> BrowseMediaSource:
    return BrowseMediaSource(
        domain=DOMAIN,
        identifier=identifier,
        media_class=MediaClass.DIRECTORY,
        media_content_type=MediaType.VIDEO,
        title=title,
        can_play=False,
        can_expand=True,
        children=children,
        children_media_class=MediaClass.DIRECTORY if not children else children[0].media_class,
    )


def _clip(entry_id: str, recording: dict[str, Any], time: str) -> BrowseMediaSource:
    recording_id = int(recording["id"])
    name = detection_name(recording.get("detection_key") or "", recording.get("label"))
    return BrowseMediaSource(
        domain=DOMAIN,
        identifier=f"{entry_id}/recording/{recording_id}",
        media_class=MediaClass.VIDEO,
        media_content_type=MediaType.VIDEO,
        title=f"{time} – {name}",
        can_play=True,
        can_expand=False,
        thumbnail=recording_path(entry_id, recording_id, "snapshot") if recording.get("snapshot_url") else None,
    )
