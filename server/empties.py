"""Empty visits: keep them out of sight, out of the review queue, and off the disk after a while.

Most of what wakes a feeder camera is wind, light or a bird that has just left. The rules here follow those of
un-subscribird (https://github.com/jbuck2005/unsubscribird, MIT), so its settings mean the same in Roost:

- A visit nobody has looked at yet is *filed* as Empty when it is surely that: nothing was recorded, or nothing
  the size of a bird moved and the classifier has no real idea. It skips the review queue. The queue
  "Filed Empty" still has it.
- Every day a few of yesterday's filed visits come back to the review queue, spread over the times of day, so
  that a mistake does not go unnoticed.
- The recording of an Empty visit, or of one with a person, is deleted some days after the visit. The picture and
  the entry stay. Whatever was marked or filed within the last day is left alone, so a slip can be undone.

visits.triage: NULL, 'filed', 'sample' (picked back for review) or 'kept' (somebody sent it back: never filed again).
"""
from __future__ import annotations

import json
import re
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

DAY = 86400
GRACE = DAY  # a visit is Empty for at least this long before its recording can go
MAX_PER_DAY = 150  # recordings deleted in any 24 hours
EVERY = 120  # seconds between looks at new visits
CLEAN_EVERY = 3600
NOTHING_AFTER = 600  # how long a recording may take to arrive before a visit counts as one without
BEST_GUESS = 0.4  # the classifier has a real idea from here on
SURE_NOTHING = 0.9  # the classifier says that there is no bird, in every part it looked at
BLOCK = 3  # hours; times of day are compared in blocks of this size
PERSON = "Person"


class Setting:
    def __init__(self, key, group, label, help, kind, default, low=None, high=None, unit="", choices=()):
        self.key, self.group, self.label, self.help, self.kind, self.default = key, group, label, help, kind, default
        self.low, self.high, self.unit, self.choices = low, high, unit, choices

    def clean(self, value):
        """The value in its proper type, or a ValueError that says what is wrong with it."""
        if self.kind == "bool":
            if isinstance(value, bool):
                return value
            raise ValueError(f"{self.label}: must be on or off")
        if self.kind == "choice":
            if value in [c[0] for c in self.choices]:
                return value
            raise ValueError(f"{self.label}: not one of the choices")
        whole = self.kind == "int"
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value or (whole and value != int(value)):
            raise ValueError(f"{self.label}: must be a {'whole ' if whole else ''}number")
        if not self.low <= value <= self.high:
            raise ValueError(f"{self.label}: must be from {self.low:g} to {self.high:g}")
        return int(value) if whole else round(float(value), 4)

    def describe(self, value) -> dict:
        return {"key": self.key, "group": self.group, "label": self.label, "help": self.help, "kind": self.kind,
                "min": self.low, "max": self.high, "unit": self.unit, "choices": [list(c) for c in self.choices],
                "value": value, "default": self.default}


SETTINGS = (
    Setting("bird_sort", "Birds page", "Clip order", "Used on devices where nobody has picked an order.", "choice", "new",
            choices=(("new", "Newest first"), ("old", "Oldest first"), ("bird", "By bird"))),
    Setting("empty_clip_days", "Empty visits", "Delete Empty clips after",
            "Clips of visits you marked as Empty or Person, or that were filed as Empty, are deleted this many days after the visit "
            "(checked hourly). Their pictures and entries stay. 0 = keep forever.", "int", 14, 0, 3650, "days"),
    Setting("empty_auto_file", "Empty visits", "File sure Empty visits",
            "Visits where nothing was recorded, or nothing moved and no bird was recognised, skip To review and go to Filed Empty. "
            "Their clips are deleted like those you marked yourself. Off = every visit goes to To review.", "bool", True),
    Setting("empty_review_per_day", "Empty visits", "Empty visits to review per day",
            "Each day this many of the previous day's filed Empty visits, spread over the times of day, come back to To review, "
            "so you can check them. 0 = none.", "int", 2, 0, 50),
    Setting("quiet_activity", "Empty visits", "Quiet clip threshold",
            "A clip counts as quiet when no moving part covers more of the picture than this. 0.025 is about the size of a small bird "
            "at the feeder. Higher files more visits as Empty.", "float", 0.025, 0, 1),
    Setting("recap_on", "Films", "Daily recap", "A short video of the day's best moments, every evening. It shows up under By Day.", "bool", True),
    Setting("recap_hour", "Films", "Make it at", "Only on days with at least three visits.", "choice", "19",
            choices=tuple((str(h), f"{h - 12} PM") for h in range(16, 23))),
    Setting("recap_clips", "Films", "Moments in a recap", "Every kind of bird comes first, then the best of the rest.", "int", 8, 2, 20),
    Setting("recap_days", "Films", "Delete recaps after", "0 = keep forever.", "int", 90, 0, 3650, "days"),
    Setting("timelapse_hour", "Films", "Timelapse picture at", "For timelapses with one picture a day: the hour it should be from.", "int", 12, 0, 23, "h"),
)
BY_KEY = {s.key: s for s in SETTINGS}


