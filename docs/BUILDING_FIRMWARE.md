# Building the local firmware overlay from your own stock firmware

> **Superseded.** Use [CAMERA_CONNECTION.md](CAMERA_CONNECTION.md) and `tools/build_roost_fw.py`. The overlay
> below never starts: nothing calls it at boot, and `local_agent.sh` uses programs the camera does not
> have (`sed`, `awk`, `wget`, `nc`). The updater also skips it, because the build numbers in its header
> match stock ("system same version"). The boot scripts have since been decoded: `rootfs_camera.cpio.lzo`
> is LZMA matches and literals without the range coder, a format the Ingenic chip unpacks in hardware.

This repository does **not** contain VicoHome firmware. You supply the stock
`.fw` for your own camera (for example one downloaded with `tools/fetch_ota.py`,
or captured from your own device).

The layout was verified on stock firmware **1.19.900** for the
**T23ZN-Aiw4211L** platform (camera model **CG625-BD2-W5K1**). Other models or
versions may use a different layout. Never flash firmware built for a different
model variant.

## Requirements

- Python 3.9+
- `squashfs-tools` (`mksquashfs`, `unsquashfs`), `zip`, `unzip`
- Optional: `bkcrack` if you need to recover the archive password for a firmware
  version that uses a different one (<https://github.com/kimci86/bkcrack>)

```bash
sudo apt-get install squashfs-tools zip unzip python3
```

## Stock package layout

```
200-byte header
recovery_upg/   ZipCrypto-encrypted ZIP (recovery.bin, VERSION, FW.md5)
upgrade/        ZipCrypto-encrypted ZIP (boot, kernel, rootfs, system.bin,
                MCU, BLE and sensor images, FW.md5)
```

`system.bin` is an XZ-compressed SquashFS image and is the only part the overlay
changes. `rootfs_camera.cpio.lzo` and `uImage.lzo` use a vendor block wrapper and
are copied byte-for-byte.

## 1. Inspect and unpack

```bash
python3 tools/vico_fw_tool.py inspect stock.fw
python3 tools/build_local_fw.py unpack stock.fw --out-dir work/unpacked
```

If decryption fails, your firmware version may use a different archive password.
Pass `--zip-password` or set `VICO_FW_ZIP_PASSWORD`. `tools/vico_fw_tool.py crack`
wraps `bkcrack` for known-plaintext recovery.

## 2. Check the packer with a stock round-trip

```bash
python3 tools/build_local_fw.py build stock.fw --stock-roundtrip
```

This repacks your stock firmware without changes and verifies every `FW.md5`
entry after extraction. The output is not byte-identical to the original because
the upgrade archive is re-compressed, but the contents are verified.

## 3. Build the Dropbear SSH server (optional)

The overlay supports a static, public-key-only Dropbear SSH server. The binary is
not distributed here; build it yourself for MIPS little-endian:

```bash
sudo apt-get install gcc-mipsel-linux-gnu
curl -LO https://dropbear.nl/mirror/releases/dropbear-2024.86.tar.bz2
tar xf dropbear-2024.86.tar.bz2 && cd dropbear-2024.86
cat > localoptions.h <<'OPTS'
#define DROPBEAR_SVR_PASSWORD_AUTH 0
#define DROPBEAR_SVR_PAM_AUTH 0
#define DROPBEAR_CLI_PASSWORD_AUTH 0
OPTS
./configure --host=mipsel-linux-gnu --disable-zlib --disable-lastlog \
  --disable-utmp --disable-wtmp --disable-loginfunc --disable-pututline \
  --disable-pututxline CC=mipsel-linux-gnu-gcc
make -j"$(nproc)" PROGRAMS="dropbear dropbearkey" STATIC=1
file dropbear    # should say: ELF 32-bit ... MIPS ... statically linked
```

Dropbear is MIT-licensed; keep its license notice if you redistribute a binary you built.

Dropbear reads authorized keys from `~/.ssh/authorized_keys` of the login user.
Plan how that file gets onto the camera (for example over the SD-card telnet
session) before relying on SSH. Password login is disabled in the configuration above.

## 4. Configure and build the overlay

Edit `firmware/overlay/system/local/local.conf.example` so `server=` points at the
machine running the local server. The build copies it to `local.conf` inside the image.

```bash
python3 tools/build_local_fw.py build stock.fw \
  --dropbear ../dropbear-2024.86/dropbear \
  --out-dir build/out
```

The build:

- extracts your stock `system.bin`, adds `system/local/dropbear`,
  `system/local/local_agent.sh` and `system/local/local.conf`, and rebuilds it as
  XZ SquashFS with the stock settings (block size 131072, all root);
- leaves every stock file in `system.bin` unchanged and copies boot, kernel,
  rootfs, recovery, MCU, sub-MCU, BLE and sensor images byte-for-byte;
- regenerates `upgrade/FW.md5`, re-encrypts the upgrade archive, updates the
  header lengths, then extracts the result again and verifies it;
- checks `system.bin` against the partition size;
- writes `<name>_local.fw` and a JSON report. Nothing is flashed.

## What the overlay contains

| File | Purpose |
| --- | --- |
| `system/local/dropbear` | Static MIPS little-endian SSH server, public-key auth only (you build it) |
| `system/local/local_agent.sh` | Periodically posts wake reason, RSSI and uptime to `POST /api/events` on the local server |
| `system/local/local.conf` | Local server address, port and interval |

## Known limitation: boot hook not confirmed

Normal boot scripts are in `rootfs_camera.cpio.lzo`, which uses a vendor
hardware-compression wrapper that has not been decoded. Until a boot hook is
confirmed, the files under `/system/local` will not start on their own. Use the
[zero-flash SD card method](ZERO_FLASH_SDCARD.md) to get RTSP and telnet first,
and inspect the live boot scripts before flashing.

## Flashing warning

Flashing modified firmware can brick a camera, and a firmware image for a
different CG625 variant can have different sensors, GPIOs or flash partitions.
The stock update paths (SD card `upgrade.fw` / `debug_upgrade.fw`, and the
recovery updater) are documented in [NATIVE_FEATURES.md](NATIVE_FEATURES.md).
Do not flash until you have a tested recovery path.
