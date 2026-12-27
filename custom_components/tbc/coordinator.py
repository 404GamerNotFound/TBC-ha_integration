"""Data update coordinator: polls the TBC REST API and listens for events in between."""
from __future__ import annotations

import asyncio
import logging
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.debounce import Debouncer
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import TbcApiClient, TbcApiError, TbcAuthError, TbcNotFoundError
from .const import DOMAIN, EVENT_WAIT_SECONDS, RECORDINGS_LOOKBACK_LIMIT

LOGGER = logging.getLogger(__name__)

EVENT_RETRY_SECONDS = 15
EVENT_UNSUPPORTED_RETRY_SECONDS = 600

EventListener = Callable[[dict[str, Any]], None]


@dataclass
class TbcData:
    """One poll cycle's worth of TBC state."""

    status: dict[str, Any]
    cameras: dict[int, dict[str, Any]]
    last_recording_by_camera: dict[int, dict[str, Any]]
    storage: list[dict[str, Any]]
    health: dict[str, Any]
    # Per-camera part of /api/v1/overview. TBC before 0.14 has no overview; it then only
    # holds "detections" and "detection_settings", and entities for the rest don't appear.
    details: dict[int, dict[str, Any]]
    birdseye: dict[str, Any] = field(default_factory=dict)
    automations: dict[int, dict[str, Any]] = field(default_factory=dict)
    storage_usage: dict[str, int] | None = None
    event_cursor: str | None = None

    @property
    def can_control(self) -> bool:
        return bool(self.status.get("api_can_control"))


class TbcDataUpdateCoordinator(DataUpdateCoordinator[TbcData]):
    """Polls TBC once per update_interval and fans the result out to entities."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: TbcApiClient,
        update_interval: timedelta,
    ) -> None:
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=update_interval,
            request_refresh_debouncer=Debouncer(hass, LOGGER, cooldown=2, immediate=True),
        )
        self.client = client
        self.entry = entry
        self._event_listeners: dict[int, list[EventListener]] = {}
        self._boot_id: str | None = None
        self._recent_detection_events: deque[dict[str, Any]] = deque(maxlen=200)

    # --- Polling ------------------------------------------------------------

    async def _async_update_data(self) -> TbcData:
        try:
            status, cameras, recordings, storage, health = await asyncio.gather(
                self.client.get_status(),
                self.client.get_cameras(),
                self.client.get_recordings(limit=RECORDINGS_LOOKBACK_LIMIT),
                self.client.get_storage(),
                self.client.get_health(),
            )
            try:
                overview = await self.client.get_overview()
            except TbcNotFoundError:
                overview = await self._async_legacy_overview(cameras)
        except TbcAuthError as exc:
            raise ConfigEntryAuthFailed(str(exc)) from exc
        except TbcApiError as exc:
            raise UpdateFailed(str(exc)) from exc

        # /api/v1/recordings is ordered newest-first, so the first entry seen
        # per camera_id is that camera's most recent recording.
        last_recording: dict[int, dict[str, Any]] = {}
        for recording in recordings:
            last_recording.setdefault(int(recording["camera_id"]), recording)

        data = TbcData(
            status=status,
            cameras={int(camera["id"]): camera for camera in cameras},
            last_recording_by_camera=last_recording,
            storage=storage,
            health=health,
            details={int(details["id"]): details for details in overview["cameras"]},
            birdseye=overview.get("birdseye") or {},
            automations={int(rule["id"]): rule for rule in overview.get("automations", [])},
            storage_usage=overview.get("storage_usage_bytes"),
            event_cursor=overview.get("event_cursor"),
        )
        self._reapply_newer_events(data)
        return data

    async def _async_legacy_overview(self, cameras: list[dict[str, Any]]) -> dict[str, Any]:
        """The parts of the overview that TBC before 0.14 offers one camera at a time."""

        async def details(camera_id: int) -> dict[str, Any]:
            settings, detections = await asyncio.gather(
                self.client.get_camera_detection_settings(camera_id),
                self.client.get_camera_detections(camera_id),
            )
            return {
                "id": camera_id,
                "detection_settings": settings,
                "detections": [{**row, "key": row["detection_key"]} for row in detections],
            }

        return {"cameras": await asyncio.gather(*(details(int(camera["id"])) for camera in cameras))}

    # --- Events ---------------------------------------------------------------

    async def async_listen_for_events(self) -> None:
        """Long-poll TBC's event feed until cancelled. Polling continues independently."""
        cursor = self.data.event_cursor
        while True:
            if cursor is None:
                # TBC before 0.14, until it gets updated.
                await asyncio.sleep(EVENT_UNSUPPORTED_RETRY_SECONDS)
                cursor = self.data.event_cursor
                continue
            try:
                result = await self.client.get_events(cursor, wait=EVENT_WAIT_SECONDS)
            except TbcApiError as exc:
                LOGGER.debug("Event feed interrupted: %s", exc)
                await asyncio.sleep(EVENT_RETRY_SECONDS)
                continue
            cursor = result["cursor"]
            if result["reset"]:
                await self.async_request_refresh()
                continue
            if result["events"]:
                await self._async_handle_events(result["events"])

    async def _async_handle_events(self, events: list[dict[str, Any]]) -> None:
        detections_changed = False
        needs_refresh = False
        for event in events:
            if _is_detection(event):
                self._recent_detection_events.append(event)
                needs_refresh |= not _apply_detection(self.data, event)
                detections_changed = True
            else:
                needs_refresh = True
            for listener in list(self._event_listeners.get(int(event["camera_id"]), [])):
                listener(event)
        if detections_changed:
            self.async_update_listeners()
        if needs_refresh:
            await self.async_request_refresh()

    def _reapply_newer_events(self, data: TbcData) -> None:
        """An event can overtake a poll that is already under way; keep the newer state."""
        if not data.event_cursor:
            return
        boot_id, _, sequence = data.event_cursor.partition("-")
        if boot_id != self._boot_id:
            self._recent_detection_events.clear()
        self._boot_id = boot_id
        for event in self._recent_detection_events:
            if event["id"] > int(sequence):
                _apply_detection(data, event)

    @callback
    def async_add_event_listener(self, camera_id: int, listener: EventListener) -> CALLBACK_TYPE:
        listeners = self._event_listeners.setdefault(camera_id, [])
        listeners.append(listener)

        @callback
        def remove() -> None:
            listeners.remove(listener)

        return remove

    # --- Commands ---------------------------------------------------------------

    async def async_command[T](self, request: Awaitable[T], *, refresh: bool = True) -> T:
        """Run a write request; failures are shown to the user in Home Assistant."""
        try:
            return await request
        except TbcApiError as exc:
            raise HomeAssistantError(str(exc)) from exc
        finally:
            if refresh:
                await self.async_request_refresh()


def _is_detection(event: dict[str, Any]) -> bool:
    return event["type"] in ("detection_started", "detection_ended")


def _apply_detection(data: TbcData, event: dict[str, Any]) -> bool:
    """Returns False if the detection is not known yet."""
    for detection in data.details.get(int(event["camera_id"]), {}).get("detections", []):
        if detection["key"] == event["detection_key"]:
            detection["active"] = event["type"] == "detection_started"
            return True
    return False
