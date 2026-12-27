"""Sets up the whole integration against a fake TBC and checks what arrives in Home Assistant."""
import asyncio
import copy
from unittest.mock import patch

import pytest
from homeassistant.components import media_source
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.tbc.api import TbcApiError, TbcNotFoundError
from custom_components.tbc.const import DOMAIN
from custom_components.tbc.names import detection_name

HOST = "http://tbc.local:8732"
RECORDING = {
    "id": 7, "camera_id": 1, "detection_key": "ai_person", "label": "Person (lokale KI)", "status": "ready",
    "started_at": "2026-05-01T10:00:00", "snapshot_url": "/api/v1/recordings/7/snapshot",
}  # fmt: skip


def _channel(channel_id, index, name):
    return {"id": channel_id, "index": index, "name": name, "enabled": True, "has_stream": True}


def _detection(key, active=False, supported=True):
    return {"key": key, "detection_key": key, "label": "Etikett", "supported": supported, "active": active, "source": "x"}


def _control(key, kind, value=None, **extra):
    return {"key": key, "type": kind, "label": "Beschriftung", "value": value, **extra}


RESPONSES = {
    "/status": {
        "app_name": "TBC", "app_version": "0.14.0", "update_available": True, "latest_version": "v0.15.0",
        "camera_count": 1, "api_can_control": True,
    },
    "/cameras": {
        "cameras": [
            {
                "id": 1, "name": "Yard", "capabilities": ["live", "control"], "status": "ok", "recording_enabled": True,
                "continuous_recording_enabled": False, "snapshot_enabled": True, "active_count": 0,
            }
        ]
    },
    "/recordings": {"recordings": [RECORDING]},
    "/recordings/7": RECORDING,
    "/storage": {"storage_targets": [{"id": 1, "name": "NAS", "kind": "local"}]},
    "/health": {
        "system_usage": {"cpu_percent": 12.5, "memory_percent": 40},
        "items": [
            {"component_type": "mqtt", "component_id": "1", "status": "ok", "message": "connected"},
            {"component_type": "storage", "component_id": "1", "status": "error", "message": "full"},
        ],
    },
    "/overview": {
        "event_cursor": "boot-5",
        "storage_usage_bytes": {"1": 5_000_000_000},
        "birdseye": {"enabled": True},
        "automations": [{"id": 3, "name": "Night", "enabled": True}],
        "cameras": [
            {
                "id": 1,
                "detections": [
                    _detection("motion"), _detection("ch1:ai_person"), _detection("face", supported=False),
                ],
                "detection_settings": {"enabled": True, "confidence_threshold": 0.5, "sample_fps": 1.0},
                "audio_detection_settings": {"enabled": False, "confidence_threshold": 0.4},
                "recording_settings": {
                    "duration_seconds": 30, "pre_seconds": 5, "post_seconds": 10, "cooldown_seconds": 90,
                },
                "recording_now": False, "recordings_today": 4, "recordings_size_bytes": 2_000_000_000,
                "channels": [_channel(11, 0, "Gate"), _channel(12, 1, "Shed")],
                "zones": [{"id": 9, "name": "Door", "mode": "line", "crossing_in": 3, "crossing_out": 1}],
                "ptz": True,
                "controls": [
                    _control("floodlight", "light", False), _control("hdr", "switch"),
                    _control("volume", "number", 40, min=0, max=100),
                    _control("ptz_preset", "select", options=["Home", "Gate"]), _control("siren", "button"),
                    _control("ai_sensitivity_vehicle", "number", 10, min=0, max=100),
                ],
                "sensors": [{"key": "battery", "value": 80, "unit": "%"}],
                "last_recognition": {
                    "plate": {
                        "id": 2, "label": "B-TC 1", "known": True, "confidence": 0.9, "recording_id": 7,
                        "created_at": "2026-05-01 10:00:05", "snapshot_url": "/api/v1/recognition-events/2/snapshot",
                    }
                },
            }
        ],
    },
    "/cameras/1/detections": {"detections": [_detection("motion", active=True)]},
    "/cameras/1/detection-settings": {"enabled": True, "confidence_threshold": 0.5},
}  # fmt: skip


class FakeTbc:
    """Answers TbcApiClient._request."""

    def __init__(self):
        self.responses = copy.deepcopy(RESPONSES)
        self.posts = []
        self.events = asyncio.Queue()
        self.error = None

    async def request(self, method, path, **kwargs):
        path = path.removeprefix("/api/v1")
        if method == "POST":
            if self.error:
                raise self.error
            self.posts.append((path, kwargs.get("json")))
            return {"recording_id": 42}
        if path == "/events":
            return await self.events.get()
        if path.endswith("/snapshot"):
            return b"jpeg:" + path.encode()
        if path not in self.responses:
            raise TbcNotFoundError(path)
        return copy.deepcopy(self.responses[path])

    def send(self, *events, reset=False):
        self.events.put_nowait({"cursor": "boot-9", "reset": reset, "events": list(events)})


