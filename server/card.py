"""What is on the camera's SD card: a list of its recordings and pictures, and the files themselves.

Roost cannot reach into the camera, so it asks along with the answer to the next call (see "card=" in
firmware/agent) and the camera sends what was asked for. A sleeping camera is woken for it. The list and
the small pictures are kept, so looking again costs nothing; recordings are kept until they need the room.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import threading
import time
from collections import deque
from pathlib import Path

STEP = 2 * 1024 * 1024  # how much of a recording to ask for at a time
STEP_LIVE = 256 * 1024  # and while live video is on, which waits meanwhile
ASK_LIMIT = 100  # seconds a question may take, waking up included
ROOM = 1024 * 1024 * 1024
MAX_FILE = 512 * 1024 * 1024
NAME = re.compile(r"[^\x00-\x1f\x7f\"\\<>|?*:]{1,240}\.(mp4|jpg)", re.I)


def recorded_at(name: str) -> int | None:
    """The time in a recording's name, like 2026-12-26T21-05-09-06-00.mp4 (the end is the time zone)."""
    m = re.search(r"(\d{4})-(\d\d)-(\d\d)T(\d\d)-(\d\d)-(\d\d)(?:Z|([+-])(\d\d)-(\d\d))", name)
    if not m:
        return None
    import calendar
    try:
        t = calendar.timegm(time.strptime("".join(m.group(1, 2, 3, 4, 5, 6)), "%Y%m%d%H%M%S"))
    except ValueError:
        return None
    if m[7]:
        t -= (int(m[8]) * 3600 + int(m[9]) * 60) * (1 if m[7] == "+" else -1)
    return t if 1_735_689_600 < t < time.time() + 600 else None  # from 2025 on: before that its clock was not set


