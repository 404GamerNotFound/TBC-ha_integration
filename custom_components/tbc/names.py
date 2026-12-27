"""English names, icons, and categories for what TBC reports by key.

TBC's plugins label detections and controls in whatever language their author used, so
known keys are named here and only unknown ones fall back to the reported label.
"""
from __future__ import annotations

import re
from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass
from homeassistant.const import EntityCategory

_DETECTIONS = {
    "motion": "Motion",
    "person": "Person",
    "vehicle": "Vehicle",
    "non_motor_vehicle": "Non-motor vehicle",
    "animal": "Animal",
    "pet": "Pet",
    "dog_cat": "Dog or cat",
    "face": "Face",
    "package": "Package",
    "visitor": "Visitor",
    "cry": "Crying",
    "sound": "Sound",
    "io_input": "I/O input",
    "line_crossing": "Line crossing",
    "presence": "Presence",
    "tamper": "Tampering",
    "sleep": "Sleep",
    "taken_item": "Item taken",
    "forgotten_item": "Item left behind",
    "bark": "Barking",
    "glass_break": "Glass breaking",
    "smoke_alarm": "Smoke alarm",
}
_DETECTION_AFFIXES = (
    (re.compile(r"^(.+)_loitering$"), "{} loitering"),
    (re.compile(r"^linger_(.+)$"), "{} loitering"),
    (re.compile(r"^intrusion_(.+)$"), "{} intrusion"),
    (re.compile(r"^crossline_(.+)$"), "{} crossing line"),
    (re.compile(r"^(.+)_line_in$"), "{} crossing line in"),
    (re.compile(r"^(.+)_line_out$"), "{} crossing line out"),
)
_CHANNEL_KEY = re.compile(r"^ch(\d+):(.+)$")

_DETECTION_CLASSES = {
    "motion": BinarySensorDeviceClass.MOTION,
    "sound": BinarySensorDeviceClass.SOUND,
    "cry": BinarySensorDeviceClass.SOUND,
    "ai_bark": BinarySensorDeviceClass.SOUND,
    "ai_glass_break": BinarySensorDeviceClass.SOUND,
    "ai_smoke_alarm": BinarySensorDeviceClass.SMOKE,
    "tamper": BinarySensorDeviceClass.TAMPER,
    **dict.fromkeys(
        (
            "person", "vehicle", "animal", "pet", "dog_cat", "face", "presence",
            "ai_person", "ai_vehicle", "ai_animal",
        ),
        BinarySensorDeviceClass.OCCUPANCY,
    ),
}  # fmt: skip

_CONTROLS: dict[str, tuple[str, str]] = {
    "floodlight": ("Floodlight", "mdi:light-flood-down"),
    "pir": ("PIR sensor", "mdi:motion-sensor"),
    "reboot": ("Restart", "mdi:restart"),
    "siren": ("Play siren", "mdi:bullhorn"),
    "ptz_up": ("PTZ up", "mdi:pan-up"),
    "ptz_down": ("PTZ down", "mdi:pan-down"),
    "ptz_left": ("PTZ left", "mdi:pan-left"),
    "ptz_right": ("PTZ right", "mdi:pan-right"),
    "ptz_preset": ("PTZ preset", "mdi:crosshairs-gps"),
    "zoom": ("Zoom", "mdi:magnify"),
    "focus": ("Focus", "mdi:image-filter-center-focus"),
    "hdr": ("HDR", "mdi:hdr"),
    "ir_lights": ("IR lights", "mdi:led-on"),
    "daynight": ("Day/night mode", "mdi:theme-light-dark"),
    "daynight_threshold": ("Day/night threshold", "mdi:theme-light-dark"),
    "md_sensitivity": ("Motion sensitivity", "mdi:motion-sensor"),
    "volume": ("System volume", "mdi:volume-high"),
    "volume_speak": ("Two-way audio volume", "mdi:account-voice"),
    "volume_doorbell": ("Doorbell volume", "mdi:bell-ring"),
    "video_codec_main": ("Main stream codec", "mdi:video"),
    "video_codec_sub": ("Substream codec", "mdi:video-outline"),
    "image_bright": ("Brightness", "mdi:brightness-6"),
    "image_contrast": ("Contrast", "mdi:contrast-circle"),
    "image_saturation": ("Saturation", "mdi:palette"),
    "image_hue": ("Hue", "mdi:palette-outline"),
    "image_sharpness": ("Sharpness", "mdi:image-filter-hdr"),
}
_DYNAMIC_ICONS = {
    "ai_sensitivity_": "mdi:target-account",
    "quick_reply_": "mdi:message-reply-text",
    "ptz_patrol_": "mdi:map-marker-path",
}
# Used in daily life or automations; everything else configures the camera.
_PRIMARY_CONTROLS = re.compile(r"^(floodlight|siren|zoom|focus|ptz_.+|quick_reply_.+)$")


def _base_detection_name(key: str) -> str | None:
    if key in _DETECTIONS:
        return _DETECTIONS[key]
    for pattern, template in _DETECTION_AFFIXES:
        if (match := pattern.match(key)) and match.group(1) in _DETECTIONS:
            return template.format(_DETECTIONS[match.group(1)])
    return None


def split_channel(key: str) -> tuple[int | None, str]:
    """"ch2:person" is a detection of the third channel of an NVR."""
    match = _CHANNEL_KEY.match(key)
    return (int(match.group(1)), match.group(2)) if match else (None, key)


def detection_name(key: str, label: str | None = None, channel_names: dict[int, str] | None = None) -> str:
    channel, key = split_channel(key)
    is_local_ai = key.startswith("ai_")
    name = _base_detection_name(key.removeprefix("ai_")) or label or key.replace("_", " ").capitalize()
    if is_local_ai and "(" not in name:
        name = f"{name} (AI)"
    if channel is None:
        return name
    return f"{(channel_names or {}).get(channel) or f'Channel {channel + 1}'} {name}"


def detection_device_class(key: str) -> BinarySensorDeviceClass | None:
    return _DETECTION_CLASSES.get(split_channel(key)[1])


def control_name(control: dict[str, Any]) -> str:
    key = control["key"]
    if key in _CONTROLS:
        return _CONTROLS[key][0]
    if key.startswith("ai_sensitivity_"):
        ai_type = key.removeprefix("ai_sensitivity_")
        return f"{detection_name(ai_type)} sensitivity"
    return control["label"]


def control_icon(key: str) -> str | None:
    if key in _CONTROLS:
        return _CONTROLS[key][1]
    return next((icon for prefix, icon in _DYNAMIC_ICONS.items() if key.startswith(prefix)), None)


def control_category(control: dict[str, Any]) -> EntityCategory | None:
    return None if _PRIMARY_CONTROLS.match(control["key"]) else EntityCategory.CONFIG
