"""Starts Roost, and makes updates safe: the newest version that works is the one that runs.

An update (updates.py) puts a new version into the data folder, next to the one that came with the image. This starts
it, and goes back to the version before when the new one does not stay up. It only needs what is in Python.
"""
from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
RESTART = 75  # the server ends with this when it wants to be started again
TRIES = 2


def number(version) -> tuple[int, ...]:
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", str(version or ""))
    return tuple(map(int, m.groups())) if m else (0, 0, 0)


def version_of(folder: Path) -> str:
    try:
        return re.search(r'^SERVER_VERSION = "([^"]+)"', (folder / "ha_api.py").read_text(encoding="utf-8"), re.M)[1]
    except (OSError, TypeError):
        return ""


def read(path: Path) -> dict:
    try:
        got = json.loads(path.read_text(encoding="utf-8"))
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


def write(path: Path, data: dict) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def choose(releases: Path) -> tuple[Path, str]:
    """Which version to start: (its folder, its version). Counts the tries of one that has not proven itself."""
    own = version_of(HERE)
    path = releases / "current.json"
    now = read(path)
    for _ in range(3):
        version = str(now.get("version") or "")
        folder = releases / version
        if not version or number(version) <= number(own) or not (folder / "server.py").is_file():
            return HERE, own  # none, or the image has been rebuilt with something newer
        if now.get("good") or now.get("tries", 0) < TRIES:
            if not now.get("good"):
                write(path, {**now, "tries": now.get("tries", 0) + 1})
            return folder, version
        print(f"roost: version {version} did not stay up, going back", flush=True)
        now = {"version": now.get("before") or "", "good": True, "failed": version, "failed_at": time.time()}
        write(path, now)
    return HERE, own


def main() -> int:
    data = Path(os.environ.get("ROOST_DATA_DIR") or os.environ.get("VICO_DATA_DIR") or HERE / "data")
    releases = data / "releases"
    child: subprocess.Popen | None = None
    stopping = False

    def stop(sig, frame):
        nonlocal stopping
        stopping = True
        if child and child.poll() is None:
            child.send_signal(sig)

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    while True:
        folder, version = choose(releases)
        print(f"roost: starting version {version or 'unknown'}", flush=True)
        child = subprocess.Popen([sys.executable, str(folder / "server.py"), *sys.argv[1:]], env={**os.environ, "ROOST_LAUNCHER": str(HERE)})
        code = child.wait()
        if stopping:
            return 0
        if code != RESTART and (folder == HERE or read(releases / "current.json").get("good")):
            return code  # Docker starts it again
        time.sleep(1 if code == RESTART else 3)


if __name__ == "__main__":
    sys.exit(main())
