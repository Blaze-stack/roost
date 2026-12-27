"""Check VicoHome / ADDX .fw packages before they are stored or sent to a camera.

Layout verified on T23ZN-Aiw4211L 1.19.900:
  200-byte header
  recovery ZIP (starts at offset 200)
  upgrade ZIP
"""
from __future__ import annotations

import hashlib
import io
import struct
import zipfile
from pathlib import PurePosixPath

HEADER_LEN = 200
OFF_BUILD_DATE = 0x00
OFF_VERSION = 0x40
OFF_RECOVERY_LEN = 0x80
OFF_UPGRADE_LEN = 0x84
OFF_MAGIC = 0x88
OFF_SYSTEM_BUILD = 0x9C
OFF_FORCE_ALL = 0xA4
OFF_TYPE = 0xA5
FW_MAGIC = 0x11AB6689
FW_TYPE = b"IN6G"
MIN_SIZE, MAX_SIZE = 1_000_000, 16 * 1024 * 1024


class FwValidationError(ValueError):
    """The uploaded bytes are not a valid camera .fw package."""


def _text(blob: bytes, start: int, end: int) -> str:
    raw = blob[start:end].split(b"\0", 1)[0]
    return "".join(c for c in raw.decode("ascii", "replace") if c.isalnum() or c in "._-")[:40]


def validate_fw(data: bytes) -> dict:
    """Return metadata for a plain update package for this camera, or raise FwValidationError."""
    data = bytes(data)
    if not MIN_SIZE <= len(data) <= MAX_SIZE:
        raise FwValidationError("that is not a camera firmware file")
    recovery, upgrade, magic = struct.unpack_from("<III", data, OFF_RECOVERY_LEN)
    if magic != FW_MAGIC or HEADER_LEN + recovery + upgrade != len(data):
        raise FwValidationError("that is not a camera firmware file, or it is damaged")
    if data[OFF_TYPE:OFF_TYPE + 4] != FW_TYPE:
        raise FwValidationError("that firmware is for a different camera")
    if data[OFF_FORCE_ALL]:
        raise FwValidationError("that firmware would overwrite every part of the camera, including the parts it needs to recover")
    for start, size in ((HEADER_LEN, recovery), (HEADER_LEN + recovery, upgrade)):
        try:
            with zipfile.ZipFile(io.BytesIO(data[start:start + size])) as z:
                names = {PurePosixPath(n).name for n in z.namelist()}
        except (zipfile.BadZipFile, ValueError, NotImplementedError):
            raise FwValidationError("that firmware file is damaged") from None
        if data[start:start + 4] != b"PK\3\4":
            raise FwValidationError("that firmware file is damaged")
        if "FW.md5" not in names:
            raise FwValidationError("that firmware file is incomplete")
    return {
        "version": _text(data, OFF_VERSION, OFF_RECOVERY_LEN) or "unknown",
        "build_date": _text(data, OFF_BUILD_DATE, OFF_VERSION),
        "system_build": data[OFF_SYSTEM_BUILD:OFF_SYSTEM_BUILD + 3].hex(),
        "size": len(data),
        "md5": hashlib.md5(data).hexdigest(),
        "sha256": hashlib.sha256(data).hexdigest(),
    }
