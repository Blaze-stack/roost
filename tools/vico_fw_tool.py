#!/usr/bin/env python3
"""VicoHome / ADDX .fw firmware inspection, bkcrack wrapper, and repack tool.

Supports the vendor-firmware patching workflow (keep stock kernel, hichannel.ko,
MCU battery/PIR/watchdog daemon, and H.264 encoder; add local RTSP/SSH/API).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
import zipfile
from pathlib import Path

KNOWN_MAGICS = [
    (b"PK\x03\x04", "ZIP archive"),
    (b"hsqs", "SquashFS (little-endian)"),
    (b"sqsh", "SquashFS (big-endian)"),
    (b"\x27\x05\x19\x56", "U-Boot uImage"),
    (b"\x1f\x8b\x08", "Gzip stream"),
    (b"UBI#", "UBI image"),
    (b"\x85\x19", "JFFS2 (little-endian)"),
    (b"\x7fELF", "ELF binary"),
]

PLAINTEXT_HINTS = {
    ".sqsh": ("SquashFS LE header", "68737173", 0),
    ".squashfs": ("SquashFS LE header", "68737173", 0),
    ".img": ("uImage or SquashFS header", "27051956 (uImage) or 68737173 (SquashFS)", 0),
    ".gz": ("Gzip header", "1f8b08", 0),
    ".tgz": ("Gzip header", "1f8b08", 0),
    ".tar.gz": ("Gzip header", "1f8b08", 0),
    ".bin": ("uImage or SquashFS header", "27051956 or 68737173", 0),
    ".sh": ("POSIX shebang", "23212f62696e2f73680a (#!/bin/sh\n)", 0),
}


def file_hashes(path: Path) -> dict[str, str]:
    md5 = hashlib.md5()
    sha256 = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            md5.update(chunk)
            sha256.update(chunk)
    return {"md5": md5.hexdigest(), "sha256": sha256.hexdigest()}


def detect_magic(head: bytes) -> str:
    for sig, label in KNOWN_MAGICS:
        if head.startswith(sig):
            return label
    return "unknown / custom header"


def parse_zip_encryption(info: zipfile.ZipInfo) -> str:
    if not (info.flag_bits & 0x1):
        return "none"
    # WinZip AES sets compress_type == 99
    if info.compress_type == 99:
        return "WinZip-AES (not crackable with bkcrack)"
    return "ZipCrypto (bkcrack candidate)"


def hint_for_name(name: str) -> dict[str, object] | None:
    lower = name.lower()
    for ext, (desc, hex_val, offset) in PLAINTEXT_HINTS.items():
        if lower.endswith(ext):
            return {"description": desc, "hex": hex_val, "offset": offset}
    return None


def cmd_inspect(args: argparse.Namespace) -> int:
    path = Path(args.file)
    if not path.is_file():
        print(f"error: file not found: {path}", file=sys.stderr)
        return 2

    head = path.read_bytes()[:64]
    report: dict[str, object] = {
        "file": str(path),
        "size_bytes": path.stat().st_size,
        "magic": detect_magic(head),
        "hashes": file_hashes(path),
        "is_zip": zipfile.is_zipfile(path),
        "entries": [],
    }

    if report["is_zip"]:
        entries = []
        with zipfile.ZipFile(path, "r") as zf:
            for info in zf.infolist():
                enc = parse_zip_encryption(info)
                entry = {
                    "filename": info.filename,
                    "compress_size": info.compress_size,
                    "file_size": info.file_size,
                    "compress_type": info.compress_type,
                    "crc32": f"{info.CRC:08x}",
                    "encryption": enc,
                    "bkcrack_hint": hint_for_name(info.filename) if "ZipCrypto" in enc else None,
                }
                entries.append(entry)
        report["entries"] = entries

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"File       : {report['file']}")
        print(f"Size       : {report['size_bytes']} bytes")
        print(f"Format     : {report['magic']}")
        hashes = report["hashes"]
        assert isinstance(hashes, dict)
        print(f"MD5        : {hashes['md5']}")
        print(f"SHA256     : {hashes['sha256']}")
        if report["is_zip"]:
            print("ZIP Entries:")
            for e in report["entries"]:  # type: ignore[union-attr]
                print(
                    f"  - {e['filename']} ({e['file_size']} B, enc={e['encryption']}, crc={e['crc32']})"
                )
                if e["bkcrack_hint"]:
                    h = e["bkcrack_hint"]
                    print(f"      bkcrack hint: {h['description']} @ offset {h['offset']} -> {h['hex']}")
        else:
            print("Note: Not a ZIP archive. Inspect raw partitions with binwalk/unsquashfs.")
    return 0


def find_bkcrack() -> str | None:
    local = Path(__file__).resolve().parent / "bin" / "bkcrack"
    if local.is_file() and os.access(local, os.X_OK):
        return str(local)
    return shutil.which("bkcrack")


def cmd_crack(args: argparse.Namespace) -> int:
    fw_path = Path(args.file)
    if not fw_path.is_file():
        print(f"error: file not found: {fw_path}", file=sys.stderr)
        return 2
    bk = find_bkcrack()
    if not bk:
        print(
            "error: bkcrack not found on PATH or ./bin/bkcrack. "
            "Install from https://github.com/kimci86/bkcrack/releases",
            file=sys.stderr,
        )
        return 1

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    plain_file = out_dir / "_known_plaintext.bin"
    if args.plain_file:
        shutil.copyfile(args.plain_file, plain_file)
    else:
        raw = bytes.fromhex(args.plain_hex.replace(" ", ""))
        if len(raw) < 12:
            print(
                "error: bkcrack requires at least 12 bytes of known plaintext "
                "(8+ contiguous).",
                file=sys.stderr,
            )
            return 2
        plain_file.write_bytes(raw)

    cmd = [bk, "-C", str(fw_path), "-c", args.entry, "-p", str(plain_file)]
    if args.offset:
        cmd += ["-o", str(args.offset)]
    print("Running:", " ".join(cmd))
    proc = subprocess.run(cmd, check=False)
    return proc.returncode


def cmd_repack(args: argparse.Namespace) -> int:
    src_dir = Path(args.dir)
    out_fw = Path(args.out)
    if not src_dir.is_dir():
        print(f"error: source directory not found: {src_dir}", file=sys.stderr)
        return 2
    if out_fw.exists() and not args.force:
        print(f"error: output already exists: {out_fw} (pass --force to overwrite)", file=sys.stderr)
        return 2

    files = sorted(p for p in src_dir.rglob("*") if p.is_file())
    if not files:
        print(f"error: no files found in {src_dir}", file=sys.stderr)
        return 2

    out_fw.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_fw, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for f in files:
            rel = f.relative_to(src_dir).as_posix()
            zf.write(f, arcname=rel)

    hashes = file_hashes(out_fw)
    md5_path = out_fw.with_suffix(out_fw.suffix + ".md5")
    md5_path.write_text(f"{hashes['md5']}  {out_fw.name}\n", encoding="utf-8")
    print(f"Repacked {len(files)} file(s) -> {out_fw} ({out_fw.stat().st_size} bytes)")
    print(f"MD5 ({md5_path.name}): {hashes['md5']}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="VicoHome .fw inspection, bkcrack, and repack tool")
    sub = p.add_subparsers(dest="cmd", required=True)

    pi = sub.add_parser("inspect", help="Inspect a .fw package")
    pi.add_argument("file", help="Path to vendor .fw file")
    pi.add_argument("--json", action="store_true", help="Output JSON")
    pi.set_defaults(func=cmd_inspect)

    pc = sub.add_parser("crack", help="Run bkcrack known-plaintext attack on a ZipCrypto .fw")
    pc.add_argument("file", help="Path to vendor .fw file")
    pc.add_argument("--entry", required=True, help="ZIP entry name inside .fw")
    g = pc.add_mutually_exclusive_group(required=True)
    g.add_argument("--plain-file", help="File containing >=12 bytes of known plaintext")
    g.add_argument("--plain-hex", help="Hex string of >=12 bytes of known plaintext")
    pc.add_argument("--offset", type=int, default=0, help="Byte offset of known plaintext")
    pc.add_argument("--out-dir", required=True, help="Working directory for output")
    pc.set_defaults(func=cmd_crack)

    pr = sub.add_parser("repack", help="Repack modified firmware directory and generate .md5")
    pr.add_argument("dir", help="Directory containing modified firmware files")
    pr.add_argument("--out", required=True, help="Output .fw path")
    pr.add_argument("--force", action="store_true", help="Overwrite existing output file")
    pr.set_defaults(func=cmd_repack)

    return p


def main() -> int:
    args = build_parser().parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
