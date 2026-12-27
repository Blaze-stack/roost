#!/bin/sh
# Builds server/camera_files/roost/roost-agent with stock clang + lld. No MIPS toolchain or libc needed.
# usage: build.sh path/to/mbedtls   (git clone --depth 1 -b v3.6.8 https://github.com/Mbed-TLS/mbedtls)
set -e
M=$(cd "${1:?usage: build.sh path/to/mbedtls}" && pwd)
cd "$(dirname "$0")"
OUT=../../server/camera_files/roost/roost-agent
mkdir -p "$(dirname "$OUT")"
clang --target=mipsel-linux-gnu -march=mips32r2 -msoft-float -mno-abicalls -fno-pic -G0 \
  -Os -ffreestanding -fno-builtin -fno-stack-protector -fno-unwind-tables -fno-asynchronous-unwind-tables \
  -ffunction-sections -fdata-sections -nostdlibinc -Ilibc -I. -I"$M/include" -I"$M/library" \
  -DMBEDTLS_CONFIG_FILE='"roost_mbedtls.h"' -Wall -Wextra -nostdlib -static -fuse-ld=lld \
  -Wl,-e,__start -Wl,--gc-sections -Wl,-s -Wl,--build-id=none -Wl,-z,max-page-size=4096 \
  -o "$OUT" roost_agent.c tiny.c "$M"/library/*.c
ls -l "$OUT"
