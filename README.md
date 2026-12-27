# Roost

Roost is a self-hosted hub for VicoHome bird-feeder cameras. It keeps the
camera's native features, records feeder visits in its own SQLite database,
and can identify birds with a pluggable local classifier. It also includes the
firmware overlay toolkit and a zero-flash microSD guide.

Roost does not replace or modify an existing bird-visit add-on. Its visit log
is independent and starts empty.

## Features

- **Local camera hub.** Accepts event, snapshot, and clip uploads, serves the
  latest snapshot, and can republish the camera's stock RTSP stream as HLS.
- **Native VicoHome features preserved.** Night sleep schedules, charge
  auto power-on, solar and battery telemetry, PIR sensitivity and cooldowns,
  SD card recording, live audio and speaker volume, white light, night vision,
  mirror/flip, and resolution are represented in the local settings model.
  The firmware overlay only adds files; stock partitions stay untouched.
- **VicoHome-style dashboard.** A responsive four-tab layout (Home, Birds,
  Library, User) with light and dark themes, a live view, alerts, and a full
  Camera Settings area for the native VicoHome options.
- **Built-in Bird ID and visit log.** Snapshots, clips, and motion or bird
  events create visits in `roost.sqlite3`. Species can be corrected, verified,
  or marked empty from the dashboard.
- **Full Birds hub.** Review Queue with one-click confirm, mark empty, and
  reopen; a filterable Gallery; Patterns & Species charts by hour and day; and
  Dataset & Model tools with CSV/JSON export and classifier settings.
- **Zero-flash microSD RTSP.** A `hardware_test.conf` file on the camera's
  microSD card can start the stock RTSP server without flashing.
- **Home Assistant integration.** A HACS-ready custom integration in
  `custom_components/roost/` (camera, sensors, binary sensors, switches,
  selects, and buttons) backed by the `/api/ha/*` REST API, optional
  webhooks for bird visits, motion, and low battery, enhanced MQTT discovery,
  and MQTT command topics. See [docs/HOME_ASSISTANT.md](docs/HOME_ASSISTANT.md).
- **Revocable sharing links.** Viewer and operator links can be created and
  revoked. Only a hash of each share token is stored.

## Architecture

```mermaid
flowchart LR
  cam[VicoHome camera]
  sd[microSD hardware_test.conf]
  roost[Roost server]
  db[(roost.sqlite3)]
  ui[Roost dashboard]
  ha[Home Assistant MQTT]
  model[Optional classifier]

  sd -. enables stock RTSP .-> cam
  cam -->|events, snapshots, clips| roost
  cam -->|RTSP MainStream / SubStream| roost
  roost --> db
  roost --> ui
  roost -->|optional discovery| ha
  model -->|ONNX, TFLite, Hugging Face, SpeciesNet, or vision API| roost
```

## Quick start

```bash
git clone https://github.com/Blaze-stack/roost.git
cd roost
cp .env.example .env
docker compose up --build -d
```

Open `http://localhost:8787`.

The default image uses the Python standard library. Bird visits are stored for
manual review until you configure a classifier. See [docs/BIRD_ID.md](docs/BIRD_ID.md).

Without Docker:

```bash
cd server
ROOST_DATA_DIR=./data ROOST_CONFIG=./config.yaml python3 server.py
```

## Configuration

Settings live in `server/config.yaml`. Environment variables override the file.
Both `ROOST_*` and the older `VICO_*` names are accepted.

| Setting | Purpose |
| --- | --- |
| `http_port` | Dashboard and API port. Default `8787`. |
| `data_dir` | Snapshots, clips, settings, shares, and `roost.sqlite3`. |
| `camera_rtsp_url` / `enable_hls` | Optional HLS pull from the camera. |
| `mqtt_host`, `mqtt_user`, `mqtt_password` | Home Assistant Mosquitto. Empty host disables MQTT. |
| `admin_token` | When set, the dashboard and API require a token or share link. |
| `device_token` | When set, camera uploads require this token. |
| `bird_backend` | `auto`, `pending`, `onnx`, `tflite`, `huggingface`, `speciesnet`, or `openai`. |
| `bird_model_path`, `bird_labels_path` | Local ONNX or TFLite model and label list. |
| `bird_hf_model` | Hugging Face image-classification model id or path. |
| `bird_openai_base_url`, `bird_openai_model` | OpenAI-compatible vision endpoint. |
| `shadow_mqtt_enabled`, `shadow_mqtt_topic` | Optional read-only MQTT listener. Off by default. |
| `timezone` | Time zone used for daily visit counts. |

The optional legacy bridge to an external un-subscribird instance is off unless
you set `unsubscribird_url`, and forwarding stays off unless you enable it.
Roost does not need that bridge.

## Remote access

To use Roost away from home, point a tunnel such as Cloudflare Tunnel at port 8787,
then open **User > Remote Access**, enter the tunnel's `https://` address and choose a
password. Remote access is off by default and cannot be turned on without a password.
See [SECURITY.md](SECURITY.md).

Flashed cameras can also check in through that tunnel and receive firmware
updates from **User > Firmware & OTA Updates**. Camera cloud paths stay
reachable without a dashboard login so a camera on another network can connect.
See [docs/REMOTE_OTA.md](docs/REMOTE_OTA.md) for Cloudflare TLS, WAF/Access
bypass, Range downloads, and the `recovery_app` CA note.

## API

