# Zero-flash microSD test: stock RTSP, telnet, and stay-awake

The stock VicoHome firmware on the T23ZN-Aiw4211L platform contains a built-in
RTSP server and a "hardware test" mode that is switched on by a plain text file
on the microSD card. This lets you get a local RTSP stream **without flashing
anything**, and it is the recommended first step before considering the custom
firmware overlay.

An example file is included at [`firmware/sdcard/hardware_test.conf`](../firmware/sdcard/hardware_test.conf).

## Example config

```ini
[hardware_test]
longlive=1
telnet=0
rtsp=1
```

| Key | Effect |
| --- | --- |
| `longlive=1` | Keeps the main SoC awake instead of sleeping between events, so RTSP stays reachable. Uses more battery. |
| `telnet=1` | Starts the BusyBox `telnetd` so you can inspect the running system over the LAN. |
| `rtsp=1` | Starts the built-in RTSP server. |

These key names were found as strings in the stock `dev_app` of firmware 1.19.900,
along with the log line `sdcard mounted hardware test cfg exist!`.

## Steps

1. Format a spare microSD card as FAT32. This erases it, including any recordings.
2. Copy `hardware_test.conf` to the **root** of the card.
3. Insert the card while the camera is running stock firmware (tested layout: 1.19.900).
4. Find the camera's IP address in your router or DHCP leases.
5. Open the streams:
   - `rtsp://<camera-ip>/MainStream` (2304x1296 on this model)
   - `rtsp://<camera-ip>/SubStream` (lower resolution)
6. Point Home Assistant, Frigate, VLC, or the local server's HLS option at those URLs.

To watch it in Roost, open **Camera Settings > Live Video** and enter the camera's IP
address. Roost reconnects by itself when the camera drops off and comes back. If the
router gives the camera a new address, update it there.

The codec may be H.264 or H.265 depending on the encoder mode.

## Going back

Remove the card (or delete the file) to return to normal stock behavior. The file
does not install firmware and does not start an OTA update.

## Security notes

- `telnet=1` opens an unauthenticated root shell on your LAN. The example leaves it
  off. Turn it on only on a trusted network while you are inspecting the camera.
- Never copy a `.fw` file or `UPDATE.zip` to the card. The stock updater can flash those.
- Blocking the camera from the internet at your router makes it fully local, but it
  also stops the VicoHome app and anything that relies on the VicoHome cloud.
- `longlive=1` disables the normal battery-saving sleep cycle while the card is inserted.

## Why this matters for the custom firmware

The custom overlay adds files under `/system/local`, but the normal boot scripts
live in `rootfs_camera.cpio.lzo`, which uses a vendor hardware-compression wrapper
that has not been decoded yet. With telnet enabled from the SD card you can inspect
the live boot scripts on the camera before deciding whether to flash anything.
