# Native VicoHome features and the local firmware patch

Camera: CG625-BD2-W5K1 / BF01, stock firmware 1.19.900, MCU 0.7.17.
This document describes what the stock firmware does and what the optional
local overlay changes. Nothing here flashes a camera or starts an OTA.

## What the patch changes

The local image produced by `tools/build_local_fw.py build` is an overlay on your own stock 1.19.900 `.fw`.

Compared with extracted stock `system.bin`, every stock file is byte-identical.
Only these files were added:

- `system/local/dropbear` — static MIPS little-endian SSH server, public-key auth only (built from source by you; see `docs/BUILDING_FIRMWARE.md`)
- `system/local/local_agent.sh` — periodic JSON status post to Roost
- `system/local/local.conf` — local server address

Unchanged partitions and images: boot, kernel, rootfs, recovery, `batcam_mcu.bin`, sub-MCU, BLE images, sensor tags.

The MCU power, sleep, PIR, battery, and solar stack lives in `batcam_mcu.bin`, `dev_mcu_daemon`, and `dev_app`. Those binaries are not patched, so native behavior is preserved in the image. The overlay is not started automatically: normal boot scripts are in `rootfs_camera.cpio.lzo`, which uses a vendor hardware-compression wrapper that is still undecoded. Until a boot hook is confirmed, SSH and the local agent will not start on their own.

## Native features found in stock firmware and selectsingledevice.json

### Night sleep / dormancy
- Cloud/device flag `deviceDormancySupport = 1`, `dormancyPlanSwitch = 1`
- `module/dormancy/src/dormancyManager.c`, `SleepPlan_ManualSleep`, `SleepPlan_ManualWakeup`
- Plan stored as `sleepPlan.cfg` in dual config
- Hour plan fields: `nEnable`, `nBeginHour`, `nBeginMinute`, `nEndHour`, `nEndMinute`
- MQTT messages `dormancy_plan_setting`, `deviceDormancy`

### Auto turn on at full charge / battery threshold
- `supportChargeAutoPowerOn = 1`
- Settings `chargeAutoPowerOnSwitch`, `chargeAutoPowerOnCapacity`
- MCU calls `ADDX_MCU_SetChargeAutoPowerOn` and `mcu_set_charge_auto_poweron`
- Log: `isLowBatShutdown:%d isAutoPowerOnEnable:%d autoPowerOnCapacity:%d`

### Solar and battery charging
- Telemetry: `batteryLevel`, `isCharging`, `chargingMode` (device currently reports chargingMode 2, battery 15%, charging)
- Solar identity and detection: `isSolar`, `solarModelNo`, `solarSn`, `solarDetectType`, `solarInside`
- Factory/MCU solar readings: `sp1_solar_state`, `sp1_solar_vol`, `sp1_solar_adc`
- Charge limits in battery config: `chargeFull`, `chargeEn`, `resumeChargeCapacity`, `fullChargeMaxDuration`, `maxChargeTemp`, `minChargeTemp`
- `quantityCharge`, `SOLAR_LOWBAT`

### PIR / motion
- `pirSensitivityOptions`: high, mid, low
- `pirRecordTimeOptions` and `sdCardPirRecordTimeOptions`: 10s, 15s, 20s, 60s, 120s, 180s
- Cooldown options: 10s through 1800s
- Image quality: auto, low, medium, high
- PIR type P824M

### SD card and clip playback
- `supportSDCardslot = 1`
- Device SD status at capture: total 29806, used 11854, free 17952
- Record store `/tmp/sdcard/DCIM/record.data`
- Playback module `module/playback/src/ipc_playback.c`, `PlayBack_GetRecordFileList`
- SD video mode option: eventual

### Audio
- `liveAudioToggleOn`, `recordingAudioToggleOn`
- `liveSpeakerVolume`, `voiceVolume`, `alarmVolume`
- Talk path: `play talk`, `CODEC_AudioPlayTalkSetVol`
- Support flags: live audio toggle, voice volume, alarm volume

### Image
- White light supported
- Night vision switch supported; modes 0 and 1; sensitivity 50/20/8
- Mirror/flip supported
- Resolutions 2304x1296, 640x360, auto; video resolution 2k/mid

### Sharing
- Sharing is an account feature. The device reports `role`, `roleName`, and live-session `viewerType`.
- Local replacement is role-based share tokens on Roost, not a change to camera firmware.

### Local video
- Built-in RTSP server, paths `MainStream` and `SubStream`
- SD `hardware_test.conf` can set `rtsp=1`, `telnet=1`, `longlive=1` without flashing

## Install / recovery paths, not used

- Normal app looks for SD `upgrade.fw` or `debug_upgrade.fw`
- Recovery looks for `UPDATE.zip` containing `UPDATE/` with VERSION, FW.md5, and run.sh
- Recovery AP fallback SSID `Zeratul_Recovery`, then FTP and `tf_update.sh`
- Updater writes partitions with flashcp after MD5 check

Do not place the local `.fw` on an SD card until a staged test is explicitly approved. The overlay binaries are not proven to start, and rootfs init is not extracted.

## Local server representation

The `server/` directory stores desired native settings and exposes telemetry. It does not send dormancy, solar, PIR, audio, or image commands to the camera. `applied_to_camera` is false on settings responses.

Sharing:
- If `admin_token` is empty, the LAN server stays open, matching the earlier unauthenticated API.
- If `admin_token` is set, viewers need a bearer token, `?token=`, the cookie set by `/share/<token>`, or a session cookie.
- `/api/auth/session`: `POST {"token": "..."}` signs in with the admin token or a share token and sets the session cookie, `GET` reports the current role, `DELETE` signs out.
- Roles: admin manages shares; operator can change local settings; viewer can read status, snapshots, HLS, and clips.
- `POST /api/shares` returns a share link path once. Only a hash is stored.
