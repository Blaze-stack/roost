"""Build a custom VicoHome .fw from a user-supplied stock image.

Remote mode points the camera at a public HTTPS hostname. Local mode keeps
traffic on a LAN IPv4 address. Inputs are validated strictly; subprocess
arguments are always passed as lists.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import ipaddress
import os
import re
import secrets
import shutil
import struct
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlparse

from fw_validate import FwValidationError, validate_fw

HEADER_LEN = 200
OFF_SYSTEM_BUILD = 0x9C
OFF_MAGIC = 0x88
FW_MAGIC = 0x11AB6689
SAFE_HOST = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?$")
SAFE_NAME = re.compile(r"^[A-Za-z0-9._-]{1,180}$")
PEM_BLOCK = re.compile(
    r"-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----",
    re.DOTALL,
)

HERE = Path(__file__).resolve().parent
def repo_root() -> Path:
    env = os.environ.get("ROOST_REPO") or ""
    candidates = [Path(env)] if env else []
    candidates.extend([HERE.parent, Path("/app"), HERE])
    for root in candidates:
        if root and (root / "tools" / "build_local_fw.py").is_file() and (root / "firmware" / "overlay").is_dir():
            return root
    raise FileNotFoundError("firmware tools and overlay are not installed")


def _tools():
    root = repo_root()
    tools = str(root / "tools")
    if tools not in sys.path:
        sys.path.insert(0, tools)
    import build_local_fw as blf  # noqa: WPS433
    return root, blf


class BuilderError(ValueError):
    """The firmware build request is invalid or the build failed."""


def _port(value, default: int) -> int:
    if value in (None, ""):
        return default
    try:
        port = int(value)
    except (TypeError, ValueError) as exc:
        raise BuilderError("port must be an integer") from exc
    if port < 1 or port > 65535:
        raise BuilderError("port must be between 1 and 65535")
    return port


def parse_remote_target(raw: str) -> tuple[str, int, str]:
    text = (raw or "").strip()
    if not text or len(text) > 253:
        raise BuilderError("enter a public HTTPS URL or hostname")
    if any(ch in text for ch in " \t\r\n;|&$`\\\"'<>()"):
        raise BuilderError("hostname contains invalid characters")
    if "://" not in text:
        text = "https://" + text
    parts = urlparse(text)
    if parts.scheme != "https":
        raise BuilderError("remote mode requires an https:// URL")
    if parts.username or parts.password or parts.query or parts.fragment:
        raise BuilderError("enter only the hostname or https origin")
    if parts.path not in ("", "/"):
        raise BuilderError("enter only the hostname or https origin")
    host = (parts.hostname or "").lower()
    if not host or not SAFE_HOST.fullmatch(host) or ".." in host:
        raise BuilderError("hostname is not valid")
    try:
        ipaddress.IPv4Address(host)
    except ValueError:
        pass
    else:
        raise BuilderError("remote mode needs a hostname, not a LAN IP")
    port = parts.port or 443
    if port < 1 or port > 65535:
        raise BuilderError("port must be between 1 and 65535")
    origin = "https://%s" % host if port == 443 else "https://%s:%d" % (host, port)
    return host, port, origin


def parse_local_target(raw: str, port_value=None) -> tuple[str, int, str]:
    text = (raw or "").strip()
    if not text:
        raise BuilderError("enter the local LAN IPv4 address")
    if any(ch in text for ch in " \t\r\n;|&$`\\\"'<>()/"):
        raise BuilderError("LAN address contains invalid characters")
    host = text
    port = _port(port_value, 8787)
    if ":" in text:
        host, _, port_s = text.partition(":")
        port = _port(port_s, port)
    try:
        ipaddress.IPv4Address(host)
    except ValueError as exc:
        raise BuilderError("local mode needs a valid IPv4 address") from exc
    origin = "http://%s:%d" % (host, port)
    return host, port, origin


def validate_ca_pem(pem: str) -> str:
    text = (pem or "").strip()
    if not text:
        return ""
    if len(text) > 64 * 1024:
        raise BuilderError("custom CA is too large")
    blocks = PEM_BLOCK.findall(text)
    if not blocks:
        raise BuilderError("custom CA must be PEM certificates")
    return "\n".join(blocks) + "\n"


def validate_dns(value: str, default: str) -> str:
    text = (value or default).strip() or default
    try:
        ipaddress.IPv4Address(text)
    except ValueError as exc:
        raise BuilderError("DNS must be an IPv4 address") from exc
    return text


def validate_ntp(value: str, default: str) -> str:
    text = (value or default).strip() or default
    if not SAFE_HOST.fullmatch(text) or ".." in text:
        raise BuilderError("NTP host is not valid")
    return text


def validate_request(data: dict) -> dict:
    if not isinstance(data, dict):
        raise BuilderError("build request must be an object")
    mode = str(data.get("mode") or "").strip().lower()
    if mode not in ("remote", "local"):
        raise BuilderError("mode must be remote or local")
    filename = str(data.get("filename") or "stock.fw")
    if filename and not SAFE_NAME.fullmatch(Path(filename).name):
        raise BuilderError("filename is not safe")
    firmware_id = str(data.get("firmware_id") or "").strip()
    if firmware_id and not re.fullmatch(r"[A-Za-z0-9]{8,32}", firmware_id):
        raise BuilderError("firmware id is not valid")
    if mode == "remote":
        host, port, origin = parse_remote_target(str(data.get("target") or data.get("url") or ""))
        dns = validate_dns(str(data.get("dns") or ""), "1.1.1.1")
        ntp = validate_ntp(str(data.get("ntp") or ""), "pool.ntp.org")
        scheme = "https"
    else:
        host, port, origin = parse_local_target(str(data.get("target") or data.get("ip") or ""), data.get("port"))
        dns = ""
        ntp = validate_ntp(str(data.get("ntp") or ""), "pool.ntp.org") if data.get("ntp") else ""
        scheme = "http"
    return {
        "mode": mode,
        "host": host,
        "port": port,
        "origin": origin,
        "scheme": scheme,
        "dns": dns,
        "ntp": ntp,
        "ca_pem": validate_ca_pem(str(data.get("ca_pem") or "")),
        "filename": Path(filename).name or "stock.fw",
        "firmware_id": firmware_id,
    }


def _unique_system_build(original: bytes) -> bytes:
    original = (original or b"\x00\x00\x00")[:3].ljust(3, b"\x00")
    for _ in range(32):
        candidate = secrets.token_bytes(3)
        if candidate != original and candidate != b"\x00\x00\x00":
            return candidate
    raise BuilderError("could not allocate a unique system_build")


def _write_overlay(spec: dict, dest: Path) -> None:
    root, _blf = _tools()
    src = root / "firmware" / "overlay"
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(src, dest, symlinks=True)
    local = dest / "system" / "local"
    local.mkdir(parents=True, exist_ok=True)
    example = local / "local.conf.example"
    if example.is_file():
        example.unlink()
    conf = [
        "mode=%s" % spec["mode"],
        "host=%s" % spec["host"],
        "port=%s" % spec["port"],
        "scheme=%s" % spec["scheme"],
        "dns=%s" % spec["dns"],
        "ntp=%s" % spec["ntp"],
        "origin=%s" % spec["origin"],
    ]
    (local / "cloud.conf").write_text("\n".join(conf) + "\n", encoding="utf-8")
    (local / "local.conf").write_text(
        "server=%s\nport=%s\ninterval=30\n" % (spec["host"], spec["port"] if spec["mode"] == "local" else 443),
        encoding="utf-8",
    )
    boot = local / "cloud_boot.sh"
    if boot.is_file():
        boot.chmod(boot.stat().st_mode | 0o111)
    agent = local / "local_agent.sh"
    if agent.is_file():
        agent.chmod(agent.stat().st_mode | 0o111)
    if spec["ca_pem"]:
        (local / "custom_ca.pem").write_text(spec["ca_pem"], encoding="utf-8")
    elif spec["mode"] == "local":
        # Local HTTP does not need public roots; keep the stock trust store.
        certs = local / "certs"
        if certs.is_dir() and not spec["ca_pem"]:
            pass


def build_custom_fw(stock: bytes, spec: dict) -> tuple[bytes, dict]:
    if not stock or len(stock) <= HEADER_LEN:
        raise BuilderError("stock firmware is too small")
    if stock[HEADER_LEN:HEADER_LEN + 4] != b"PK\x03\x04":
        raise BuilderError("stock firmware is missing the ZIP header")
    root, blf = _tools()
    work = Path(tempfile.mkdtemp(prefix="roost-fw-build-"))
    try:
        stock_path = work / "stock.fw"
        stock_path.write_bytes(stock)
        overlay = work / "overlay"
        _write_overlay(spec, overlay)
        out_dir = work / "out"
        out_dir.mkdir()
        args = argparse.Namespace(
            stock=str(stock_path),
            unpacked="",
            out_dir=str(out_dir),
            overlay=str(overlay),
            dropbear="",
            stock_roundtrip=False,
            out_name="custom.fw",
            zip_password="",
        )
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                rc = blf.build(args)
        except SystemExit as exc:
            raise BuilderError(str(exc) or "firmware build failed") from exc
        if rc:
            raise BuilderError("firmware build failed")
        produced = (out_dir / "custom.fw").read_bytes()
        header = bytearray(produced[:HEADER_LEN])
        original_build = bytes(header[OFF_SYSTEM_BUILD:OFF_SYSTEM_BUILD + 3])
        new_build = _unique_system_build(original_build)
        header[OFF_SYSTEM_BUILD:OFF_SYSTEM_BUILD + 3] = new_build
        struct.pack_into("<I", header, OFF_MAGIC, FW_MAGIC)
        built = bytes(header) + produced[HEADER_LEN:]
        try:
            info = validate_fw(built)
        except FwValidationError as exc:
            raise BuilderError("built firmware failed validation: %s" % exc) from exc
        info.update({
            "mode": spec["mode"],
            "target": spec["origin"],
            "base_version": _ascii_version(stock),
            "system_build": info["system_build"],
        })
        return built, info
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _ascii_version(stock: bytes) -> str:
    raw = stock[0x40:0x80].split(b"\x00", 1)[0]
    try:
        return raw.decode("ascii").strip()
    except UnicodeDecodeError:
        return ""
