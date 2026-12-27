# Remote cloud receiver and firmware OTA

Flashed VicoHome `T23ZN-Aiw4211L` cameras (stock layout `1.19.900`) can reach
Roost over the public internet at `https://roost.blazedev.co` (or your own
hostname) without being on the same LAN. Roost then serves the vendor-style
cloud endpoints the camera already calls, stores clips, and can queue a remote
firmware update.

This document does not include vendor firmware. Upload a `.fw` you built or
fetched for a camera you own.

## Cloudflare Tunnel

1. Point a Cloudflare Tunnel at Roost on port `8787`. Do not publish RTSP or
   telnet.
2. Enable **TLS 1.3** on the hostname. Universal SSL from Let's Encrypt or
   Google Trust Services is enough for the dashboard, `dev_app` check-in, and
   the token-gated `.fw` download that `dev_app` prefetches with
   `Range: bytes=0-199`.
3. Turn on **User > Remote Access** with a password so the dashboard stays
   locked. Camera cloud paths are accepted through the tunnel without a
   dashboard login so the camera can check in from any network.
4. If you use Cloudflare Access or a WAF, add a bypass (or skip) for the
   camera paths below. The camera cannot complete an Access login.

Camera paths that must reach Roost unchanged:

- `GET /iot-essence/queryNodeDomainAndIp`
- `POST /device/getWebsocketTicket`
- `POST /device/latestVersion`
- `POST /device/direct/connect`
- `POST /api/heartbeat`
- `POST /deviceMsg/*`
- `PUT` / `POST /api/dc/video/*`
- `POST /device/direct/uploadLog`, `POST /api/log`, `POST /device/direct/errorReport`
- `POST /device/direct/reportOtaSize`
- `GET` / `HEAD /api/ota/download/*`
- `GET /ws`

Set `public_base_url` (or **Remote Access** URL) to the tunnel hostname, for
example `https://roost.example.com`. Optional overrides:

| Setting | Purpose |
| --- | --- |
| `cloud_public_host` | Hostname returned to the camera. Defaults from `public_base_url`. |
| `cloud_public_ip` | IPv4 address placed in `signalServerIpAddress`. Resolved from DNS when empty. |
| `cloud_lan_mode` | Also advertise `vmq-<node>.addx.live` from `queryNodeDomainAndIp`. |

## recovery_app download CA

`dev_app` can prefetch the first 200 bytes of a `.fw` from Roost. The later
`recovery_app` download uses a smaller CA bundle and expects an Amazon or
DigiCert chain. A Let's Encrypt or Google Trust Services certificate on the
tunnel is often rejected at that step.

When you upload firmware in **User > Firmware & OTA Updates**, you can paste
an external HTTPS URL on S3, CloudFront, or another DigiCert/Amazon-signed
origin. Roost then hands that URL to the camera instead of the local token
URL. You can also keep the file on Roost and use a local handoff if you
control the recovery trust store.

The download endpoint never redirects. `dev_app` uses libcurl without
following redirects, and it requires `206 Partial Content` for the Range
prefetch.

## `.fw` validation

Every upload is checked before it is stored:

1. Size greater than 200 bytes, and bytes 200..204 are `PK\x03\x04`.
2. Little-endian magic at `0x88` is `0x11AB6689`.
3. `200 + uint32_le(0x80) + uint32_le(0x84)` equals the file size.
4. Version, build date, and 3-byte `system_build` at `0x9c` are recorded with
   MD5 and SHA-256.

Deploy is refused when the package `system_build` matches the camera's
installed `system_build`, unless you pass `force: true`. `recovery_app`
silently skips flashing `system.bin` when those three bytes match.

## Web firmware builder

**User > Firmware & OTA Updates** can build a custom `.fw` from your own stock
image. Choose **Remote URL** to point the camera at a public HTTPS hostname
behind Cloudflare Tunnel or a reverse proxy, or **Local LAN only** to keep
traffic on a LAN IPv4 address. The builder writes a unique `system_build`,
validates the result, and stores it for Download or Deploy via OTA.

`POST /api/ota/build` accepts multipart form data or JSON with `firmware_id`.
`GET /api/ota/firmware/<id>/file` downloads a stored build for SD-card flashing.
Both routes require the same admin auth as the other OTA management APIs.

The Docker image installs `squashfs-tools`, `zip`, `unzip`, `ca-certificates`
and `openssl`, and copies the firmware tools and overlay so the builder works
inside the container.

## Using the dashboard

Open **User > Firmware & OTA Updates** to:

- Drop or pick a `.fw` file, add optional notes, and optionally set an
  external HTTPS URL.
- See stored builds (version, SystemBuild, size, MD5, upload date) and delete
  unused ones.
- See each camera's online state, installed version, and OTA job badge
  (`pending`, `requested`, `downloading`, `rebooting`, `succeeded`, `failed`).
- Deploy an update or cancel a pending job.

## Management API

These routes use the same admin session or `admin_token` as the rest of Roost.

| Method | Path | Description |
| --- | --- | --- |
| POST | `/api/ota/firmware` | Upload a `.fw` (raw bytes or multipart). Optional notes and external URL. |
| GET | `/api/ota/firmware` | List stored builds and cameras. |
| DELETE | `/api/ota/firmware/<id>` | Delete an unused build. Blocked while a job is active. |
| POST | `/api/cameras/<cameraId>/ota/deploy` | Queue a job (`firmware_id`, optional `force`, optional `download_url_override`). |
| GET | `/api/cameras/<cameraId>/ota/status` | Installed version, online state, current job, history. |
| POST | `/api/cameras/<cameraId>/ota/cancel` | Cancel a pending job. |
| GET / HEAD | `/api/ota/download/<token>/<filename>` | Token-gated firmware download with Range support. |