class Empties:
    def __init__(self, db, data_dir, classify=None, company=None):
        self.db, self.data = db, Path(data_dir)
        self.classify = classify  # looks at a visit's recording again
        self.company = company  # looks for more birds in it
        self.path = self.data / "birds_settings.json"
        self.lock = threading.Lock()
        self.stopping = threading.Event()
        self.last_clean: dict | None = None
        self.values = {s.key: s.default for s in SETTINGS}
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8"))
            for key, value in saved.items() if isinstance(saved, dict) else ():
                if key in BY_KEY:
                    try:
                        self.values[key] = BY_KEY[key].clean(value)
                    except ValueError:
                        pass  # e.g. the allowed range has changed
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as exc:
            print(f"roost: ignoring unreadable birds_settings.json: {exc}", flush=True)

    # ---- settings ------------------------------------------------------------

    def describe(self) -> list[dict]:
        return [s.describe(self.values[s.key]) for s in SETTINGS]

    def save(self, changes: dict, write) -> None:
        """All or nothing. None goes back to the default."""
        cleaned = {k: BY_KEY[k].default if v is None else BY_KEY[k].clean(v) for k, v in changes.items()}
        with self.lock:
            values = {**self.values, **cleaned}
            write(self.path, {k: v for k, v in values.items() if v != BY_KEY[k].default})
            self.values = values

    def stats(self) -> dict:
        now = time.time()
        with self.db.lock, self.db._connect() as conn:
            row = conn.execute("""SELECT SUM(triage = 'filed' AND empty = 1 AND verified = 0) AS filed, SUM(clip_removed IS NOT NULL) AS removed
                                  FROM visits""").fetchone()
        return {"filed": row["filed"] or 0, "clips_deleted": row["removed"] or 0, "due_now": len(self.due(now, 10_000)), "last_clean": self.last_clean}

    # ---- filing --------------------------------------------------------------

    def sure(self, visit: dict, now: float) -> bool:
        """Whether a visit that nobody has looked at yet is certainly Empty."""
        if visit["species"]:
            return False
        if not visit["clip_path"] and not visit["snapshot_path"]:
            return now - visit["created"] > NOTHING_AFTER and now - visit["ts"] > NOTHING_AFTER
        if visit["activity"] is None:
            return False  # nothing has looked for movement
        best = max((float(d.get("confidence") or 0) for d in json.loads(visit["detections"] or "[]") if isinstance(d, dict)), default=0.0)
        return best < BEST_GUESS and (visit["activity"] < self.values["quiet_activity"] or (visit["no_bird"] or 0) >= SURE_NOTHING)

    def file_all(self, now: float) -> int:
        with self.db.lock, self.db._connect() as conn:
            rows = conn.execute("SELECT * FROM visits WHERE verified = 0 AND empty = 0 AND triage IS NULL ORDER BY ts DESC LIMIT 2000").fetchall()
            sure = [r["id"] for r in rows if self.sure(dict(r), now)]
            conn.executemany("UPDATE visits SET empty = 1, status = 'empty', triage = 'filed', triaged = ? WHERE id = ? AND verified = 0 AND empty = 0",
                             [(now, i) for i in sure])
        return len(sure)

    def unfile_all(self) -> int:
        """Filing was switched off: everything filed goes back to the review queue."""
        with self.db.lock, self.db._connect() as conn:
            return conn.execute("""UPDATE visits SET empty = 0, status = 'pending', triage = NULL, triaged = NULL
                                   WHERE triage = 'filed' AND verified = 0""").rowcount

    def sample(self, now: float) -> int:
        """Send some of yesterday's filed visits back to the review queue, once a day."""
        want = self.values["empty_review_per_day"]
        midnight = datetime.fromtimestamp(now, self.db.tz).replace(hour=0, minute=0, second=0, microsecond=0)
        start, end = (midnight - timedelta(days=1)).timestamp(), midnight.timestamp()
        with self.db.lock, self.db._connect() as conn:
            if want <= 0 or conn.execute("SELECT 1 FROM visits WHERE triage = 'sample' AND ts >= ? AND ts < ?", (start, end)).fetchone():
                return 0
            rows = conn.execute("""SELECT id, ts, activity FROM visits WHERE triage = 'filed' AND verified = 0 AND ts >= ? AND ts < ?
                                   AND (clip_path IS NOT NULL OR snapshot_path IS NOT NULL)""", (start, end)).fetchall()
            blocks: dict[int, list] = {}
            for r in sorted(rows, key=lambda r: r["activity"] or 0):  # where most moved comes off the end first
                blocks.setdefault(datetime.fromtimestamp(r["ts"], self.db.tz).hour // BLOCK, []).append(r["id"])
            picked: list[int] = []
            while len(picked) < want and any(blocks.values()):
                picked += [ids.pop() for _, ids in sorted(blocks.items()) if ids][:want - len(picked)]
            conn.executemany("UPDATE visits SET empty = 0, status = 'pending', triage = 'sample', triaged = ? WHERE id = ?", [(now, i) for i in picked])
        return len(picked)

    # ---- deleting ------------------------------------------------------------

    def due(self, now: float, limit: int) -> list[dict]:
        """Visits whose recording can go now, oldest first."""
        days = self.values["empty_clip_days"]
        if days <= 0 or limit <= 0:
            return []
        with self.db.lock, self.db._connect() as conn:
            return [dict(r) for r in conn.execute(
                """SELECT id, clip_path FROM visits WHERE empty = 1 AND clip_path IS NOT NULL AND ts < ?
                   AND ((verified = 1 AND updated < ?) OR (verified = 0 AND triage = 'filed' AND triaged < ?)) ORDER BY ts LIMIT ?""",
                (now - days * DAY, now - GRACE, now - GRACE, limit))]

    def clean(self, now: float | None = None) -> dict:
        now = now or time.time()
        with self.db.lock, self.db._connect() as conn:
            recent = conn.execute("SELECT COUNT(*) AS n FROM visits WHERE clip_removed > ?", (now - DAY,)).fetchone()["n"]
        removed = freed = 0
        for v in self.due(now, MAX_PER_DAY - recent):
            if not re.fullmatch(r"clips/[A-Za-z0-9_-]+\.mp4", v["clip_path"]):  # never follow an odd path
                continue
            path = self.data / v["clip_path"]
            try:
                size = path.stat().st_size
                path.unlink()
            except FileNotFoundError:
                size = 0
            except OSError as exc:
                print(f"roost: could not delete {path.name}: {exc}", flush=True)
                continue
            with self.db.lock, self.db._connect() as conn:
                conn.execute("UPDATE visits SET clip_path = NULL, clip_removed = ? WHERE id = ?", (now, v["id"]))
            removed, freed = removed + 1, freed + size
        self.last_clean = {"removed": removed, "freed_bytes": freed, "at": now}
        return self.last_clean

    # ---- in the background -----------------------------------------------------

    def look_again(self) -> None:
        """Visits from before Roost looked for movement."""
        with self.db.lock, self.db._connect() as conn:
            ids = [r["id"] for r in conn.execute("""SELECT id FROM visits WHERE verified = 0 AND empty = 0 AND triage IS NULL AND activity IS NULL
                                                    AND clip_path IS NOT NULL AND backend = 'roost' ORDER BY ts DESC LIMIT 500""")]
        for i in ids:
            if self.stopping.is_set():
                return
            self.classify(i)

    def look_for_company(self) -> None:
        """Visits from before Roost looked for more than one bird. In no hurry, so that the server stays quick."""
        with self.db.lock, self.db._connect() as conn:
            ids = [r["id"] for r in conn.execute("""SELECT id FROM visits WHERE empty = 0 AND also IS NULL AND COALESCE(species, '') != ''
                                                    AND clip_path IS NOT NULL AND backend = 'roost' ORDER BY ts DESC LIMIT 1000""")]
        for i in ids:
            if self.stopping.wait(1):
                return
            self.company(i)

    def tick(self, now: float | None = None) -> None:
        now = now or time.time()
        if self.values["empty_auto_file"]:
            self.file_all(now)
            self.sample(now)
        else:
            self.unfile_all()
        if self.last_clean is None or now - self.last_clean["at"] >= CLEAN_EVERY:
            self.clean(now)

    def start(self) -> None:
        def older():
            try:
                self.look_for_company()
            except Exception as exc:
                print(f"roost: looking for more birds failed: {exc!r}", flush=True)

        def loop():
            if self.classify:
                try:
                    self.look_again()
                except Exception as exc:
                    print(f"roost: looking at older visits failed: {exc!r}", flush=True)
            if self.company:
                threading.Thread(target=older, daemon=True, name="roost-company").start()
            while not self.stopping.wait(5):
                try:
                    self.tick()
                except Exception as exc:  # the next look must still happen
                    print(f"roost: sorting out empty visits failed: {exc!r}", flush=True)
                self.stopping.wait(EVERY)
        threading.Thread(target=loop, daemon=True, name="roost-empties").start()
