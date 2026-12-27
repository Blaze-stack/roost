"""Keeps the Roost server up to date from the releases on GitHub.

Once a day it asks GitHub which release is the latest. Installing downloads one file, compares it with the checksum
that GitHub gives for it, checks every file inside, backs up the database, and starts the new version (launch.py). A
version that does not stay up is taken back by itself. What needs a new Docker image, such as another Debian package,
cannot be installed this way, and says so.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import sqlite3
import sys
import threading
import time
import urllib.error
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path

from launch import RESTART, number, read, write

REPO = os.environ.get("ROOST_UPDATE_REPO") or "Blaze-stack/roost"
IMAGE = 1  # goes up when the Dockerfile installs something new; a release says which one it needs
MOST = 80 * 1024 * 1024
STAYED_UP = 90  # seconds after which a new version counts as working
DAY = 86400


class Updates:
    DEFAULTS = {"check": True, "auto": False, "hour": 3}

    def __init__(self, state, version: str):
        self.state, self.version = state, version
        self.path, self.releases = Path(state.data) / "updates.json", Path(state.data) / "releases"
        self.can_install = bool(os.environ.get("ROOST_LAUNCHER"))
        self.lock = threading.Lock()
        self.latest: dict = {}
        self.checked, self.error, self.busy = 0.0, "", ""
        self.values = {**self.DEFAULTS, **{k: v for k, v in read(self.path).items() if k in self.DEFAULTS or k == "told"}}
        self.quit = lambda: threading.Timer(1.5, os._exit, (RESTART,)).start()

    # ---- settings ------------------------------------------------------------

    def save(self, data: dict) -> dict:
        new = dict(self.values)
        for k in ("check", "auto"):
            if k in data:
                if not isinstance(data[k], bool):
                    raise ValueError(f"{k} must be true or false")
                new[k] = data[k]
        if "hour" in data:
            if isinstance(data["hour"], bool) or data["hour"] not in range(24):
                raise ValueError("hour must be 0 to 23")
            new["hour"] = data["hour"]
        write(self.path, new)
        self.values = new
        return self.describe()

    def newer(self) -> bool:
        return bool(self.latest) and number(self.latest["version"]) > number(self.version)

    def describe(self) -> dict:
        now = read(self.releases / "current.json")
        return {"version": self.version, **{k: self.values[k] for k in self.DEFAULTS}, "latest": {k: v for k, v in self.latest.items() if k not in ("url", "sha256")} or None,
                "newer": self.newer(), "checked": self.checked or None, "error": self.error, "busy": self.busy, "can_install": self.can_install, "failed": now.get("failed")}

    # ---- asking --------------------------------------------------------------

    def open(self, url: str, most: int) -> bytes:
        head = {"User-Agent": f"Roost/{self.version}", "Accept": "application/vnd.github+json" if "api.github.com" in url else "*/*"}
        token = os.environ.get("ROOST_UPDATE_TOKEN")  # for a private copy of the repository
        if token and url.startswith("https://api.github.com/"):
            head["Authorization"] = f"Bearer {token}"
            if "/assets/" in url:
                head["Accept"] = "application/octet-stream"
        with urllib.request.urlopen(urllib.request.Request(url, headers=head), timeout=60) as r:
            if not r.url.startswith("https://"):
                raise ValueError("the download is not encrypted")
            body = r.read(most + 1)
        if len(body) > most:
            raise ValueError("the download is too large")
        return body

    def ask(self) -> dict:
        self.checked = time.time()
        try:
            got = json.loads(self.open(f"https://api.github.com/repos/{REPO}/releases/latest", 2_000_000))
            version = str(got.get("tag_name") or "").lstrip("v")
            if number(version) == (0, 0, 0):
                raise ValueError("the latest release has no version number")
            files = [a for a in got.get("assets") or [] if a.get("name") == f"roost-server-{version}.zip"]
            digest = re.fullmatch(r"sha256:([0-9a-f]{64})", str(files[0].get("digest") or "")) if files else None
            self.latest = {"version": version, "notes": str(got.get("body") or "")[:4000], "date": got.get("published_at"), "page": f"https://github.com/{REPO}/releases/tag/{got.get('tag_name')}",
                           "ready": bool(digest), "size": files[0].get("size") if files else None,
                           "url": files[0]["url" if os.environ.get("ROOST_UPDATE_TOKEN") else "browser_download_url"] if files else "", "sha256": digest[1] if digest else ""}
            self.error = ""
        except urllib.error.HTTPError as exc:
            self.error = "No release has been published yet." if exc.code == 404 else f"GitHub answered {exc.code}. Try again later."
        except (OSError, ValueError, KeyError, TypeError) as exc:
            print(f"roost: checking for an update: {exc!r}", flush=True)
            self.error = "GitHub could not be reached." if isinstance(exc, OSError) else str(exc)
        return self.describe()

    # ---- installing ----------------------------------------------------------

    def install(self) -> dict:
        """Get the latest version and start it."""
        if not self.can_install:
            raise ValueError("Roost was started without its launcher, so it cannot replace itself. Update it the way you installed it.")
        if not self.newer():
            raise ValueError("There is nothing newer.")
        if not self.latest["ready"]:
            raise ValueError("That release has no file for the server.")
        if not self.lock.acquire(blocking=False):
            raise ValueError("An update is already running.")
        try:
            latest = dict(self.latest)
            self.busy = "Downloading"
            blob = self.open(latest["url"], MOST)
            if hashlib.sha256(blob).hexdigest() != latest["sha256"]:
                raise ValueError("The download is damaged: its checksum is wrong.")
            self.busy = "Checking"
            self.unpack(blob, latest["version"])
            self.busy = "Backing up"
            self.backup()
            before = read(self.releases / "current.json")
            write(self.releases / "current.json", {"version": latest["version"], "before": before.get("version") if before.get("good") else "", "good": False, "tries": 0, "at": time.time()})
            self.busy = "Restarting"
        except Exception as exc:
            self.busy = ""
            if isinstance(exc, ValueError):
                raise
            print(f"roost: installing an update: {exc!r}", flush=True)
            raise ValueError("The update could not be installed. Roost keeps running as it was.") from exc
        finally:
            self.lock.release()
        self.quit()
        return self.describe()

    def unpack(self, blob: bytes, version: str) -> None:
        part, folder = self.releases / f"{version}.part", self.releases / version
        shutil.rmtree(part, ignore_errors=True)
        try:
            with zipfile.ZipFile(io.BytesIO(blob)) as z:
                about = json.loads(z.read("release.json"))
                if about.get("version") != version:
                    raise ValueError("The file holds another version.")
                if int(about.get("image", 0)) > IMAGE:
                    raise ValueError("This version needs a new Docker image. Rebuild it from the new source.")
                files = about["files"]
                if set(z.namelist()) != set(files) | {"release.json"} or sum(i.file_size for i in z.infolist()) > 4 * MOST:
                    raise ValueError("The file is not complete.")
                for name, digest in files.items():
                    if name.startswith("/") or ".." in name.split("/") or "\\" in name or ":" in name:
                        raise ValueError("The file holds a name that is not allowed.")
                    body = z.read(name)
                    if hashlib.sha256(body).hexdigest() != digest:
                        raise ValueError(f"{name} is damaged.")
                    if name.endswith(".py"):
                        compile(body, name, "exec")
                    to = part / name
                    to.parent.mkdir(parents=True, exist_ok=True)
                    to.write_bytes(body)
        except (zipfile.BadZipFile, KeyError, TypeError, AttributeError, SyntaxError) as exc:
            shutil.rmtree(part, ignore_errors=True)
            raise ValueError("The file is damaged.") from exc
        except ValueError:
            shutil.rmtree(part, ignore_errors=True)
            raise
        shutil.rmtree(folder, ignore_errors=True)
        os.replace(part, folder)

    def backup(self) -> Path:
        folder = Path(self.state.data) / "backups"
        folder.mkdir(exist_ok=True)
        to = folder / f"roost-before-{int(time.time())}.sqlite3"
        with self.state.db.lock, self.state.db._connect() as conn:
            copy = sqlite3.connect(to)
            conn.backup(copy)
            copy.close()
        for old in sorted(folder.glob("roost-before-*.sqlite3"))[:-3]:
            old.unlink(missing_ok=True)
        return to

    # ---- by itself -----------------------------------------------------------

    def started(self) -> None:
        """Called when this version has stayed up for a while."""
        path = self.releases / "current.json"
        now = read(path)
        if now.get("version") == self.version and not now.get("good"):
            write(path, {**now, "good": True})
            print(f"roost: version {self.version} works", flush=True)
            for old in self.releases.iterdir():
                if old.is_dir() and old.name not in (now["version"], now.get("before")):
                    shutil.rmtree(old, ignore_errors=True)

    def tick(self) -> None:
        now = time.time()
        if not self.values["check"]:
            return
        if now - self.checked > DAY:
            self.ask()
        if not self.newer():
            return
        version = self.latest["version"]
        if self.values.get("told") != version:
            self.values["told"] = version
            write(self.path, self.values)
            self.state.alerts.send("update", {"message": f"Roost {version} is out. This is {self.version}."})
        if (self.values["auto"] and self.can_install and self.latest["ready"] and read(self.releases / "current.json").get("failed") != version
                and datetime.fromtimestamp(now, self.state.db.tz).hour == self.values["hour"] and not self.state.in_use()):
            try:
                self.install()
            except ValueError as exc:
                self.error = str(exc)