@pytest.fixture
async def tbc(hass):
    fake = FakeTbc()
    with patch("custom_components.tbc.api.TbcApiClient._request", side_effect=fake.request):
        yield fake


async def _setup(hass):
    entry = MockConfigEntry(domain=DOMAIN, title="TBC", data={"host": HOST, "api_token": "tbc_x", "verify_ssl": True})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _settle(hass):
    for _ in range(5):
        await asyncio.sleep(0)
    await hass.async_block_till_done()


async def test_all_entities_with_their_states(hass, tbc):
    entry = await _setup(hass)
    expected = {
        "camera.yard": "streaming",
        "camera.yard_gate": "streaming",
        "camera.yard_shed": "streaming",
        "camera.tbc_birdseye": "streaming",
        "binary_sensor.yard_motion": "off",
        "binary_sensor.yard_shed_person_ai": "off",
        "binary_sensor.yard_online": "on",
        "binary_sensor.yard_clip_recording": "off",
        "binary_sensor.tbc_problem": "on",
        "binary_sensor.tbc_mqtt_connected": "on",
        "binary_sensor.tbc_update_available": "on",
        "sensor.tbc_cpu_usage": "12.5",
        "sensor.tbc_memory_usage": "40",
        "sensor.tbc_storage_used_nas": "5.0",
        "sensor.yard_recordings_today": "4",
        "sensor.yard_recordings_size": "2.0",
        "sensor.yard_last_license_plate": "B-TC 1",
        "sensor.yard_door_in": "3",
        "sensor.yard_door_out": "1",
        "sensor.yard_battery": "80",
        "switch.yard_recording": "on",
        "switch.yard_audio_detection": "off",
        "switch.yard_hdr": "unknown",
        "switch.tbc_automation_night": "on",
        "number.yard_recording_cooldown": "90",
        "number.yard_system_volume": "40",
        "number.yard_vehicle_sensitivity": "10",
        "light.yard_floodlight": "off",
        "select.yard_ptz_preset": "unknown",
        "button.yard_play_siren": "unknown",
        "button.yard_record_clip": "unknown",
        "button.yard_reset_door_counters": "unknown",
        "event.yard_activity": "unknown",
        "update.tbc_server": "on",
    }
    assert {entity_id: getattr(hass.states.get(entity_id), "state", None) for entity_id in expected} == expected
    assert hass.states.get("image.yard_last_recording") and hass.states.get("image.yard_last_license_plate")
    assert hass.states.get("binary_sensor.yard_face") is None  # not supported by the camera
    devices = {device.name: device for device in dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)}
    assert devices["Yard"].via_device_id == devices["TBC"].id
    # Nothing in the plugin author's language may leak into the English integration.
    names = [state.name for state in hass.states.async_all()]
    assert not [name for name in names if "Etikett" in name or "Beschriftung" in name]


async def test_events_switch_detections_at_once_and_reach_the_event_entity(hass, tbc):
    entry = await _setup(hass)
    event = {"id": 6, "type": "detection_started", "camera_id": 1, "detection_key": "motion", "source": "onvif"}
    tbc.send(event)
    await _settle(hass)
    assert hass.states.get("binary_sensor.yard_motion").state == "on"
    activity = hass.states.get("event.yard_activity")
    assert (activity.attributes["event_type"], activity.attributes["detection_key"]) == ("detection_started", "motion")

    # A poll that TBC answered before the event must not switch it back, a later one may.
    await entry.runtime_data.coordinator.async_refresh()
    assert hass.states.get("binary_sensor.yard_motion").state == "on"
    tbc.responses["/overview"]["event_cursor"] = "boot-8"
    await entry.runtime_data.coordinator.async_refresh()
    assert hass.states.get("binary_sensor.yard_motion").state == "off"


