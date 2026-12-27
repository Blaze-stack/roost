"""Lightweight protobuf wire codec for camera OTA messages.

The camera firmware speaks package tutorial:
  PbOtaRequest / PbOtaRequestResponse
  PbOtaSuccess / PbOtaSuccessResponse
  PbOtaFinish / PbOtaFinishResponse

No protoc build is required. Field numbers follow the usual proto3 order of
the JSON names the same messages already use.
"""
from __future__ import annotations

# Request / telemetry
OTA_REQUEST_FIELDS = {
    1: ("serialNumber", "str"),
    2: ("firmwareId", "str"),
    3: ("version", "str"),
    4: ("modelNo", "str"),
}
OTA_SUCCESS_FIELDS = {
    1: ("serialNumber", "str"),
    2: ("otaId", "str"),
    3: ("firmwareId", "str"),
}
OTA_FINISH_FIELDS = {
    1: ("version", "str"),
    2: ("gitSha", "str"),
    3: ("mcuVersion", "str"),
    4: ("result", "int"),
    5: ("otaId", "str"),
    6: ("otaUpgradeType", "int"),
    7: ("serialNumber", "str"),
}

# Responses
OTA_REQUEST_RESPONSE_FIELDS = {
    1: ("result", "int"),
    2: ("msg", "str"),
    3: ("needOta", "bool"),
    4: ("newestFirmwareId", "str"),
    5: ("url", "str"),
    6: ("md5", "str"),
    7: ("size", "int"),
    8: ("version", "str"),
}
OTA_SUCCESS_RESPONSE_FIELDS = {
    1: ("result", "int"),
    2: ("msg", "str"),
}
OTA_FINISH_RESPONSE_FIELDS = {
    1: ("result", "int"),
    2: ("msg", "str"),
}


def _varint(n: int) -> bytes:
    n = int(n) & ((1 << 64) - 1)
    out = bytearray()
    while n > 0x7F:
        out.append((n & 0x7F) | 0x80)
        n >>= 7
    out.append(n & 0x7F)
    return bytes(out)


def _read_varint(buf: bytes, i: int) -> tuple[int, int]:
    shift = 0
    n = 0
    while i < len(buf):
        b = buf[i]
        i += 1
        n |= (b & 0x7F) << shift
        if not (b & 0x80):
            return n, i
        shift += 7
        if shift > 63:
            break
    raise ValueError("truncated varint")


def encode_message(values: dict, fields: dict[int, tuple[str, str]]) -> bytes:
    out = bytearray()
    by_name = {name: (num, kind) for num, (name, kind) in fields.items()}
    for name, value in values.items():
        if name not in by_name or value is None or value == "":
            continue
        num, kind = by_name[name]
        if kind == "str":
            raw = str(value).encode("utf-8")
            out += _varint((num << 3) | 2)
            out += _varint(len(raw))
            out += raw
        elif kind == "bool":
            out += _varint((num << 3) | 0)
            out += _varint(1 if value else 0)
        else:
            out += _varint((num << 3) | 0)
            out += _varint(int(value))
    return bytes(out)


def decode_message(buf: bytes, fields: dict[int, tuple[str, str]]) -> dict:
    i = 0
    out: dict = {}
    extras: list[str] = []
    while i < len(buf):
        key, i = _read_varint(buf, i)
        num, wire = key >> 3, key & 7
        if wire == 0:
            val, i = _read_varint(buf, i)
            if num in fields:
                name, kind = fields[num]
                out[name] = bool(val) if kind == "bool" else int(val)
        elif wire == 2:
            length, i = _read_varint(buf, i)
            raw = buf[i:i + length]
            i += length
            if num in fields and fields[num][1] == "str":
                out[fields[num][0]] = raw.decode("utf-8", "replace")
            else:
                try:
                    extras.append(raw.decode("utf-8"))
                except UnicodeDecodeError:
                    pass
        elif wire == 1:
            i += 8
        elif wire == 5:
            i += 4
        else:
            raise ValueError("unsupported protobuf wire type")
    if extras and "serialNumber" not in out:
        for item in extras:
            if item.isalnum() and 6 <= len(item) <= 64:
                out["serialNumber"] = item
                break
    return out


def encode_ota_request(values: dict) -> bytes:
    return encode_message(values, OTA_REQUEST_FIELDS)


def decode_ota_request(buf: bytes) -> dict:
    return decode_message(buf, OTA_REQUEST_FIELDS)


def encode_ota_request_response(values: dict) -> bytes:
    return encode_message(values, OTA_REQUEST_RESPONSE_FIELDS)


def decode_ota_request_response(buf: bytes) -> dict:
    return decode_message(buf, OTA_REQUEST_RESPONSE_FIELDS)


def encode_ota_success(values: dict) -> bytes:
    return encode_message(values, OTA_SUCCESS_FIELDS)


def decode_ota_success(buf: bytes) -> dict:
    return decode_message(buf, OTA_SUCCESS_FIELDS)


def encode_ota_success_response(values: dict) -> bytes:
    return encode_message(values, OTA_SUCCESS_RESPONSE_FIELDS)


def decode_ota_success_response(buf: bytes) -> dict:
    return decode_message(buf, OTA_SUCCESS_RESPONSE_FIELDS)


def encode_ota_finish(values: dict) -> bytes:
    return encode_message(values, OTA_FINISH_FIELDS)


def decode_ota_finish(buf: bytes) -> dict:
    return decode_message(buf, OTA_FINISH_FIELDS)


def encode_ota_finish_response(values: dict) -> bytes:
    return encode_message(values, OTA_FINISH_RESPONSE_FIELDS)


def decode_ota_finish_response(buf: bytes) -> dict:
    return decode_message(buf, OTA_FINISH_RESPONSE_FIELDS)


def looks_like_protobuf(buf: bytes, content_type: str = "") -> bool:
    ctype = (content_type or "").lower()
    if "json" in ctype:
        return False
    if "protobuf" in ctype or "octet-stream" in ctype:
        return bool(buf) and buf[:1] not in (b"{", b"[")
    return bool(buf) and buf[:1] not in (b"{", b"[", b"")
