# TBC Home Assistant Integration

[![Stars](https://img.shields.io/github/stars/404GamerNotFound/TBC-ha_integration?style=for-the-badge&logo=github&logoColor=white&label=Stars&color=blue)](https://github.com/404GamerNotFound/TBC-ha_integration/stargazers)
[![Sponsors](https://img.shields.io/github/sponsors/404GamerNotFound?style=for-the-badge&logo=github&logoColor=white&label=Sponsors&color=blue)](https://github.com/sponsors/404GamerNotFound)
[![PayPal](https://img.shields.io/badge/PayPal-ME-blue?style=for-the-badge&logo=paypal&logoColor=white)](https://www.paypal.com/paypalme/TonyBrueser)
[![Revolut](https://img.shields.io/badge/Revolut-ME-blue?style=for-the-badge&logo=revolut&logoColor=white)](https://revolut.me/tony1995)

A [Home Assistant](https://www.home-assistant.io/) custom integration for
**[TBC Camera Manager](https://github.com/404GamerNotFound/TBC-camera-manager)** - the
self-hosted ONVIF/RTSP camera manager with AI detection, recording, and cloud accounts.

It connects to TBC's own REST API (`/api/v1/...`) over the network using a token you create in
TBC, and brings cameras, detections, recordings, camera controls, and settings into Home Assistant.

## Features

- **Cameras** - live stream and preview image of every camera, of every channel of an NVR, and of
  the Birdseye mosaic.
- **Detections in real time** - a binary sensor for each detection a camera or TBC's local AI
  supports: motion, person, vehicle, animal, package, doorbell visitor, glass breaking, and more.
- **Activity events** - an event entity per camera that fires when a detection starts or ends, a
  clip is recorded, or a face or license plate is recognized.
- **Recordings in the media browser** - browse and play clips by camera and day, also from outside
  your network, because Home Assistant passes them through.
- **Faces and license plates** - the last recognized one per camera, with its image.
- **Camera controls** - PTZ, presets, patrols, zoom, focus, floodlight, siren, IR lights, HDR,
  day/night mode, volume, image settings, sensitivity, quick replies, and restart, as far as the
  camera supports them.
- **Settings** - event and continuous recording, AI and audio detection, thresholds, clip lengths,
  and TBC's automation rules.
- **Counting lines** - how often a line was crossed in each direction, with a reset button.
- **Status** - camera connection, battery, WiFi, SD card, storage usage, CPU, memory, health
  problems, and available TBC updates.
- **Actions** for automations: move a camera, record a clip, list recordings, and lock a recording.

### Do I still need MQTT discovery?

No. TBC's **MQTT / Home Assistant discovery** (`Admin → Settings → MQTT`) offers detections and
camera controls too. If you use both, those entities exist twice, so turn off discovery in TBC
unless you need it for something else.

## Requirements

- TBC Camera Manager 0.14 or newer for all features. Older versions work with cameras, streams,
  recordings, detections (updated at every poll), and the recording and AI detection settings.
- The TBC instance ([setup instructions](https://github.com/404GamerNotFound/TBC-camera-manager#quick-start)), reachable from Home Assistant over the network.
- TBC's API enabled under `Admin → API access`, and an API token created there for this
  integration. Check **Allow control (write access)** on that token if you want to control cameras
  and change settings - leave it unchecked for a read-only integration.
- Home Assistant 2025.1 or newer.

## Installation

### Via Home Assistant Marketplace (2026.11 and newer)

[![Open in Home Assistant Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=404GamerNotFound&repository=TBC-ha_integration&category=integration)

1. Open **Settings → Marketplace** and connect GitHub if prompted.
2. If TBC Camera Manager is not listed, use **Add from link** with `https://github.com/404GamerNotFound/TBC-ha_integration` and select **Integration**.
3. Install TBC Camera Manager. Restart Home Assistant if requested.

This installs the integration only. The TBC server must already be running. For Home Assistant OS, install the separate [TBC Camera Manager app](https://github.com/404GamerNotFound/TBC-camera-manager#home-assistant-os) through **Settings → Apps**, or run TBC using Docker. The Marketplace does not install Home Assistant OS apps.

### Via HACS (Home Assistant versions before 2026.11)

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
minimum 10). Detections and events don't depend on it; TBC reports them immediately.

## Entities

New cameras, channels, zones, and controls appear on their own. A camera that was deleted in TBC can
be removed on its device page.

**Per camera**

| Platform | Entities |
|---|---|
| `camera` | The camera; one more per channel for devices with several channels |
| `binary_sensor` | One per supported detection, *Online*, *Clip recording* |
| `event` | *Activity*, with the detection key, name, or recording ID as attributes |
| `image` | *Last recording*, *Last face* ‡, *Last license plate* ‡ |
| `sensor` | *Last motion*, *Status*, *Active detections*, *Recordings today*, *Recordings size*, *Last face* ‡, *Last license plate* ‡, two per counting line, and battery, WiFi, and SD card if the camera reports them |
| `switch` † | *Recording*, *Continuous recording*, *AI detection*, *Audio detection*, *Recording snapshots*, and camera switches such as HDR or a PTZ patrol |
| `number` † | *Detection confidence*, *Detection frame rate*, *Audio detection confidence*, recording duration, pre-roll, post-roll, and cooldown, and camera values such as volume or zoom |
| `select` † | *PTZ preset*, *Day/night mode*, stream codecs |
| `light` † | *Floodlight* |
| `button` † | *Record clip*, *Check camera*, PTZ steps, *Play siren*, quick replies, *Restart*, counter resets |

**Per TBC server**

| Platform | Entities |
|---|---|
| `camera` | *Birdseye*, if enabled in TBC |
| `update` | *Server* - shows new TBC releases; install them the way you installed TBC |
| `binary_sensor` | *Problem* (with the failed health checks as attribute), *Update available*, *MQTT connected* |
| `sensor` | *Camera count*, status and used space per storage, *CPU usage*, *Memory usage* |
| `switch` † | One per automation rule in TBC |

† Only with a token that has control (write) access.<br>
‡ Appears after the first recognition.

Camera controls appear once TBC has reached the camera and knows what it supports.

## Actions

All actions target a TBC camera entity.

| Action | What it does |
|---|---|
| `tbc.ptz` † | Moves the camera one step: `move` (`up`, `down_left`, `zoom_in`, ...), optional `speed`. On the camera entity of an NVR channel it moves that channel |
| `tbc.start_recording` † | Records a clip of `duration` seconds, even if event recording is off, and returns its `recording_id` |
| `tbc.get_recordings` | Returns the latest clips, optionally filtered by `detection_key`, `date_from`, and `date_to` |
| `tbc.set_recording_lock` † | Protects a recording from TBC's automatic cleanup, or releases it |

Example: record two minutes when an unknown license plate shows up.

```yaml
triggers:
  - trigger: state
    entity_id: event.driveway_activity
conditions:
  - condition: state
    entity_id: event.driveway_activity
    attribute: event_type
    state: plate_recognized
  - condition: state
    entity_id: event.driveway_activity
    attribute: known
    state: false
actions:
  - action: tbc.start_recording
    target:
      entity_id: camera.driveway
    data:
      duration: 120
```

## Not included

Deleting recordings, installing camera firmware, drawing zones, privacy masks, and managing users,
plugins, and accounts stay in TBC's own interface.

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

MIT, see [LICENSE](LICENSE).

## Independence

This project is independent and is not affiliated with, endorsed by, or sponsored by Home
Assistant or Nabu Casa.
