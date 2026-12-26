#!/usr/bin/env python3
"""Build a local-overlay firmware image from YOUR OWN stock VicoHome .fw.

Target layout verified on VicoHome T23ZN-Aiw4211L stock firmware 1.19.900
(camera model CG625-BD2-W5K1). No stock firmware is distributed with this
repository; supply the .fw for your own camera.

Does not flash a camera and does not start an OTA.

Subcommands:
  unpack  split and decrypt your stock .fw into a working directory
  build   add the firmware/overlay files to system.bin and repack a .fw

Examples:
  python3 tools/build_local_fw.py unpack stock.fw --out-dir work/unpacked
  python3 tools/build_local_fw.py build stock.fw --dropbear build/dropbear-mipsel/dropbear

Stock package layout:
  200-byte header
  recovery_upg/ ZipCrypto archive
  upgrade/ ZipCrypto archive

The ZIP password used by recovery_app/dev_app is the literal passed to
miniunz -p. This script reuses the stock recovery archive unchanged and
rebuilds only the upgrade archive when system.bin changes.

rootfs_camera.cpio.lzo and uImage.lzo use a vendor block wrapper
(block size 0x00010000 plus uncompressed size) decompressed by the
bootloader hardware engine. They are copied byte-for-byte.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DEFAULT_OVERLAY = REPO / "firmware" / "overlay"

# Password the stock recovery_app/dev_app passes to miniunz -p for the two inner
# ZIP archives. Override with --zip-password or VICO_FW_ZIP_PASSWORD if your
# firmware version uses a different one.
ZIP_PASSWORD = os.environ.get("VICO_FW_ZIP_PASSWORD", "cg121~20")
HEADER_LEN = 200
SYSTEM_PARTITION = 6432 * 1024
ROOTFS_PARTITION = 3 * 1024 * 1024
KERNEL_PARTITION = 2816 * 1024
SYSTEM_ALIGN = 4096

# Header offsets, little-endian u32
OFF_RECOVERY_LEN = 0x80
OFF_UPGRADE_LEN = 0x84


def md5_file(path: Path) -> str:
    h = hashlib.md5()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def split_stock(fw: bytes) -> tuple[bytes, bytes, bytes]:
    if len(fw) <= HEADER_LEN or fw[HEADER_LEN:HEADER_LEN + 4] != b"PK\x03\x04":
        raise SystemExit("stock firmware does not have the expected 200-byte header + ZIP")
    header = fw[:HEADER_LEN]
    rec_len = struct.unpack_from("<I", header, OFF_RECOVERY_LEN)[0]
    up_len = struct.unpack_from("<I", header, OFF_UPGRADE_LEN)[0]
    recovery = fw[HEADER_LEN:HEADER_LEN + rec_len]
    upgrade = fw[HEADER_LEN + rec_len:HEADER_LEN + rec_len + up_len]
    if len(recovery) != rec_len or len(upgrade) != up_len:
        raise SystemExit("header archive lengths do not match file size")
    if HEADER_LEN + rec_len + up_len != len(fw):
        raise SystemExit("trailing bytes after the two ZIP archives")
    return header, recovery, upgrade


def write_fw_md5(upgrade_dir: Path) -> None:
    lines = []
    for p in sorted(upgrade_dir.iterdir()):
        if p.is_file() and p.name != "FW.md5":
            lines.append(f"{md5_file(p)}  {p.name}")
    (upgrade_dir / "FW.md5").write_text("\n".join(lines) + "\n", encoding="utf-8")


def verify_fw_md5(directory: Path) -> list[str]:
    md5_path = directory / "FW.md5"
    errors = []
    for line in md5_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        digest, name = line.split(None, 1)
        target = directory / name
        if not target.is_file():
            errors.append(f"missing {name}")
            continue
        actual = md5_file(target)
        if actual != digest:
            errors.append(f"md5 mismatch {name}: {actual} != {digest}")
    return errors


def rebuild_system(system_root: Path, overlay: Path | None, dest: Path) -> dict:
    work = Path(tempfile.mkdtemp(prefix="system-root-"))
    try:
        tree = work / "root"
        shutil.copytree(system_root, tree, symlinks=True)
        added = []
        if overlay and overlay.is_dir():
            src = overlay / "system"
            if src.is_dir():
                for dirpath, dirnames, filenames in os.walk(src):
                    rel = Path(dirpath).relative_to(src)
                    (tree / rel).mkdir(parents=True, exist_ok=True)
                    for name in filenames:
                        s = Path(dirpath) / name
                        d = tree / rel / name
                        shutil.copy2(s, d)
                        added.append(str(Path("system") / rel / name))
        raw = work / "system.bin"
        cmd = [
            "mksquashfs", str(tree), str(raw),
            "-comp", "xz",
            "-b", "131072",
            "-noappend",
            "-all-root",
            "-no-xattrs",
            "-mkfs-time", "1790202400",
        ]
        # Keep original timestamp if mksquashfs supports -mkfs-time. Fall back if not.
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0 and "mkfs-time" in (proc.stderr + proc.stdout):
            cmd = [c for c in cmd if c != "-mkfs-time" and c != "1790202400"]
            proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            raise SystemExit(f"mksquashfs failed:\n{proc.stdout}\n{proc.stderr}")
        data = raw.read_bytes()
        if data[:4] != b"hsqs":
            raise SystemExit("rebuilt system image is not SquashFS")
        pad = (-len(data)) % SYSTEM_ALIGN
        data = data + b"\x00" * pad
        if len(data) > SYSTEM_PARTITION:
            raise SystemExit(
                f"system.bin {len(data)} exceeds system partition {SYSTEM_PARTITION}"
            )
        dest.write_bytes(data)
        return {
            "size": len(data),
            "partition": SYSTEM_PARTITION,
            "free": SYSTEM_PARTITION - len(data),
            "added": added,
            "md5": md5_file(dest),
        }
    finally:
        shutil.rmtree(work, ignore_errors=True)


def zip_encrypted(src_parent: Path, arc_root: str, dest_zip: Path, password: str = None) -> None:
    password = password or ZIP_PASSWORD
    if dest_zip.exists():
        dest_zip.unlink()
    # zip stores paths relative to cwd. Password encryption is ZipCrypto.
    cmd = ["zip", "-r", "-X", "-P", password, str(dest_zip), arc_root]
    proc = subprocess.run(cmd, cwd=src_parent, capture_output=True, text=True)
    if proc.returncode != 0:
        raise SystemExit(f"zip failed:\n{proc.stdout}\n{proc.stderr}")


def extract_encrypted(zip_path: Path, dest: Path, password: str = None) -> None:
    password = password or ZIP_PASSWORD
    dest.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        ["unzip", "-o", "-P", password, str(zip_path), "-d", str(dest)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise SystemExit(f"unzip failed:\n{proc.stdout}\n{proc.stderr}")


def check_partition_sizes(upgrade_dir: Path) -> list[str]:
    problems = []
    limits = {
        "rootfs_camera.cpio.lzo": ROOTFS_PARTITION,
        "uImage.lzo": KERNEL_PARTITION,
        "system.bin": SYSTEM_PARTITION,
        "boot.bin": 256 * 1024,
    }
    for name, limit in limits.items():
        p = upgrade_dir / name
        if p.exists() and p.stat().st_size > limit:
            problems.append(f"{name} {p.stat().st_size} > partition {limit}")
    return problems


def require_tools(*names: str) -> None:
    missing = [n for n in names if shutil.which(n) is None]
    if missing:
        raise SystemExit(
            "missing required tool(s): " + ", ".join(missing)
            + " (Debian/Ubuntu: sudo apt-get install squashfs-tools zip unzip)"
        )


def unpack_stock(stock: Path, dest: Path, password: str) -> dict:
    """Split a stock .fw, decrypt both inner archives, and extract system.bin.

    Result layout (same as the original development tree):
      dest/upgrade/        decrypted upgrade archive contents
      dest/recovery_upg/   decrypted recovery archive contents
      dest/system_root/    system.bin extracted with unsquashfs
    """
    require_tools("unzip", "unsquashfs")
    fw = stock.read_bytes()
    _header, recovery_zip, upgrade_zip = split_stock(fw)
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    rec_path = dest / "recovery.zip"
    up_path = dest / "upgrade.zip"
    rec_path.write_bytes(recovery_zip)
    up_path.write_bytes(upgrade_zip)
    try:
        extract_encrypted(rec_path, dest, password)
        extract_encrypted(up_path, dest, password)
    except SystemExit:
        raise SystemExit(
            "could not decrypt the inner ZIP archives; if your firmware version "
            "uses another password, pass --zip-password or set VICO_FW_ZIP_PASSWORD"
        )
    rec_path.unlink()
    up_path.unlink()
    for sub in ("upgrade", "recovery_upg"):
        if not (dest / sub).is_dir():
            raise SystemExit(f"unexpected package layout: {sub}/ not found after extraction")
    errs = verify_fw_md5(dest / "upgrade") + verify_fw_md5(dest / "recovery_upg")
    if errs:
        raise SystemExit("stock FW.md5 verification failed: " + "; ".join(errs))
    system_bin = dest / "upgrade" / "system.bin"
    if not system_bin.is_file() or system_bin.read_bytes()[:4] != b"hsqs":
        raise SystemExit("upgrade/system.bin is missing or is not a little-endian SquashFS image")
    proc = subprocess.run(
        ["unsquashfs", "-q", "-d", str(dest / "system_root"), str(system_bin)],
        capture_output=True, text=True,
    )
    if proc.returncode != 0:
        raise SystemExit(f"unsquashfs failed:\n{proc.stdout}\n{proc.stderr}")
    files = sum(1 for p in (dest / "system_root").rglob("*") if p.is_file())
    return {
        "stock": str(stock),
        "stock_md5": hashlib.md5(fw).hexdigest(),
        "unpacked": str(dest),
        "upgrade_files": sorted(p.name for p in (dest / "upgrade").iterdir()),
        "system_root_files": files,
        "fw_md5_ok": True,
    }


def prepare_overlay(overlay: Path, dropbear: Path | None, work: Path) -> Path:
    """Copy the overlay and fill in local.conf / dropbear without editing the repo copy."""
    staged = work / "overlay"
    shutil.copytree(overlay, staged, symlinks=True)
    local = staged / "system" / "local"
    example = local / "local.conf.example"
    if example.is_file() and not (local / "local.conf").exists():
        shutil.copy2(example, local / "local.conf")
    if example.is_file():
        example.unlink()
    agent = local / "local_agent.sh"
    if agent.is_file():
        # Keep the agent executable even if the checkout lost the mode bit.
        agent.chmod(agent.stat().st_mode | 0o111)
    if dropbear is not None:
        if not dropbear.is_file():
            raise SystemExit(f"dropbear binary not found: {dropbear}")
        data = dropbear.read_bytes()
        if data[:4] != b"\x7fELF":
            raise SystemExit(f"{dropbear} is not an ELF binary")
        local.mkdir(parents=True, exist_ok=True)
        shutil.copy2(dropbear, local / "dropbear")
        (local / "dropbear").chmod(0o755)
    return staged


def build(args: argparse.Namespace) -> int:
    password = args.zip_password or ZIP_PASSWORD
    stock = Path(args.stock)
    if not stock.is_file():
        raise SystemExit(f"stock firmware not found: {stock}")
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    if args.unpacked:
        unpacked = Path(args.unpacked)
    else:
        unpacked = out_dir / "unpacked"
        unpack_stock(stock, unpacked, password)
    for sub in ("upgrade", "recovery_upg", "system_root"):
        if not (unpacked / sub).is_dir():
            raise SystemExit(f"{unpacked / sub} not found; run the unpack subcommand first")

    fw = stock.read_bytes()
    header, recovery_zip, upgrade_zip = split_stock(fw)

    stage = out_dir / "stage"
    if stage.exists():
        shutil.rmtree(stage)
    shutil.copytree(unpacked / "upgrade", stage / "upgrade")
    shutil.copytree(unpacked / "recovery_upg", stage / "recovery_upg")

    overlay_work = Path(tempfile.mkdtemp(prefix="overlay-"))
    try:
        overlay = None
        if not args.stock_roundtrip:
            overlay_src = Path(args.overlay) if args.overlay else DEFAULT_OVERLAY
            if not overlay_src.is_dir():
                raise SystemExit(f"overlay directory not found: {overlay_src}")
            overlay = prepare_overlay(
                overlay_src, Path(args.dropbear) if args.dropbear else None, overlay_work
            )

        report = {
            "stock": str(stock),
            "stock_size": len(fw),
            "stock_md5": hashlib.md5(fw).hexdigest(),
            "mode": "overlay" if overlay else "stock-roundtrip",
        }

        if overlay:
            require_tools("mksquashfs")
            report["system"] = rebuild_system(
                unpacked / "system_root",
                overlay,
                stage / "upgrade" / "system.bin",
            )
            if "system/local/dropbear" not in report["system"]["added"]:
                report["warning"] = (
                    "no dropbear binary in the overlay; SSH will not be available "
                    "(pass --dropbear path/to/mipsel/dropbear)"
                )
        else:
            # Keep stock system.bin exactly, including its padding.
            report["system"] = {
                "size": (stage / "upgrade" / "system.bin").stat().st_size,
                "partition": SYSTEM_PARTITION,
                "md5": md5_file(stage / "upgrade" / "system.bin"),
                "added": [],
            }
    finally:
        shutil.rmtree(overlay_work, ignore_errors=True)

    # Kernel, rootfs, boot, MCU and Wi-Fi related blobs stay stock.
    for name in ("uImage.lzo", "rootfs_camera.cpio.lzo", "boot.bin", "batcam_mcu.bin"):
        src = unpacked / "upgrade" / name
        dst = stage / "upgrade" / name
        if src.exists() and md5_file(src) != md5_file(dst):
            raise SystemExit(f"{name} changed unexpectedly")

    write_fw_md5(stage / "upgrade")
    # recovery FW.md5 stays as extracted
    errs = verify_fw_md5(stage / "upgrade") + verify_fw_md5(stage / "recovery_upg")
    if errs:
        raise SystemExit("FW.md5 verification failed: " + "; ".join(errs))

    problems = check_partition_sizes(stage / "upgrade")
    if problems:
        raise SystemExit("partition limit: " + "; ".join(problems))

    new_upgrade = out_dir / "upgrade.zip"
    zip_encrypted(stage, "upgrade", new_upgrade, password)

    new_header = bytearray(header)
    struct.pack_into("<I", new_header, OFF_RECOVERY_LEN, len(recovery_zip))
    struct.pack_into("<I", new_header, OFF_UPGRADE_LEN, new_upgrade.stat().st_size)

    out_fw = out_dir / args.out_name
    out_fw.write_bytes(bytes(new_header) + recovery_zip + new_upgrade.read_bytes())

    # Verify the produced package by extracting both archives.
    verify_dir = out_dir / "verify"
    if verify_dir.exists():
        shutil.rmtree(verify_dir)
    produced = out_fw.read_bytes()
    ph, prec, pup = split_stock(produced)
    verify_dir.mkdir(parents=True)
    rec_path = verify_dir / "recovery.zip"
    up_path = verify_dir / "upgrade.zip"
    rec_path.write_bytes(prec)
    up_path.write_bytes(pup)
    extract_encrypted(rec_path, verify_dir / "recovery", password)
    extract_encrypted(up_path, verify_dir / "upgrade", password)
    verrs = verify_fw_md5(verify_dir / "recovery" / "recovery_upg")
    verrs += verify_fw_md5(verify_dir / "upgrade" / "upgrade")
    if verrs:
        raise SystemExit("repacked package failed FW.md5: " + "; ".join(verrs))

    # Confirm untouched images survived the round trip.
    for name in ("uImage.lzo", "rootfs_camera.cpio.lzo", "boot.bin", "batcam_mcu.bin"):
        a = unpacked / "upgrade" / name
        b = verify_dir / "upgrade" / "upgrade" / name
        if a.exists() and md5_file(a) != md5_file(b):
            raise SystemExit(f"round-trip changed {name}")

    report.update({
        "output": str(out_fw),
        "output_size": out_fw.stat().st_size,
        "output_md5": md5_file(out_fw),
        "output_sha256": sha256_file(out_fw),
        "recovery_zip_size": len(prec),
        "upgrade_zip_size": len(pup),
        "fw_md5_ok": True,
        "kernel_rootfs_boot_mcu_unchanged": True,
        "flashed": False,
    })
    report_path = out_dir / (args.out_name + ".json")
    import json
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


def main() -> int:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    pu = sub.add_parser("unpack", help="split and decrypt your stock .fw")
    pu.add_argument("stock", help="path to your own stock .fw")
    pu.add_argument("--out-dir", default="work/unpacked")
    pu.add_argument("--zip-password", default="")

    pb = sub.add_parser("build", help="build the local overlay .fw from your stock .fw")
    pb.add_argument("stock", help="path to your own stock .fw")
    pb.add_argument("--unpacked", default="", help="reuse a directory produced by unpack")
    pb.add_argument("--out-dir", default="build/out")
    pb.add_argument("--overlay", default="", help="directory containing a system/ overlay (default: firmware/overlay)")
    pb.add_argument("--dropbear", default="", help="static MIPS little-endian dropbear binary to add as system/local/dropbear")
    pb.add_argument("--stock-roundtrip", action="store_true", help="repack without the overlay (checks the packer against your stock .fw)")
    pb.add_argument("--out-name", default="")
    pb.add_argument("--zip-password", default="")

    args = p.parse_args()
    if args.cmd == "unpack":
        import json
        stock = Path(args.stock)
        if not stock.is_file():
            raise SystemExit(f"stock firmware not found: {stock}")
        info = unpack_stock(stock, Path(args.out_dir), args.zip_password or ZIP_PASSWORD)
        print(json.dumps(info, indent=2))
        return 0
    if not args.out_name:
        args.out_name = stock_out_name(Path(args.stock), args.stock_roundtrip)
    return build(args)


def stock_out_name(stock: Path, roundtrip: bool) -> str:
    stem = stock.name[:-3] if stock.name.lower().endswith(".fw") else stock.name
    return f"{stem}_{'roundtrip' if roundtrip else 'local'}.fw"


if __name__ == "__main__":
    sys.exit(main())
