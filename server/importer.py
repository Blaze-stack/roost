"""Bringing in recordings that Roost has not seen: everything on the camera's SD card, or files from a computer.

Each one goes to the library under the time it was made and becomes a visit, the birds in it are named, and it
waits in its own queue under Birds > Review to be labelled. What is in the library already is left out.

Fetching from the camera keeps it awake, so that only goes on while its battery is not low.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import threading
import time
from pathlib import Path

from card import recorded_at

MAX_UPLOAD = 1024 * 1024 * 1024
LOW = 25  # percent: below this a camera is left alone
PATIENCE = 6 * 3600  # how long to wait for a camera before giving up on a file
KINDS = (".mp4", ".jpg", ".jpeg")


class Importer:
    def __init__(self, state):
        self.state = state
        self.path = Path(state.data) / "import.json"
        self.lock = threading.Lock()
        self.wake = threading.Event()
        self.todo: list[dict] = []  # {"cam", "path", "size"}: still to be fetched from a card
        self.done = self.known = 0
        self.failed: list[dict] = []
        self.check = True  # whether a person wants to see every label
        self.note = ""
        self.started = self.ended = 0.0
        self.thread = None
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8"))
            self.todo = [t for t in saved["todo"] if isinstance(t, dict) and {"cam", "path", "size"} <= set(t)]
            self.done, self.known, self.check, self.started = int(saved["done"]), int(saved["known"]), saved["check"] is True, float(saved["started"])
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError) as exc:
            print(f"roost: ignoring unreadable import.json: {exc}", flush=True)

    def _save(self) -> None:
        tmp = self.path.with_name("import.json.tmp")
        tmp.write_text(json.dumps({"todo": self.todo, "done": self.done, "known": self.known, "check": self.check, "started": self.started}), encoding="utf-8")
        os.replace(tmp, self.path)

    # ---- one file ------------------------------------------------------------

    def add(self, unit, source: Path, name: str, at: float | None) -> str:
        """Take a file into the library. Returns "added", "known" or why not."""
        size = source.stat().st_size
        with source.open("rb") as fh:
            head = fh.read(12)
        picture = head[:2] == b"\xff\xd8"
        if not picture and head[4:8] != b"ftyp":
            return "this is not a recording or picture Roost can use"
        if not picture and not self.state.playable(source):
            return "the recording was cut off, so nothing can play it"
        at = recorded_at(name.replace("\\", "/").rsplit("/", 1)[-1]) or at
        if not at or at > time.time() + 600:
            return "nothing says when it was made"
        folder, suffix = ("snapshots", ".jpg") if picture else ("clips", ".mp4")
        there = self.state.data / folder / f"{unit.prefix}{int(at * 1000)}{suffix}"
        if there.is_file() and there.stat().st_size == size:
            return "known"
        self.state.here.unit = unit
        stored = self.state.store_media(folder, source.read_bytes(), suffix, prefix=unit.prefix, at=at)
        self.state.note_visit(source="import", at=at, camera=unit.key, quiet=True, **{("snapshot" if picture else "clip") + "_name": stored})
        return "added"

    def count(self, result: str, name: str) -> None:
        with self.lock:
            if result == "added":
                self.done += 1
            elif result == "known":
                self.known += 1
            else:
                self.failed = (self.failed + [{"name": name.rsplit("/", 1)[-1], "why": result}])[-50:]
            self._save()

    def begin(self, check: bool) -> None:
        with self.lock:
            if not self.todo and time.time() - max(self.started, self.ended) > 600:
                self.done, self.known, self.failed = 0, 0, []
            self.started, self.ended, self.check, self.note = time.time(), 0.0, check, ""

    # ---- from a computer -----------------------------------------------------

    def upload(self, unit, name: str, modified: float | None, stream, length: int, check: bool) -> dict:
        if not name.lower().endswith(KINDS) or not 0 < length <= MAX_UPLOAD:
            raise ValueError("only .mp4 recordings and .jpg pictures of up to 1 GB can be imported")
        if name.lower().endswith(".thumbnail.jpg"):
            return {"result": "known"}
        self.begin(check)
        tmp = self.state.data / f"import-{secrets.token_hex(8)}.part"
        try:
            with tmp.open("wb") as fh:
                left = length
                while left:
                    piece = stream.read(min(left, 1 << 20))
                    if not piece:
                        raise ValueError("the upload was cut off")
                    fh.write(piece)
                    left -= len(piece)
            result = self.add(unit, tmp, name, modified)
        finally:
            tmp.unlink(missing_ok=True)
        self.count(result, name)
        with self.lock:
            self.ended = time.time()
        return {"result": result}

    # ---- from the camera's card ----------------------------------------------

    def new_on_card(self, unit, since: float = 0.0) -> list[dict]:
        return [f for f in unit.card.describe()["files"] if f["kind"] == "video" and not f.get("clip") and (f["time"] or 0) >= since]

    def start_card(self, unit, days: int | None, check: bool) -> dict:
        since = time.time() - days * 86400 if days else 0.0
        files = self.new_on_card(unit, since)
        if not files:
            raise ValueError("every recording on the card is in the library already" if not since else "nothing new from that time on the card")
        self.begin(check)
        with self.lock:
            have = {(t["cam"], t["path"]) for t in self.todo}
            self.todo += [{"cam": unit.id, "path": f["path"], "size": f["size"]} for f in files if (unit.id, f["path"]) not in have]
            self._save()
        self.run()
        return self.describe()

    def stop(self) -> dict:
        with self.lock:
            self.todo, self.ended, self.note = [], time.time(), "stopped"
            self._save()
        self.wake.set()
        return self.describe()

    def run(self) -> None:
        with self.lock:
            if self.todo and not (self.thread and self.thread.is_alive()):
                self.thread = threading.Thread(target=self._loop, daemon=True, name="roost-import")
                self.thread.start()

    def _loop(self) -> None:
        since = time.time()
        while True:
            with self.lock:
                if not self.todo:
                    self.ended = self.ended or time.time()
                    self.note = self.note if self.note == "stopped" else ""
                    return
                job = dict(self.todo[0])
            try:
                result = self._fetch(job)
            except Exception as exc:
                result = str(exc.args[0]) if isinstance(exc, (LookupError, ValueError)) and exc.args else f"it did not work: {exc!r}"
            if result is None and time.time() - since > PATIENCE:
                result = "the camera did not send it"
            if result is None:
                self.wake.wait(2)
                self.wake.clear()
                continue
            with self.lock:
                self.todo = [t for t in self.todo if (t["cam"], t["path"]) != (job["cam"], job["path"])]
            self.count(result, job["path"])
            since = time.time()

    def _fetch(self, job: dict) -> str | None:
        """Ask for a file, or take it in once it is here. None: not yet."""
        unit = self.state.units.all.get(job["cam"])
        if unit is None:
            return "its camera was removed"
        path, link = job["path"], unit.link
        if path not in unit.card.files:
            return "it is not on the card any more"
        here = unit.card.cached(path)
        if not here.is_file():
            level = unit.status.get("battery")
            if isinstance(level, (int, float)) and level < LOW:
                self.note = f"Waiting: the battery is at {round(level)}%. It goes on above {LOW}%."
                return None
            if not link.online() and link.alone():
                self.note = "Waiting for the camera. It goes on when the camera wakes up."
            else:
                self.note = ""
            unit.card.fetch(path, small=True)
            return None
        result = self.add(unit, here, path, None)
        here.unlink(missing_ok=True)  # it is in the library now
        return result

    # ---- for the page ----------------------------------------------------------

    def describe(self) -> dict:
        with self.lock:
            todo = list(self.todo)
            out = {"running": bool(todo), "left": len(todo), "left_bytes": sum(int(t["size"]) for t in todo), "done": self.done, "known": self.known,
                   "failed": list(self.failed), "note": self.note, "check": self.check, "started": self.started or None, "ended": self.ended or None}
        with self.state.db.lock, self.state.db._connect() as conn:
            out["to_label"] = conn.execute("SELECT COUNT(*) AS n FROM visits WHERE source = 'import' AND verified = 0 AND empty = 0").fetchone()["n"]
        return out


def when(value: str | None) -> float | None:
    """A file's date as the browser gives it: milliseconds since 1970."""
    return int(value) / 1000 if value and re.fullmatch(r"\d{12,14}", value) else None
