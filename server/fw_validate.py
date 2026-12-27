"""Validate VicoHome / ADDX .fw packages before they can be stored or deployed.

Layout verified on T23ZN-Aiw4211L 1.19.900:
  200-byte header
  recovery ZIP (starts at offset 200 with PK\\x03\\x04)
  upgrade ZIP
"""
from __future__ import annotations

import hashlib
import struct

HEADER_LEN = 200
OFF_BUILD_DATE = 0x00
OFF_VERSION = 0x40
OFF_RECOVERY_LEN = 0x80
OFF_UPGRADE_LEN = 0x84
OFF_MAGIC = 0x88
OFF_SYSTEM_BUILD = 0x9C
FW_MAGIC = 0x11AB6689
PK_MAGIC = b"PK\x03\x04"


class FwValidationError(ValueError):
    """The uploaded bytes are not a valid camera .fw package."""


def _ascii_field(blob: bytes, start: int, end: int) -> str:
    raw = blob[start:end].split(b"\x00", 1)[0]
    try:
        return raw.decode("ascii").strip()
    except UnicodeDecodeError as exc:
        raise FwValidationError("firmware header is not ASCII") from exc


def validate_fw(blob: bytes) -> dict:
    """Return metadata for a valid .fw, or raise FwValidationError."""
    if not isinstance(blob, (bytes, bytearray)):
        raise FwValidationError("firmware must be bytes")
    data = bytes(blob)
    size = len(data)
    if size <= HEADER_LEN:
        raise FwValidationError("firmware is too small")
    if data[HEADER_LEN:HEADER_LEN + 4] != PK_MAGIC:
        raise FwValidationError("firmware is missing the ZIP header at offset 200")
    magic = struct.unpack_from("<I", data, OFF_MAGIC)[0]
    if magic != FW_MAGIC:
        raise FwValidationError("firmware header magic is invalid")
    rec_len = struct.unpack_from("<I", data, OFF_RECOVERY_LEN)[0]
    up_len = struct.unpack_from("<I", data, OFF_UPGRADE_LEN)[0]
    if HEADER_LEN + rec_len + up_len != size:
        raise FwValidationError("firmware archive lengths do not match file size")
    if rec_len < 4 or up_len < 4:
        raise FwValidationError("firmware archives are truncated")
    version = _ascii_field(data, OFF_VERSION, OFF_RECOVERY_LEN)
    build_date = _ascii_field(data, OFF_BUILD_DATE, OFF_VERSION)
    system_build = data[OFF_SYSTEM_BUILD:OFF_SYSTEM_BUILD + 3].hex()
    return {
        "version": version,
        "build_date": build_date,
        "system_build": system_build,
        "size": size,
        "md5": hashlib.md5(data).hexdigest(),
        "sha256": hashlib.sha256(data).hexdigest(),
        "recovery_len": rec_len,
        "upgrade_len": up_len,
    }