class Card:
    def __init__(self, unit):
        self.unit = unit
        self.dir = Path(unit.data) / "card"
        self.path = self.dir / "list.json"
        self.lock = threading.RLock()
        self.files: dict[str, int] = {}
        self.at = 0
        self.jobs: deque[dict] = deque()  # {"id", "what", "path", "at", "until", "got"}
        self.error = ""
        self.busy_until = 0.0
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8"))
            self.files, self.at = {str(k): int(v) for k, v in saved["files"].items()}, int(saved["at"])
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            print(f"roost: ignoring unreadable card list: {exc}", flush=True)

    # ---- what to ask the camera ----------------------------------------------------

    def _tidy(self) -> None:
        while self.jobs and time.time() > self.jobs[0]["until"]:
            self._drop("the camera did not answer")

    def _drop(self, why: str) -> None:
        job = self.jobs.popleft()
        self.error = why
        if job["what"] == "read":
            self._part(job["path"]).unlink(missing_ok=True)
        if self.jobs:
            self.jobs[0]["until"] = time.time() + ASK_LIMIT

    def waiting(self) -> bool:
        with self.lock:
            self._tidy()
            return bool(self.jobs)

    def order(self) -> str:
        """The line for the answer to a call, or nothing."""
        with self.lock:
            if not self.waiting():
                return ""
            job = self.jobs[0]
            if job["what"] == "list":
                return f"card={job['id']} list"
            step = STEP_LIVE if self.unit.live.wanted() else STEP
            return f"card={job['id']} read {job['got']} {min(step, job['size'] - job['got'])} {job['path']}"

    def _add(self, what: str, path: str = "", size: int = 0, front: bool = False) -> None:
        with self.lock:
            self._tidy()
            if any(j["what"] == what and j["path"] == path for j in self.jobs):
                return
            if len(self.jobs) > 60:
                raise ValueError("wait until the camera has sent the others")
            job = {"id": secrets.token_hex(4), "what": what, "path": path, "size": size, "got": 0, "until": time.time() + ASK_LIMIT}
            # What somebody wants to see now goes before the small pictures, but not before a file that is on its way.
            at = 1 if self.jobs and self.jobs[0]["got"] else 0
            self.jobs.insert(at if front else len(self.jobs), job)
            self.jobs[0]["until"] = time.time() + ASK_LIMIT

    # ---- what the camera sends -------------------------------------------------------

    def answer(self, uid: str, page: str, body: bytes) -> bool:
        with self.lock:
            if not self.jobs or self.jobs[0]["id"] != uid:
                return False
            job = self.jobs[0]
            if page == "no":
                self._drop("there is no SD card in the camera" if job["what"] == "list" else "the file is not on the card any more")
                if job["what"] == "read":
                    self.files.pop(job["path"], None)
                return True
            job["until"] = time.time() + ASK_LIMIT
            if job["what"] == "list":
                return self._listed(job, int(page), body)
            part = self._part(job["path"])
            part.parent.mkdir(parents=True, exist_ok=True)
            with part.open("wb" if job["got"] == 0 else "ab") as fh:
                fh.write(body)
            job["got"] += len(body)
            if not body or job["got"] >= job["size"]:
                os.replace(part, self.cached(job["path"]))
                self.jobs.popleft()
                self.error = ""
                self._make_room()
                if self.jobs:
                    self.jobs[0]["until"] = time.time() + ASK_LIMIT
            else:
                job["id"] = secrets.token_hex(4)  # the next piece is a new question
            return True

    def _listed(self, job: dict, page: int, body: bytes) -> bool:
        found = job.setdefault("found", {})
        if page != job.setdefault("page", 0):
            return page < job["page"]
        job["page"] += 1
        lines = body.decode("utf-8", "replace").split("\n")
        for line in lines:
            size, _, path = line.partition(" ")
            if size.isdigit() and NAME.fullmatch(path) and ".." not in path and len(found) < 20000:
                found[path] = int(size)
        if "." not in lines[-2:]:
            return True
        self.files, self.at, self.error = found, int(time.time()), ""
        self.jobs.popleft()
        if self.jobs:
            self.jobs[0]["until"] = time.time() + ASK_LIMIT
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name("list.tmp")
        tmp.write_text(json.dumps({"at": self.at, "files": found}), encoding="utf-8")
        os.replace(tmp, self.path)
        return True

    # ---- files that are here ------------------------------------------------------------

    def cached(self, path: str) -> Path:
        name = hashlib.sha256(f"{path}\n{self.files.get(path)}".encode()).hexdigest()[:24]
        return self.dir / (name + path[-4:].lower())

    def _part(self, path: str) -> Path:
        return self.cached(path).with_suffix(".part")

    def _make_room(self) -> None:
        files = sorted(((p.stat().st_mtime, p.stat().st_size, p) for p in self.dir.glob("*.mp4")), reverse=True)
        used = 0
        for i, (_, size, p) in enumerate(files):
            used += size
            if used > ROOM and i:
                p.unlink(missing_ok=True)

    # ---- for the page ---------------------------------------------------------------------

    def refresh(self) -> None:
        self.error = ""
        self._add("list", front=True)

    def fetch(self, path: str, small: bool = False) -> dict:
        """Get one file from the camera unless it is here. Say how far it is."""
        if path not in self.files:
            raise LookupError("this file is not on the card")
        size = self.files[path]
        if self.cached(path).is_file():
            return {"ready": True, "got": size, "size": size}
        if size > MAX_FILE:
            raise ValueError("this file is too large to fetch. Take the card out to copy it")
        self._add("read", path, size, front=not small)
        with self.lock:
            got = next((j["got"] for j in self.jobs if j["path"] == path), 0)
        return {"ready": False, "got": got, "size": size}

    def describe(self) -> dict:
        with self.lock:
            self._tidy()
            reading = any(j["what"] == "list" for j in self.jobs)
            files = dict(self.files)
        out, clips = [], self.unit.state.data / "clips"
        small = {p[: -len(".thumbnail.jpg")].lower(): p for p in files if p.lower().endswith(".thumbnail.jpg")}
        for path, size in files.items():
            if path.lower().endswith(".thumbnail.jpg"):
                continue
            at = recorded_at(path.rsplit("/", 1)[-1])
            item = {"path": path, "size": size, "time": at, "kind": "video" if path.lower().endswith(".mp4") else "picture"}
            thumb = small.get(path[:-4].lower())
            if thumb:
                item["thumb"], item["thumb_here"] = thumb, self.cached(thumb).is_file()
            if at and item["kind"] == "video":
                name = f"{self.unit.prefix}{at * 1000}.mp4"
                if (clips / name).is_file():
                    item["clip"] = name
            out.append(item)
        out.sort(key=lambda f: (f["time"] or 0, f["path"]), reverse=True)
        st = self.unit.status
        return {"files": out, "at": self.at or None, "reading": reading, "waiting": len(self.jobs), "error": self.error,
                "total": st["sd_total"], "free": st["sd_free"], "used": st["sd_used"]}