| Method | Path | Description |
| --- | --- | --- |
| GET | `/` | Roost dashboard |
| GET | `/healthz` | Liveness |
| GET | `/api/status` | Camera telemetry, RTSP paths, MQTT flag |
| GET | `/api/features` | Native feature catalog |
| GET / POST | `/api/settings` | Read or update local desired native settings |
| POST | `/api/events` or `/api/event` | Camera event. Motion and bird events create a visit. |
| POST | `/api/snapshot` | Upload a JPEG snapshot and create or update a visit |
| POST | `/api/clip` | Upload a clip and create or update a visit |
| GET | `/api/birds/visits` | Visit list. Filters: `species`, `status`, `camera`, `limit`, `offset` |
| GET | `/api/birds/visits/<id>` | One visit |
| PATCH | `/api/birds/visits/<id>` | Correct species, verify, add notes, or mark empty |
| GET | `/api/birds/summary` | Today's counts, 7-day and all-time leaderboards |
| GET | `/api/birds/species` | Observed species and correction suggestions |
| POST | `/api/birds/identify` | Identify an uploaded image without storing a visit |
| GET | `/api/birds/classifier` | Active classifier backend |
| GET | `/api/birds/review` | Review queue of visits awaiting confirmation |
| POST | `/api/birds/review/<id>/confirm`, `/empty`, `/reopen` | Confirm a species, mark empty, or send back to review |
| GET | `/api/birds/review/groups` | Unreviewed visits per species at or above `min_confidence` |
| POST | `/api/birds/review/bulk-confirm`, `/bulk-reopen` | Confirm all of one species at once, or undo that by visit id |
| GET | `/api/birds/gallery` | Filterable visit gallery (species, status, date range, media) |
| GET | `/api/birds/patterns` | Hourly and daily species patterns and trends |
| GET | `/api/birds/dataset` | Dataset statistics |
| GET | `/api/birds/dataset/export` | Download the labeled dataset as CSV or JSON |
| GET / PUT | `/api/birds/model` | Read or update classifier backend and model settings |
| GET | `/api/ha/state` | Consolidated Home Assistant coordinator payload |
| GET / PUT | `/api/ha/config` | Home Assistant integration settings (secrets masked) |
| POST | `/api/ha/command` | Switches, selects, and buttons (stored as desired settings) |
| POST | `/api/ha/test-webhook` | Send a test event to the configured webhook |
| GET | `/api/ha/discovery` | Enhanced MQTT discovery payloads |
| GET | `/snapshot/latest.jpg` | Latest snapshot (alias used by the HA camera entity) |
| GET | `/api/version` | Server version |
| GET / PUT | `/api/remote` | Remote access: on/off, tunnel address and password (admin only) |
| GET / POST | `/api/ota/firmware` | List or upload validated `.fw` builds (admin) |
| DELETE | `/api/ota/firmware/<id>` | Delete an unused firmware build |
| POST | `/api/ota/build` | Build a custom `.fw` from a stock image (admin) |
| GET | `/api/ota/firmware/<id>/file` | Download a stored `.fw` for SD-card flashing |
| POST | `/api/cameras/<id>/ota/deploy` | Queue a remote firmware update |
| GET | `/api/cameras/<id>/ota/status` | Camera firmware version and OTA job status |
| POST | `/api/cameras/<id>/ota/cancel` | Cancel a pending OTA job |
| GET / HEAD | `/api/ota/download/<token>/<file>` | Token-gated `.fw` download with HTTP Range |
| GET / POST | `/api/shares` | List or create viewer/operator share links |
| POST | `/api/shares/<id>/revoke` | Revoke a share link |
| POST | `/api/discovery` | Republish Home Assistant MQTT discovery |
| GET | `/snapshot.jpg` | Latest snapshot |
| GET | `/hls/index.m3u8` | HLS playlist when HLS is enabled |

Settings responses include `applied_to_camera: false`. Roost stores the desired
native settings locally. It does not yet push those settings to the camera.

## Firmware toolkit

You must supply the stock firmware for a camera you own. Roost does not
distribute vendor firmware or vendor binaries.

```bash
python3 tools/build_local_fw.py unpack stock.fw --out-dir work/unpacked
python3 tools/build_local_fw.py build stock.fw --stock-roundtrip
```

- [docs/BUILDING_FIRMWARE.md](docs/BUILDING_FIRMWARE.md)
- [docs/ZERO_FLASH_SDCARD.md](docs/ZERO_FLASH_SDCARD.md)
- [docs/NATIVE_FEATURES.md](docs/NATIVE_FEATURES.md)
- [docs/BIRD_ID.md](docs/BIRD_ID.md)
- [docs/HOME_ASSISTANT.md](docs/HOME_ASSISTANT.md)
- [docs/REMOTE_OTA.md](docs/REMOTE_OTA.md)

Start with the zero-flash SD card method. The overlay has been checked offline
and has not been confirmed to start at boot, because the boot scripts are in a
vendor hardware-compressed rootfs that has not been decoded.

## Tests

```bash
python3 -m unittest discover -s tests -v
cd server && python3 -m unittest discover -s tests -v
```

Firmware tests build a synthetic package, so no vendor firmware is required.
`squashfs-tools`, `zip`, and `unzip` are required for those tests.

## Disclaimer

- This project is not affiliated with, endorsed by, or supported by VicoHome or
  its manufacturer.
- No VicoHome firmware, vendor binaries, mobile app code, or prebuilt
  third-party binaries are distributed here. You bring your own stock firmware
  for a camera you own, and you are responsible for complying with the vendor's
  terms and applicable law.
- Modifying or flashing firmware can brick a camera and may void its warranty.
- Product names are used only to describe compatibility.

## License

[MIT](LICENSE)