async def test_commands_reach_tbc(hass, tbc):
    await _setup(hass)

    async def call(domain, service, entity_id, **data):
        await hass.services.async_call(domain, service, {"entity_id": entity_id, **data}, blocking=True)
        return tbc.posts[-1]

    assert await call("light", "turn_on", "light.yard_floodlight") == ("/cameras/1/controls/floodlight", {"value": True})
    assert hass.states.get("light.yard_floodlight").state == "on"  # before TBC has read it back
    assert await call("switch", "turn_on", "switch.yard_hdr") == ("/cameras/1/controls/hdr", {"value": True})
    assert await call("number", "set_value", "number.yard_system_volume", value=55) == (
        "/cameras/1/controls/volume", {"value": 55},
    )  # fmt: skip
    assert await call("select", "select_option", "select.yard_ptz_preset", option="Gate") == (
        "/cameras/1/controls/ptz_preset", {"value": "Gate"},
    )  # fmt: skip
    assert (await call("button", "press", "button.yard_play_siren"))[0] == "/cameras/1/controls/siren"
    assert (await call("button", "press", "button.yard_reset_door_counters"))[0] == "/cameras/1/zones/9/reset"
    assert await call("switch", "turn_off", "switch.tbc_automation_night") == ("/automations/3", {"enabled": False})
    assert await call("number", "set_value", "number.yard_recording_cooldown", value=60) == (
        "/cameras/1/recording", {"cooldown_seconds": 60},
    )  # fmt: skip
    assert await call(DOMAIN, "ptz", "camera.yard_shed", move="up_left", speed=20) == (
        "/cameras/1/ptz", {"command": "LeftUp", "speed": 20, "channel": 1},
    )  # fmt: skip
    assert await call(DOMAIN, "set_recording_lock", "camera.yard", recording_id=7, locked=True) == (
        "/recordings/7/lock", {"locked": True},
    )  # fmt: skip
    with pytest.raises(ServiceValidationError):
        await call(DOMAIN, "ptz", "camera.tbc_birdseye", move="up")
    tbc.error = TbcApiError("camera did not respond")
    with pytest.raises(HomeAssistantError, match="did not respond"):
        await call("light", "turn_off", "light.yard_floodlight")


async def test_actions_with_response(hass, tbc):
    entry = await _setup(hass)

    async def call(service, **data):
        data = {"entity_id": "camera.yard", **data}
        result = await hass.services.async_call(DOMAIN, service, data, blocking=True, return_response=True)
        return result["camera.yard"]

    assert await call("start_recording", duration=10) == {"recording_id": 42}
    assert tbc.posts[-1] == ("/cameras/1/record", {"duration_seconds": 10})
    recording = (await call("get_recordings", date_from="2026-05-01"))["recordings"][0]
    assert recording["media_content_id"] == f"media-source://tbc/{entry.entry_id}/recording/7"


async def test_media_browser(hass, tbc):
    assert await async_setup_component(hass, "media_source", {})
    entry = await _setup(hass)
    root = f"media-source://tbc/{entry.entry_id}"
    server = await media_source.async_browse_media(hass, "media-source://tbc")
    assert [child.title for child in server.children] == ["Yard"]
    camera = await media_source.async_browse_media(hass, server.children[0].media_content_id)
    day = await media_source.async_browse_media(hass, camera.children[0].media_content_id)
    clip = day.children[0]
    assert clip.title.endswith("Person (AI)") and clip.media_content_id == f"{root}/recording/7"
    media = await media_source.async_resolve_media(hass, clip.media_content_id, None)
    assert (media.url, media.mime_type) == (f"/api/tbc/{entry.entry_id}/recordings/7/media", "video/mp4")
    for invalid in ("99", "recording/x", "x/y"):
        with pytest.raises(HomeAssistantError):
            await media_source.async_resolve_media(hass, f"{root}/{invalid}", None)


async def test_older_tbc_without_overview_still_works(hass, tbc):
    del tbc.responses["/overview"]
    await _setup(hass)
    assert hass.states.get("binary_sensor.yard_motion").state == "on"
    assert hass.states.get("switch.yard_ai_detection").state == "on"
    assert hass.states.get("camera.yard").state == "streaming"
    for missing in ("event.yard_activity", "switch.yard_audio_detection", "button.yard_record_clip"):
        assert hass.states.get(missing) is None


async def test_read_only_token_gets_no_controls(hass, tbc):
    tbc.responses["/status"]["api_can_control"] = False
    await _setup(hass)
    domains = {entry.domain for entry in er.async_get(hass).entities.values()}
    assert domains == {"camera", "sensor", "binary_sensor", "event", "image", "update"}


async def test_new_cameras_appear_and_removed_ones_can_be_deleted(hass, tbc):
    entry = await _setup(hass)
    camera = {**tbc.responses["/cameras"]["cameras"][0], "id": 2, "name": "Garage"}
    tbc.responses["/cameras"]["cameras"] = [camera]
    tbc.responses["/overview"]["cameras"][0]["id"] = 2
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get("camera.garage").state == "streaming"
    assert hass.states.get("camera.yard").state == "unavailable"

    from custom_components.tbc import async_remove_config_entry_device

    devices = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    removable = {
        device.name: await async_remove_config_entry_device(hass, entry, device) for device in devices
    }
    assert removable == {"TBC": False, "Yard": True, "Garage": False}


@pytest.mark.parametrize(
    ("key", "label", "expected"),
    [
        ("person", "Mensch", "Person"),
        ("ai_vehicle_line_in", None, "Vehicle crossing line in (AI)"),
        ("linger_dog_cat", None, "Dog or cat loitering"),
        ("ch0:motion", None, "Channel 1 Motion"),
        ("manual", "Manual recording", "Manual recording"),
        ("some_new_thing", None, "Some new thing"),
    ],
)
def test_detection_names(key, label, expected):
    assert detection_name(key, label) == expected
