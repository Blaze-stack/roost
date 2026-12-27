#!/usr/bin/env python3
"""Packs the server for a release: python3 tools/make_release.py [folder]

Attach the file it writes to a GitHub release with the tag v<version>. Running servers find it there (server/updates.py).
"""
import hashlib
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def pack(to: Path) -> Path:
    """The same files, in the same places, as the Dockerfile copies to /app."""
    files = {}
    listed = subprocess.run(["git", "-C", str(ROOT), "ls-files", "server", "tools"], capture_output=True, text=True, check=True).stdout.split("\n")
    for name in filter(None, listed):
        parts = name.split("/")
        if parts[0] == "server" and (len(parts) == 2 and name.endswith(".py") or parts[1] in ("camera_files", "static", "models")):
            files["/".join(parts[1:])] = ROOT / name
        elif name in ("tools/build_roost_fw.py", "tools/scrub_dev_app.py"):
            files[name] = ROOT / name
    version = re.search(r'^SERVER_VERSION = "([^"]+)"', (ROOT / "server/ha_api.py").read_text(), re.M)[1]
    image = int(re.search(r"^IMAGE = (\d+)", (ROOT / "server/updates.py").read_text(), re.M)[1])
    out = to / f"roost-server-{version}.zip"
    bodies = {name: path.read_bytes() for name, path in sorted(files.items())}
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        def add(name, body):
            z.writestr(zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0)), body, zipfile.ZIP_DEFLATED)
        add("release.json", json.dumps({"version": version, "image": image, "files": {n: hashlib.sha256(b).hexdigest() for n, b in bodies.items()}}, indent=1))
        for name, body in bodies.items():
            add(name, body)
    return out


if __name__ == "__main__":
    print(pack(Path(sys.argv[1] if len(sys.argv) > 1 else ".")))
