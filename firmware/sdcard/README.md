Staged SD-card test only. Do not flash.

Copy hardware_test.conf to the root of a FAT32 SD card and insert it while the camera is running stock 1.19.900. The stock app looks for hardware_test.conf when the SD card mounts ("sdcard mounted hardware test cfg exist!").

Keys present in dev_app:
  [hardware_test]
  longlive=1   keep the SoC awake so RTSP can be reached
  telnet=0     1 starts busybox telnetd: a root shell with no password, so only for inspecting
  rtsp=1       start the built-in RTSP server

Expected RTSP paths from dev_app SDP:
  rtsp://<camera-ip>/MainStream
  rtsp://<camera-ip>/SubStream
Main stream is 2304x1296. Codec may be H.264 or H.265 depending on encoder mode.

This file does not install firmware and does not start an OTA.
Remove the card to return to normal stock behavior.

Full guide: ../../docs/ZERO_FLASH_SDCARD.md
