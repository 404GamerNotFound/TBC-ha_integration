# TBC Home Assistant Integration

A [Home Assistant](https://www.home-assistant.io/) custom integration for
**[TBC Camera Manager](https://github.com/404GamerNotFound/TBC-camera-manager)** - the
self-hosted ONVIF/RTSP camera manager with AI detection, recording, and cloud accounts.

It connects to TBC's own REST API (`/api/v1/...`) over the network using a token you create in
TBC, and surfaces cameras, live streams, recent motion, health/storage status, and (optionally)
camera settings as native Home Assistant entities.

> This integration is complementary to TBC's built-in **MQTT / Home Assistant discovery**
> feature (`Admin → Settings → MQTT`), which publishes instant per-detection motion
> `binary_sensor`s and PTZ/light/siren controls the moment they happen. This integration instead
> covers what MQTT discovery doesn't: camera/stream entities, last-motion history, health and
> storage status, and reading/adjusting camera settings from Home Assistant. Use either, or
> both together - they don't conflict.

## Features

- **Camera entities** - one per TBC camera, with a still-image preview and, for cameras with
  live capability, a live HLS stream playable directly in the Home Assistant frontend.
- **Last-motion sensors** - timestamp of each camera's most recent recording, with the event
  label, detection type, and a snapshot link as attributes.
- **Camera status sensors** - each camera's last connectivity probe result.
- **Storage sensors** - health status of each configured TBC storage destination.
- **Update-available binary sensor** - whether a newer TBC release exists.
- **Settings switches and a number entity** *(only with a control-scoped token, see below)* -
  toggle event recording, continuous recording, and AI detection per camera, and adjust the AI
  detection confidence threshold, all from Home Assistant.

## Requirements

- A running TBC Camera Manager instance ([setup instructions](https://github.com/404GamerNotFound/TBC-camera-manager#quick-start)), reachable from Home Assistant over the network.
- TBC's API enabled under `Admin → API access`, and an API token created there for this
  integration. Check **Allow control (write access)** on that token if you want the settings
  switches/number entity - leave it unchecked for a read-only integration.
- Home Assistant 2025.1 or newer.

## Installation

### Via HACS (recommended)

1. In HACS, go to **Integrations → ⋮ → Custom repositories**.
2. Add `https://github.com/404GamerNotFound/TBC-ha_integration` as an **Integration**.
3. Search for "TBC Camera Manager" in HACS and install it.
4. Restart Home Assistant.

### Manual

1. Copy `custom_components/tbc` from this repository into your Home Assistant config directory,
   at `config/custom_components/tbc`.
2. Restart Home Assistant.

## Configuration

1. In Home Assistant, go to **Settings → Devices & services → Add integration**, and search for
   "TBC Camera Manager".
2. Enter:
   - **Host** - TBC's address, e.g. `http://tbc.local:8732` or `https://tbc.example.com` (a
     missing `http://`/`https://` is added automatically).
   - **API token** - the token you created under `Admin → API access` in TBC.
   - **Verify SSL certificate** - leave enabled unless TBC uses a self-signed certificate.
3. Submit. The integration validates the connection against `GET /api/v1/status` before creating
   the entry.

If the token is later revoked in TBC, Home Assistant will prompt you to reauthenticate with a
new one rather than silently failing.

### Options

Open the integration's **Configure** button to change the polling interval (default 30 seconds,
minimum 10).

## Entities

| Entity | Platform | Notes |
|---|---|---|
| `camera.<name>` | `camera` | Still image always available; live stream only for cameras with live capability |
| `sensor.<name>_last_motion` | `sensor` | Timestamp device class; attributes: event label, detection key, recording ID, snapshot URL |
| `sensor.<name>_status` | `sensor` | Camera's last connectivity probe status |
| `sensor.<name>_active_detections` | `sensor` | How many of the camera's detection types are currently active; attributes: configured/supported counts |
| `switch.<name>_recording` † | `switch` | Event-triggered recording on/off |
| `switch.<name>_continuous_recording` † | `switch` | 24/7 recording on/off |
| `switch.<name>_ai_detection` † | `switch` | Local AI detection on/off |
| `number.<name>_detection_confidence` † | `number` | AI detection confidence threshold (0.05-1.0) |
| `sensor.camera_count` | `sensor` | Number of cameras configured in TBC |
| `sensor.storage_<name>` | `sensor` | Health status message for a configured storage destination |
| `sensor.cpu_usage` | `sensor` | TBC host's CPU utilization; attributes: core count, load average |
| `sensor.memory_usage` | `sensor` | TBC host's memory utilization; attributes: used/total |
| `binary_sensor.update_available` | `binary_sensor` | Whether a newer TBC release is available |
| `binary_sensor.mqtt_connected` | `binary_sensor` | Whether TBC's own MQTT broker connection is healthy (only if MQTT is configured in TBC) |

† Only created when the configured API token has control (write) access. Re-add or reload the
integration entry after changing a token's scope in TBC.

## Live streaming notes

The live stream URL is served by TBC itself (reusing the same HLS pipeline as TBC's own web UI
live view) and is authenticated with your API token embedded in the URL, since Home Assistant's
video pipeline fetches it directly and can't attach a custom header per request. Keep Home
Assistant and TBC on a trusted network - anyone with that URL can view the stream for as long as
the token is valid. See [TBC's API docs](https://github.com/404GamerNotFound/TBC-camera-manager/blob/main/docs/api.md)
for details.

## Development

```bash
pip install -r requirements-test.txt
pytest tests -q
```

## License

MIT, see [LICENSE](LICENSE). Not affiliated with or endorsed by Home Assistant / Nabu Casa.
