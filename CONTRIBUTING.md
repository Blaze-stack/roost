# Contributing

Thanks for helping make VicoHome cameras work locally.

## Ground rules

- **Never commit vendor firmware or binaries.** No `.fw` files, `boot.bin`,
  `uImage.lzo`, `rootfs_camera.cpio.lzo`, `system.bin`, `batcam_mcu.bin`, other MCU,
  BLE or sensor images, vendor apps such as `dev_app`, decompiled APK sources, or
  prebuilt Dropbear binaries. Describe how to obtain or build them instead.
- **Never commit personal data or secrets.** No camera serial numbers, account
  emails, tokens, passwords, cookies, private domains, or real LAN addresses.
  Use placeholders such as `192.168.1.100`, `example.com`, and `YOUR_CAMERA_SERIAL`.
- **Do not flash cameras as part of a pull request test.** Offline verification
  (unpack, round-trip, `FW.md5` checks) is enough.
- Keep native camera behavior intact: changes to the firmware should only add
  files, never modify or remove stock ones.

## Development

```bash
sudo apt-get install squashfs-tools zip unzip python3
python3 -m unittest discover -s tests -v
cd server && python3 -m unittest discover -s tests -v
```

The server uses only the Python standard library. Please add or update tests for
behavior changes.

## Pull requests

1. Fork the repository and create a branch.
2. Make your change and run both test suites.
3. Run the sanitization checks described below.
4. Open a pull request describing what changed and how you tested it.

Before submitting, check for firmware blobs and personal data:

```bash
find . -path ./.git -prune -o -type f \( -name '*.fw' -o -name '*.bin' -o -name '*.lzo' -o -name '*.apk' \) -print
grep -rnIE '(password|token|secret)\s*[:=]\s*["'\''][^"'\'']+' --exclude-dir=.git .
```

## Reporting bugs

Open an issue with the camera model, stock firmware version, and steps to
reproduce. Remove serial numbers, IPs you consider private, and credentials from
logs before posting.
