#!/usr/bin/env python3
"""Self-test for vico_fw_tool.py using a synthetic ZipCrypto .fw archive."""
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "tools" / "vico_fw_tool.py"

with tempfile.TemporaryDirectory() as td:
    tmp = Path(td)
    src = tmp / "src"
    src.mkdir()
    # Synthetic SquashFS-like header + script
    (src / "rootfs.sqsh").write_bytes(b"hsqs" + b"\x00" * 60)
    (src / "upgrade.sh").write_text("#!/bin/sh\necho ok\n", encoding="utf-8")

    enc_fw = tmp / "synthetic_stock.fw"
    subprocess.run(
        ["zip", "-q", "-P", "testpass", "-r", str(enc_fw), "rootfs.sqsh", "upgrade.sh"],
        cwd=src,
        check=True,
    )

    # 1. Inspect encrypted ZipCrypto .fw
    out = subprocess.check_output([sys.executable, str(TOOL), "inspect", "--json", str(enc_fw)], text=True)
    rep = json.loads(out)
    assert rep["is_zip"] is True, rep
    assert len(rep["entries"]) == 2, rep
    for e in rep["entries"]:
        assert "ZipCrypto" in e["encryption"], e
        assert e["bkcrack_hint"] is not None, e

    # 2. Repack directory and check MD5
    repacked = tmp / "patched.fw"
    subprocess.run([sys.executable, str(TOOL), "repack", str(src), "--out", str(repacked)], check=True)
    md5_file = tmp / "patched.fw.md5"
    assert repacked.is_file() and md5_file.is_file()
    expected_md5 = hashlib.md5(repacked.read_bytes()).hexdigest()
    assert md5_file.read_text(encoding="utf-8").startswith(expected_md5 + "  patched.fw")

    print("PASS: inspect (ZipCrypto + bkcrack hints) and repack + MD5 verified.")
