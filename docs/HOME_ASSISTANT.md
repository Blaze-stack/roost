# Home Assistant integration

Roost connects to Home Assistant in three ways. Use any one of them, or combine them:

1. **Roost custom integration** (recommended): a HACS-ready component that polls Roost's Home Assistant API and adds a camera, sensors, switches, a select, and buttons.
2. **REST API and webhooks**: call Roost from `rest` sensors, `rest_command`, or automations, and have Roost push events to a Home Assistant webhook.
3. **MQTT discovery**: Roost publishes telemetry, bird feeder sensors, and controllable entities to your MQTT broker.

Roost stores the camera settings you change as the *desired* state. They are not pushed to the camera until a local control path to the camera exists, so command responses include `"applied_to_camera": false`. Native VicoHome features are not removed or altered.

If Roost has `admin_token` set, every request below needs the header `Authorization: Bearer <admin_token>`.

## 1. Custom integration (HACS or manual)

### Install with HACS

The integration lives in `homeassistant/custom_components/roost/` in this repository. HACS looks for integrations in `custom_components/<domain>/` at the repository root, so publish or mirror that folder to `custom_components/roost/` (for example on a release branch) before adding the repository to HACS. Once it is there:

1. In HACS, open the menu and choose **Custom repositories**.
2. Add `https://github.com/Blaze-stack/roost` with category **Integration**.
3. Install **Roost** and restart Home Assistant.

### Manual install

Copy the `roost` folder from `homeassistant/custom_components/roost` into your Home Assistant configuration directory as `config/custom_components/roost`, then restart Home Assistant.

### Add the integration

