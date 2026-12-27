#!/usr/bin/env python3
"""Web firmware builder: validation, remote/local builds, and Docker packaging."""
from __future__ import annotations

import hashlib
import io
import json
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parents[1]
REPO = SERVER_DIR.parent
sys.path.insert(0, str(SERVER_DIR))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import server as srv  # noqa: E402
from fw_builder import BuilderError, build_custom_fw, validate_request  # noqa: E402
from fw_validate import validate_fw  # noqa: E402
from test_ota import ADMIN, OtaServerCase, call, make_fw  # noqa: E402

PASSWORD = "cg121~20"
HEADER_LEN = 200
TOOLS_PRESENT = all(shutil.which(t) for t in ("zip", "unzip", "mksquashfs", "unsquashfs"))


def write_md5_manifest(directory: Path) -> None:
    lines = []
    for path in sorted(directory.iterdir()):
        if path.is_file() and path.name != "FW.md5":
            lines.append("%s  %s" % (hashlib.md5(path.read_bytes()).hexdigest(), path.name))
    (directory / "FW.md5").write_text("\n".join(lines) + "\n", encoding="utf-8")


def make_stock(root: Path, version: str = "1.19.900", system_build: bytes = b"\x19\xe0\x08") -> bytes:
    stage = root / "stock-stage"
    up = stage / "upgrade"
    rec = stage / "recovery_upg"
    up.mkdir(parents=True)
    rec.mkdir(parents=True)
    sysroot = root / "sysroot"
    (sysroot / "bin").mkdir(parents=True)
    (sysroot / "bin" / "dev_app").write_bytes(b"\x7fELF synthetic dev_app\n")
    subprocess.run(
        ["mksquashfs", str(sysroot), str(up / "system.bin"), "-comp", "xz", "-b", "131072",
         "-noappend", "-all-root", "-no-xattrs", "-quiet"],
        check=True,
    )
    for name in ("boot.bin", "uImage.lzo", "rootfs_camera.cpio.lzo", "batcam_mcu.bin"):
        (up / name).write_bytes(name.encode() + b"\x00" * 512)
    write_md5_manifest(up)
    (rec / "recovery.bin").write_bytes(b"recovery" * 64)
    (rec / "VERSION").write_text("synthetic\n", encoding="utf-8")
    write_md5_manifest(rec)
    rec_zip = root / "recovery.zip"
    up_zip = root / "upgrade.zip"
    subprocess.run(["zip", "-q", "-r", "-X", "-P", PASSWORD, str(rec_zip), "recovery_upg"], cwd=stage, check=True)
    subprocess.run(["zip", "-q", "-r", "-X", "-P", PASSWORD, str(up_zip), "upgrade"], cwd=stage, check=True)
    header = bytearray(HEADER_LEN)
    header[0:14] = b"2026.0101.0000"
    ver = version.encode("ascii")
    header[0x40:0x40 + len(ver)] = ver
    struct.pack_into("<I", header, 0x80, rec_zip.stat().st_size)
    struct.pack_into("<I", header, 0x84, up_zip.stat().st_size)
    struct.pack_into("<I", header, 0x88, 0x11AB6689)
    header[0x9C:0x9F] = system_build
    return bytes(header) + rec_zip.read_bytes() + up_zip.read_bytes()


def multipart(fields: dict, file_field: str | None = None, filename: str = "stock.fw", blob: bytes = b"") -> tuple[bytes, str]:
    boundary = "----roostboundary"
    buf = io.BytesIO()
    for key, value in fields.items():
        buf.write(("--%s\r\nContent-Disposition: form-data; name=\"%s\"\r\n\r\n%s\r\n" % (boundary, key, value)).encode())
    if file_field:
        buf.write(
            ("--%s\r\nContent-Disposition: form-data; name=\"%s\"; filename=\"%s\"\r\n"
             "Content-Type: application/octet-stream\r\n\r\n" % (boundary, file_field, filename)).encode()
        )
        buf.write(blob)
        buf.write(b"\r\n")
    buf.write(("--%s--\r\n" % boundary).encode())
    return buf.getvalue(), "multipart/form-data; boundary=%s" % boundary


