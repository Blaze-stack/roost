# Roost

Roost is a self-hosted hub for VicoHome bird-feeder cameras. It keeps the
camera's native features, records feeder visits in its own SQLite database,
and can identify birds with a pluggable local classifier. It also includes the
firmware overlay toolkit and a zero-flash microSD guide.

Roost does not replace or modify an existing bird-visit add-on. Its visit log
is independent and starts empty.

## What it looks like

![The home screen, with the feeder, the latest visitors and the camera's health](docs/screenshots/home.jpg)

| Birds by day | Life list (dark theme) |
| --- | --- |
| ![Today's visits, with the birds named](docs/screenshots/birds-day.jpg) | ![Every kind of bird that has been here](docs/screenshots/life-list-dark.jpg) |
| **Review** | **Garden: seed and weather** |
| ![A visit to confirm or correct](docs/screenshots/review.jpg) | ![How much seed is left, and which seed brings which birds](docs/screenshots/garden.jpg) |
| **Patterns** | **The page you can share** |
| ![Visits by hour and by day](docs/screenshots/patterns.jpg) | ![Today's birds, without the camera](docs/screenshots/public.jpg) |

On a phone:

![Four screens on a phone, light and dark](docs/screenshots/phones.jpg)

The birds in these pictures are drawn (`tools/demo_art.py`). Your own feeder looks better.

## Features

**In short:** your bird camera, without VicoHome's cloud. The camera talks to your own server only, records every bird,
and Roost tells you which one it was.

### The camera

| | |
| --- | --- |
| No cloud | The camera software closes every connection to VicoHome and opens one to your Roost. It only adds files, and the original firmware can be put back |
| Works on any network | At home directly, elsewhere through your own tunnel or domain, always signed and encrypted on the internet |
| Live video with sound | Press Connect: the camera wakes up, plays, and goes back to sleep afterwards. Talk through its speaker |
| Light, alarm, color night vision | From the browser or Home Assistant |
| Status light | On or off |
| Several cameras | Each with its own key, name, emblem (bird feeder, bird house, bird bath, hummingbird feeder), settings and seed |
| Set up from the SD card | Copy the files Roost makes for you. They can carry your Wi-Fi name and password |
| Updates over the air | Camera software and firmware, checked before they are installed. Camera software that does not work is taken back |
| Settings kept | Motion sensitivity, recording length, volume, night vision, mirror and flip, resolution, charging |

### Battery

| | |
| --- | --- |
| Asleep between birds | Awake for about 20 seconds a bird: record, send, sleep. Motion, a button or Connect wakes it |
| Rest after a bird | From 10 seconds to 30 minutes in which motion does not wake it again. When birds stay all day, this is what saves the most. Connect still works |
| Sleep hours | Hours in which nothing wakes it, not even motion: fixed times, or from dusk to dawn where your feeder is |
| Battery planner | How full it really is, how it changes from day to day, how long it lasts, and less recording while it is low |
| Solar panel | Whether it charges, its voltage, and for how long it had sun today |
| Wi-Fi signal | In dBm, on the home screen and in Home Assistant |

### Birds

| | |
| --- | --- |
| Names every visitor | A classifier for 964 kinds of birds runs on your server, without a graphics card and without sending anything away |
| Every bird in a video | Two cardinals and a junco in one recording are counted as that |
| Learns your birds | What you confirm teaches it. The page says how often it is right |
| Birds you know | Tap what sets a bird apart, like a white feather, and name it. Roost looks for it on every later visit and asks "Is this Snowflake?" Each bird gets a page with its visits, hours and company |
| Squirrel alarm | Label a squirrel, and Roost recognizes the next ones. It can switch on the light or sound the alarm. Chipmunks, raccoons, cats and others too |
| Review | Confirm, correct or mark as empty, one by one or many at once. Names fill in as you type, so there is one spelling |
| By day | Every day's visitors, filtered by bird |
| Life list | Every kind that has been here: since when, how often, in which months and at which hours, with its best picture |
| Best shot | The sharpest moment of every recording becomes its picture. Mark favorites |
| Empty visits | Recordings of wind and shadows are filed away, and their clips deleted after some days, by the rules of [un-subscribird](https://github.com/jbuck2005/unsubscribird) |
| Patterns | Visits by hour, by day and by kind |
| Your data | Export as CSV or JSON. Other classifiers can be used too: ONNX, TensorFlow Lite, Hugging Face, SpeciesNet or a vision API |

### Garden

| | |
| --- | --- |
| Seed for every feeder | Choose from the usual kinds or add your own mix |
| How full it is | Roost learns how many birds a fill feeds, and shows what is left and for how many days |
| A word before it is empty | At the level you choose, and when birds suddenly stay away |
| Which seed brings which birds | Visits a day and the most frequent guests for each |
| Weather and birds | Visits by temperature, rain, snow and wind, from Open-Meteo, once you choose a town |

### Pictures and videos

| | |
| --- | --- |
| Library | All recordings and snapshots, to play and download |
| SD card in the browser | Look through the card without taking it out |
| Import | Recordings from the card or from your computer, named and ready to label |
| Daily recap | The day's best moments in a short film, every evening |
| Timelapse | The garden through the weeks |
| A page to share | Today's birds for anyone with the link, without the camera or a way in |
| Share links | For family, to watch or to control, with an end date, and revocable |

### Alerts

| | |
| --- | --- |
| Only what matters | Every bird, the first of each kind each day, rare ones, new ones, or a list of your own |
| Also about | Squirrels, a low battery, a camera that is gone, an empty feeder, the recap, a full disk, a new version |
| Quiet hours | A low battery and a lost camera come through at any time |
| Webhooks | Discord, Slack, ntfy with pictures, or signed JSON for anything else |

### The server

| | |
| --- | --- |
| Runs anywhere | One Docker container, on a small computer too. SQLite, no other services |
| Keeps itself up to date | Looks for a new version once a day, installs it if you want, and goes back if it does not stay up |
| Home Assistant | An integration for HACS, a REST API, and MQTT discovery: motion, last bird, visits today, battery, solar, Wi-Fi, light, alarm and more. See [docs/HOME_ASSISTANT.md](docs/HOME_ASSISTANT.md) |
| Remote access | With a password, through your own tunnel. Off until you turn it on |
| Phone, tablet, desktop | Light and dark |

More about most of these: [docs/EXTRAS.md](docs/EXTRAS.md), [docs/BIRD_ID.md](docs/BIRD_ID.md),
[docs/CAMERA_CONNECTION.md](docs/CAMERA_CONNECTION.md), and for a camera that keeps its stock software,
[docs/ZERO_FLASH_SDCARD.md](docs/ZERO_FLASH_SDCARD.md).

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
| `camera_rtsp_url` / `enable_hls` | Optional HLS pull from the camera. A value saved under Camera Settings > Live Video wins over these. |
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

The camera uses the same tunnel from any other network, with its own signed connection (see
[Camera connection](docs/CAMERA_CONNECTION.md)). **User > Firmware** builds a Roost firmware from your
own stock file, stores it and sends updates to the camera.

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
| GET / POST | `/api/camera` | Camera connection, SD card files, restart and updates (admin only). See [CAMERA_CONNECTION.md](docs/CAMERA_CONNECTION.md) |
| GET / PUT | `/api/live` | Live video: camera address, on/off and connection state (admin only) |
| POST | `/api/live/connect`, `/api/live/disconnect` | Start or stop watching; repeat `connect` with the same `id` every few seconds |
| GET | `/live/pieces?id=&stream=&after=` | Live video and sound as MP4 pieces for the page's player |
| POST | `/api/live/record` | Record 15 seconds of live video into the library (operator) |
| GET / POST / DELETE | `/api/cameras`, `/api/cameras/<id>` | List, add, rename or remove cameras. Other calls take `?cam=<id>`; without it they mean the first camera |
| GET | `/api/card`, `/api/card/file?path=` | What is on the SD card, and files that have been fetched |
| POST | `/api/card/refresh`, `/fetch`, `/save` | Read the card again, fetch a file, add it to the library (operator) |
| POST | `/api/live/talk` | Speech for the camera's speaker, 8 kHz mu-law (operator) |
| GET | `/live.jpg` | Newest frame of the live video, for browsers without HLS |
| GET / PUT | `/api/remote` | Remote access: on/off, tunnel address and password (admin only) |
| GET / POST | `/api/ota/firmware` | Stored firmware and the camera's state, or add a `.fw` file |
| DELETE | `/api/ota/firmware/<id>` | Delete a stored firmware |
| GET | `/api/ota/firmware/<id>/file` | Download a stored firmware (admin only) |
| POST | `/api/ota/build` | Build a Roost firmware from a stock `.fw` (admin only) |
| POST | `/api/cameras/<name>/ota/deploy?firmware=<id>` | Install a stored firmware on the camera (admin only) |
| GET | `/api/cameras/<name>/ota/status` | What the camera runs, the running update and the last ones |
| POST | `/api/cameras/<name>/ota/cancel` | Cancel an update that has not started installing (admin only) |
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
- [docs/CAMERA_CONNECTION.md](docs/CAMERA_CONNECTION.md)
- [docs/ZERO_FLASH_SDCARD.md](docs/ZERO_FLASH_SDCARD.md)
- [docs/NATIVE_FEATURES.md](docs/NATIVE_FEATURES.md)
- [docs/BIRD_ID.md](docs/BIRD_ID.md)
- [docs/HOME_ASSISTANT.md](docs/HOME_ASSISTANT.md)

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
