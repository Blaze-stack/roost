#!/usr/bin/env python3
"""Offline test for tools/build_local_fw.py using a synthetic stock-style .fw.

Builds a fake package with the same container layout as the vendor firmware
(200-byte header + recovery_upg/ and upgrade/ ZipCrypto archives, with a
SquashFS system.bin), then checks unpack, stock round-trip, and overlay build.
No vendor firmware is needed.
"""
import hashlib
import json
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TOOL = REPO / "tools" / "build_local_fw.py"
PASSWORD = "cg121~20"
HEADER_LEN = 200

TOOLS_PRESENT = all(shutil.which(t) for t in ("zip", "unzip", "mksquashfs", "unsquashfs"))


def md5(path: Path) -> str:
    return hashlib.md5(path.read_bytes()).hexdigest()


def write_md5_manifest(directory: Path) -> None:
    lines = [f"{md5(p)}  {p.name}" for p in sorted(directory.iterdir()) if p.is_file() and p.name != "FW.md5"]
    (directory / "FW.md5").write_text("\n".join(lines) + "\n", encoding="utf-8")


def make_stock(root: Path) -> Path:
    stage = root / "stock-stage"
    up = stage / "upgrade"
    rec = stage / "recovery_upg"
    up.mkdir(parents=True)
    rec.mkdir(parents=True)

    sysroot = root / "sysroot"
    (sysroot / "bin").mkdir(parents=True)
    (sysroot / "bin" / "dev_app").write_bytes(b"\x7fELF synthetic dev_app\n")
    (sysroot / "bin" / "dev_app").chmod(0o755)
    (sysroot / "audio").mkdir()
    (sysroot / "audio" / "hello.aac").write_bytes(b"aac" * 100)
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
    header[0x40:0x45] = b"0.0.0"
    struct.pack_into("<I", header, 0x80, rec_zip.stat().st_size)
    struct.pack_into("<I", header, 0x84, up_zip.stat().st_size)
    stock = root / "synthetic_stock.fw"
    stock.write_bytes(bytes(header) + rec_zip.read_bytes() + up_zip.read_bytes())
    return stock


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(TOOL), *args], capture_output=True, text=True)


@unittest.skipUnless(TOOLS_PRESENT, "needs zip, unzip, mksquashfs and unsquashfs")
class BuildLocalFwTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.stock = make_stock(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_unpack(self):
        out = self.root / "unpacked"
        r = run("unpack", str(self.stock), "--out-dir", str(out))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        info = json.loads(r.stdout)
        self.assertTrue(info["fw_md5_ok"])
        self.assertEqual(info["system_root_files"], 2)
        self.assertTrue((out / "upgrade" / "system.bin").is_file())
        self.assertTrue((out / "recovery_upg" / "recovery.bin").is_file())
        self.assertTrue((out / "system_root" / "bin" / "dev_app").is_file())

    def test_wrong_password_fails_cleanly(self):
        r = run("unpack", str(self.stock), "--out-dir", str(self.root / "bad"), "--zip-password", "wrong")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("could not decrypt", r.stderr + r.stdout)

    def test_stock_roundtrip_keeps_contents(self):
        out = self.root / "rt"
        r = run("build", str(self.stock), "--stock-roundtrip", "--out-dir", str(out))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        report = json.loads(r.stdout)
        self.assertEqual(report["mode"], "stock-roundtrip")
        self.assertEqual(report["system"]["added"], [])
        a = out / "unpacked" / "upgrade" / "system.bin"
        b = out / "verify" / "upgrade" / "upgrade" / "system.bin"
        self.assertEqual(md5(a), md5(b))

    def test_overlay_adds_only_local_files(self):
        out = self.root / "local"
        fake_dropbear = self.root / "dropbear"
        fake_dropbear.write_bytes(b"\x7fELF synthetic dropbear")
        r = run("build", str(self.stock), "--out-dir", str(out), "--dropbear", str(fake_dropbear))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        report = json.loads(r.stdout)
        self.assertEqual(report["mode"], "overlay")
        self.assertEqual(
            sorted(report["system"]["added"]),
            ["system/local/dropbear", "system/local/local.conf", "system/local/local_agent.sh"],
        )
        self.assertTrue(report["kernel_rootfs_boot_mcu_unchanged"])
        self.assertFalse(report["flashed"])

        extracted = self.root / "extracted"
        subprocess.run(["unsquashfs", "-q", "-d", str(extracted),
                        str(out / "verify" / "upgrade" / "upgrade" / "system.bin")], check=True)
        # Stock files survive untouched.
        self.assertEqual((extracted / "bin" / "dev_app").read_bytes(), b"\x7fELF synthetic dev_app\n")
        self.assertEqual((extracted / "audio" / "hello.aac").read_bytes(), b"aac" * 100)
        self.assertTrue((extracted / "local" / "local_agent.sh").stat().st_mode & 0o111)
        self.assertIn("server=", (extracted / "local" / "local.conf").read_text())
        self.assertFalse((extracted / "local" / "local.conf.example").exists())
        # The repo overlay itself is not modified by the build.
        self.assertFalse((REPO / "firmware" / "overlay" / "system" / "local" / "local.conf").exists())
        self.assertFalse((REPO / "firmware" / "overlay" / "system" / "local" / "dropbear").exists())

    def test_overlay_without_dropbear_warns(self):
        out = self.root / "nodb"
        r = run("build", str(self.stock), "--out-dir", str(out))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        report = json.loads(r.stdout)
        self.assertNotIn("system/local/dropbear", report["system"]["added"])
        self.assertIn("warning", report)


if __name__ == "__main__":
    unittest.main()