class BuilderValidationTests(unittest.TestCase):
    def test_remote_url_ok(self):
        spec = validate_request({"mode": "remote", "target": "https://roost.example.com"})
        self.assertEqual(spec["host"], "roost.example.com")
        self.assertEqual(spec["dns"], "1.1.1.1")
        self.assertEqual(spec["ntp"], "pool.ntp.org")

    def test_rejects_http_remote_and_shell_chars(self):
        with self.assertRaises(BuilderError):
            validate_request({"mode": "remote", "target": "http://roost.example.com"})
        with self.assertRaises(BuilderError):
            validate_request({"mode": "remote", "target": "https://roost.example.com;reboot"})
        with self.assertRaises(BuilderError):
            validate_request({"mode": "remote", "target": "192.168.1.20"})

    def test_local_ipv4_and_port(self):
        spec = validate_request({"mode": "local", "target": "192.168.1.20", "port": 8787})
        self.assertEqual(spec["origin"], "http://192.168.1.20:8787")
        with self.assertRaises(BuilderError):
            validate_request({"mode": "local", "target": "roost.example.com"})
        with self.assertRaises(BuilderError):
            validate_request({"mode": "local", "target": "192.168.1.20", "port": 70000})

    def test_dockerfile_copies_builder_assets(self):
        text = (SERVER_DIR / "Dockerfile").read_text(encoding="utf-8")
        for needle in (
            "ota.py", "fw_validate.py", "ota_pb.py", "fw_builder.py",
            "squashfs-tools", "ca-certificates", "openssl",
            "COPY tools /app/tools", "COPY firmware/overlay /app/firmware/overlay",
        ):
            self.assertIn(needle, text)


@unittest.skipUnless(TOOLS_PRESENT, "needs zip, unzip, mksquashfs and unsquashfs")
class BuilderRoundTripTests(unittest.TestCase):
    def test_remote_and_local_builds_validate(self):
        with tempfile.TemporaryDirectory() as tmp:
            stock = make_stock(Path(tmp))
            base = validate_fw(stock)
            remote, remote_info = build_custom_fw(stock, validate_request({
                "mode": "remote", "target": "https://roost.example.com",
            }))
            local, local_info = build_custom_fw(stock, validate_request({
                "mode": "local", "target": "192.168.1.20", "port": 8787,
            }))
            self.assertEqual(validate_fw(remote)["system_build"], remote_info["system_build"])
            self.assertNotEqual(remote_info["system_build"], base["system_build"])
            self.assertNotEqual(local_info["system_build"], base["system_build"])
            self.assertEqual(remote_info["mode"], "remote")
            self.assertEqual(local_info["target"], "http://192.168.1.20:8787")
            self.assertEqual(remote[200:204], b"PK\x03\x04")
            self.assertEqual(struct.unpack_from("<I", remote, 0x88)[0], 0x11AB6689)


@unittest.skipUnless(TOOLS_PRESENT, "needs zip, unzip, mksquashfs and unsquashfs")
class BuilderApiTests(OtaServerCase):
    def test_build_requires_admin(self):
        status, _, _ = self.req("/api/ota/build", "POST", {"mode": "remote", "target": "https://roost.example.com"})
        self.assertEqual(status, 401)

    def test_rejects_bad_input(self):
        status, parsed, _ = self.json("/api/ota/build", "POST", {
            "mode": "remote", "target": "not a host", "firmware_id": "abcd1234",
        }, self.auth)
        self.assertEqual(status, 400)
        self.assertIn("error", parsed)

    def test_remote_upload_build_download_and_store(self):
        with tempfile.TemporaryDirectory() as tmp:
            stock = make_stock(Path(tmp))
        body, ctype = multipart(
            {"mode": "remote", "target": "https://roost.example.com"},
            "file", "stock.fw", stock,
        )
        status, raw, _ = self.req("/api/ota/build", "POST", body, {**self.auth, "Content-Type": ctype}, raw=True)
        parsed = json.loads(raw.decode())
        self.assertEqual(status, 200, parsed)
        fw = parsed["firmware"]
        self.assertEqual(fw["mode"], "remote")
        self.assertEqual(fw["target"], "https://roost.example.com")
        self.assertEqual(fw["base_version"], "1.19.900")
        self.assertTrue(fw["system_build"])
        dl, blob, headers = self.req("/api/ota/firmware/%s/file" % fw["id"], headers=self.auth)
        self.assertEqual(dl, 200)
        info = validate_fw(blob)
        self.assertEqual(info["md5"], fw["md5"])
        denied, _, _ = self.req("/api/ota/firmware/%s/file" % fw["id"])
        self.assertEqual(denied, 401)

    def test_local_build_from_stored_firmware(self):
        with tempfile.TemporaryDirectory() as tmp:
            stock = make_stock(Path(tmp), system_build=b"\x19\xe0\x08")
        status, stored, _ = self.req(
            "/api/ota/firmware", "POST", stock,
            {**self.auth, "Content-Type": "application/octet-stream", "X-Firmware-Filename": "stock.fw"},
            raw=True,
        )
        self.assertEqual(status, 200, stored)
        fw_id = json.loads(stored.decode())["firmware"]["id"]
        status, parsed, _ = self.json("/api/ota/build", "POST", {
            "mode": "local", "target": "10.0.0.8", "port": 8787, "firmware_id": fw_id,
        }, self.auth)
        self.assertEqual(status, 200, parsed)
        self.assertEqual(parsed["firmware"]["mode"], "local")
        self.assertEqual(parsed["firmware"]["target"], "http://10.0.0.8:8787")
        self.assertNotEqual(parsed["firmware"]["system_build"], "19e008")


if __name__ == "__main__":
    unittest.main()
