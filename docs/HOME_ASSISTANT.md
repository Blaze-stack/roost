# Home Assistant: RTSP, HLS, and MQTT discovery

Roost can sit beside Home Assistant. It does not need to replace an existing
camera bridge or bird-visit add-on.

## Local stream

The stock camera can expose RTSP without a firmware flash. See
[ZERO_FLASH_SDCARD.md](ZERO_FLASH_SDCARD.md).

- Main stream: `rtsp://CAMERA_IP/MainStream`
- Sub stream: `rtsp://CAMERA_IP/SubStream`

In Home Assistant, add a Generic Camera or use an RTSP-capable integration and
point it at one of those URLs.

To have Roost republish the stream as HLS, set:

```yaml
camera_rtsp_url: rtsp://192.168.1.50/MainStream
enable_hls: true
```

The playlist is then `http://ROOST_HOST:8787/hls/index.m3u8`.

## MQTT discovery

Point Roost at your Mosquitto broker:

```yaml
mqtt_host: 192.168.1.100
mqtt_port: 1883
mqtt_user: YOUR_MQTT_USER
mqtt_password: YOUR_MQTT_PASSWORD
mqtt_prefix: roost
discovery_prefix: homeassistant
```

On startup, and when you call `POST /api/discovery`, Roost publishes retained
discovery configs for:

- motion
- battery
- charging
- Wi-Fi RSSI
- wake reason
- last event
- snapshot camera
- dormancy / night sleep
- charging mode
- solar charging and solar state
- SD free and SD used
- charge auto power-on and its capacity
- dormancy plan

If the broker requires a username and password, set them. An empty username
means Roost connects without credentials, and discovery will not appear if the
broker rejects anonymous clients.

State topics use `roost/<camera_name>/...` by default.

## Sharing

Set `admin_token` if the dashboard should not be open to everyone on the LAN.
Then create viewer or operator links with `POST /api/shares`. Revoke a link
with `POST /api/shares/<id>/revoke`.