1. Go to **Settings > Devices & services > Add integration** and search for **Roost**.
2. Enter the Roost URL, for example `http://192.168.1.100:8787`.
3. Optionally enter a bearer token (Roost's `admin_token`, or an operator share token).
4. Choose a poll interval (default 30 seconds) and whether to verify SSL.
5. Submit. Home Assistant checks `GET /api/ha/state` before saving.

Change the poll interval later from the integration's **Configure** button.

### Entities

| Platform | Entities |
| --- | --- |
| Camera | Camera (latest snapshot from `/snapshot/latest.jpg`, falls back to `/snapshot.jpg`; live stream from the RTSP URL, or HLS if RTSP is not set) |
| Sensor | Battery %, Solar voltage, Wi-Fi signal, SD free, SD used, Today's bird visits, Bird species today, Last bird species, Pending bird reviews, Last seen |
| Binary sensor | Camera online, Charging, Solar active, Sleep / dormancy active, Motion |
| Switch | Night sleep schedule, Auto power-on at full charge, White light, MagicPix color night vision |
| Select | PIR sensitivity (low / medium / high) |
| Button | Audible alarm, Stop audible alarm, Record snapshot, Publish MQTT discovery |

The camera counts as online when it has reported to Roost within the last 15 minutes.

## 2. REST API and webhooks

### `GET /api/ha/state`

One JSON document for polling:

```json
{
  "camera": {
    "name": "birdfeeder",
    "online": true,
    "battery_level": 82,
    "is_charging": true,
    "charging_mode": 2,
    "is_solar": true,
    "solar_voltage": 5.1,
    "wifi_rssi": -58,
    "dormancy_active": false,
    "sd_used_mb": 1200,
    "sd_free_mb": 28000,
    "sd_total_mb": 29200,
    "last_seen": "2026-01-01T12:00:00+00:00",
    "rtsp_url": null,
    "hls_url": null,
    "snapshot_url": "/snapshot/latest.jpg"
  },
  "settings": {
    "sleep": {"dormancyPlanSwitch": true, "plans": []},
    "power": {"chargeAutoPowerOnSwitch": false, "chargeAutoPowerOnCapacity": 100},
    "pir": {"pirSensitivity": "mid"},
    "audio": {},
    "image": {"whiteLight": 0},
    "pir_sensitivity": "medium",
    "white_light": false,
    "magic_pix": false,
    "applied_to_camera": false
  },
  "birds": {
    "today_visits": 12,
    "today_species_count": 3,
    "pending_review_count": 2,
    "last_visit": {
      "id": 41,
      "timestamp": "2026-01-01T11:58:10-06:00",
      "species": "Northern Cardinal",
      "confidence": 0.91,
      "verified": false,
      "snapshot_url": "/media/snapshots/example.jpg"
    },
    "top_species_today": [{"species": "Northern Cardinal", "count": 7}]
  },
  "integrations": {
    "mqtt_configured": false,
    "webhook_enabled": false,
    "server_version": "0.2.0"
  }
}
```

The settings groups are shortened above. The real response includes every native settings key.

### `GET /api/ha/config` and `PUT /api/ha/config`

Integration settings are stored in `<data_dir>/ha_config.json`. `GET` never returns passwords or tokens. It returns `has_mqtt_password` and `has_webhook_token` instead.

| Key | Meaning |
| --- | --- |
| `webhook_url` | Home Assistant webhook URL, for example `http://homeassistant.local:8123/api/webhook/roost_events` |
| `webhook_enabled` | Send events to the webhook |
| `webhook_events` | Any of `bird_visit`, `motion`, `low_battery`, `camera_offline` |
| `webhook_token` | Optional bearer token sent with webhook posts (write-only) |
| `low_battery_threshold` | Battery percent at or below which `low_battery` fires (default 20) |
| `mqtt_host`, `mqtt_port`, `mqtt_user`, `mqtt_password` | Broker details recorded for the integration (`mqtt_password` is write-only) |
| `mqtt_prefix`, `discovery_prefix` | Topic prefixes used by the enhanced discovery payloads |

```bash
curl -X PUT http://ROOST_HOST:8787/api/ha/config \
  -H 'Content-Type: application/json' \
  -d '{"webhook_url": "http://homeassistant.local:8123/api/webhook/roost_events", "webhook_enabled": true}'
```

Send an empty string for `mqtt_password` or `webhook_token` to clear it. Leave the key out to keep the stored value.

### `POST /api/ha/command`

```json
{"command": "pir_sensitivity", "value": "high"}
```

| Command | Value | Stored as |
| --- | --- | --- |
| `audible_alarm` | `trigger` or `stop` (default `trigger`) | Roost control state |
| `magic_pix` | boolean | Roost control state |
| `white_light` | boolean | `settings.image.whiteLight` |
| `dormancy_enabled` | boolean | `settings.sleep.dormancyPlanSwitch` |
| `pir_sensitivity` | `low`, `medium`, `high` (`mid` accepted) | `settings.pir.pirSensitivity` (`medium` is stored as `mid`) |
| `charge_auto_power_on` | boolean | `settings.power.chargeAutoPowerOnSwitch` |
| `record_snapshot` | none | Records a snapshot request time |
| `publish_discovery` | none | Publishes enhanced MQTT discovery if a broker is configured |

The response is `{"ok": true, "command": ..., "applied_to_camera": false, "state": {...}}`. Invalid commands return HTTP 400.

### `POST /api/ha/test-webhook`

Sends a `test` event to the configured webhook URL, even if webhooks are disabled. Returns HTTP 200 when the webhook answered 2xx, otherwise 502 with the error. Network errors never crash Roost, and each post times out after 5 seconds.

Webhook body:

```json
{
  "event_type": "bird_visit",
  "source": "roost",
  "camera": "birdfeeder",
  "timestamp": "2026-01-01T12:00:00+00:00",
  "data": {"id": 41, "species": "Northern Cardinal", "confidence": 0.91}
}
```

Home Assistant automation example:

```yaml
automation:
  - alias: Roost bird visit
    triggers:
      - trigger: webhook
        webhook_id: roost_events
        allowed_methods: [POST]
        local_only: true
    actions:
      - action: persistent_notification.create
        data:
          title: Bird at the feeder
          message: "{{ trigger.json.data.species or 'Unknown bird' }}"
```

### REST sensor without the custom integration

```yaml
rest:
  - resource: http://ROOST_HOST:8787/api/ha/state
    scan_interval: 30
    sensor:
      - name: Roost battery
        value_template: "{{ value_json.camera.battery_level }}"
        unit_of_measurement: "%"
        device_class: battery
      - name: Roost bird visits today
        value_template: "{{ value_json.birds.today_visits }}"

rest_command:
  roost_command:
    url: http://ROOST_HOST:8787/api/ha/command
    method: POST
    content_type: application/json
    payload: '{"command": "{{ command }}", "value": {{ value | tojson }}}'
```

## 3. MQTT discovery

Point Roost at your Mosquitto broker in `config.yaml`:

```yaml
mqtt_host: 192.168.1.10
mqtt_port: 1883
mqtt_user: YOUR_MQTT_USER
mqtt_password: YOUR_MQTT_PASSWORD
mqtt_prefix: roost
discovery_prefix: homeassistant
```

The legacy discovery entities (motion, battery, charging, RSSI, wake reason, last event, snapshot, dormancy, charging mode, solar, SD space, charge auto power-on, dormancy plan) are still published on startup and by `POST /api/discovery`.

The enhanced discovery set adds:

- Camera online, solar voltage
- Bird feeder sensors: `last_bird_species`, `today_bird_visits`, `today_bird_species`, `pending_bird_reviews`
- Switches: white light, MagicPix, night sleep schedule, auto power-on at full charge
- Select: PIR sensitivity
- Buttons: audible alarm, record snapshot, publish MQTT discovery

Enhanced entities use unique IDs starting with `roost_` and discovery topics `<discovery_prefix>/<component>/<camera>/roost_<object>/config`, so they do not overwrite the legacy entities.

### Command topics

Home Assistant controls Roost by publishing to:

- `<mqtt_prefix>/<camera>/set/<command>` with a plain value, for example `ON`, `OFF`, `high`, `trigger`, or `PRESS`.
- `<mqtt_prefix>/<camera>/command` with JSON `{"command": "white_light", "value": true}` or a bare command name.

Roost answers on `<mqtt_prefix>/<camera>/command/result` and republishes retained state under `<mqtt_prefix>/<camera>/...`.

`GET /api/ha/discovery` returns the enhanced discovery messages without publishing them.

## 4. Lovelace dashboard

```yaml
type: vertical-stack
cards:
  - type: picture-entity
    entity: camera.roost_birdfeeder_camera
    camera_view: live
    show_state: false
  - type: glance
    title: Feeder
    entities:
      - entity: sensor.roost_birdfeeder_battery
      - entity: binary_sensor.roost_birdfeeder_charging
      - entity: binary_sensor.roost_birdfeeder_solar_active
      - entity: sensor.roost_birdfeeder_wi_fi_signal
      - entity: sensor.roost_birdfeeder_sd_free
  - type: entities
    title: Birds
    entities:
      - entity: sensor.roost_birdfeeder_last_bird_species
      - entity: sensor.roost_birdfeeder_today_s_bird_visits
      - entity: sensor.roost_birdfeeder_bird_species_today
      - entity: sensor.roost_birdfeeder_pending_bird_reviews
  - type: entities
    title: Camera controls
    entities:
      - entity: switch.roost_birdfeeder_night_sleep_schedule
      - entity: switch.roost_birdfeeder_auto_power_on_at_full_charge
      - entity: switch.roost_birdfeeder_white_light
      - entity: switch.roost_birdfeeder_magicpix_color_night_vision
      - entity: select.roost_birdfeeder_pir_sensitivity
      - entity: button.roost_birdfeeder_audible_alarm
      - entity: button.roost_birdfeeder_record_snapshot
```

Entity IDs depend on your camera name and Home Assistant's naming. Check **Settings > Devices & services > Entities** and adjust the YAML.

## How `ha_api.py` is wired into `server.py`

`ha_api.py` and `birds_api.py` are wired into `server.py` already; no manual
steps are needed.

- `State` creates `self.birds_api = BirdsRouter(...)` and
  `self.ha = HomeAssistantBridge(self, self.db, self.cfg, self.data)`.
- `Handler._route_modules` sends every `/api/birds/*` request to `BirdsRouter`
  and every `/api/ha/*` request plus `/snapshot/latest.jpg` to
  `HomeAssistantBridge`, after the normal auth check. Reads need the `viewer`
  role; changes need `operator`.
- Camera events, new or classified visits, confirmed reviews, and settings or
  command changes call the bridge in a background thread, which sends enabled
  webhooks and republishes MQTT state. If webhooks or MQTT are disabled, nothing
  is sent and camera uploads are unaffected.
- On startup, and whenever MQTT is configured, Roost publishes the enhanced
  discovery set and runs `HaCommandListener`, which subscribes to
  `<base>/command` and `<base>/set/#` and applies Home Assistant MQTT commands
  to the stored desired settings.
