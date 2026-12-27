"""SQLite visit log for Roost's built-in bird feeder history.

The database file is roost.sqlite3 inside the data directory. It is independent
of any other bird-visit application.
"""
from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import names as bird_names
from animals import is_animal

SCHEMA = """
CREATE TABLE IF NOT EXISTS visits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    camera TEXT NOT NULL DEFAULT '',
    snapshot_path TEXT,
    clip_path TEXT,
    species TEXT,
    confidence REAL,
    detections TEXT NOT NULL DEFAULT '[]',
    verified INTEGER NOT NULL DEFAULT 0,
    empty INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'pending',
    notes TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT '',
    backend TEXT NOT NULL DEFAULT '',
    created REAL NOT NULL,
    updated REAL NOT NULL
);
-- Index columns are ascending on purpose: lists are ordered "ts DESC, id DESC",
-- which SQLite can serve by walking an index that ends in (ts, rowid) backwards.
CREATE INDEX IF NOT EXISTS visits_ts ON visits(ts);
CREATE INDEX IF NOT EXISTS visits_camera_ts ON visits(camera, ts);
CREATE INDEX IF NOT EXISTS visits_status_ts ON visits(status, ts);
-- Covers the species filter, the leaderboards, and MAX(ts) per species.
CREATE INDEX IF NOT EXISTS visits_species_ts ON visits(species, ts, empty);
DROP INDEX IF EXISTS visits_species;
-- Partial indexes for the review-state filters. A plain (empty, verified) index
-- would tempt the planner into using it for "empty = 0", which matches nearly
-- every row; partial indexes only apply to the exact filters below.
CREATE INDEX IF NOT EXISTS visits_pending_ts ON visits(ts) WHERE verified = 0 AND empty = 0;
CREATE INDEX IF NOT EXISTS visits_verified_ts ON visits(ts) WHERE verified = 1 AND empty = 0;
CREATE INDEX IF NOT EXISTS visits_empty_ts ON visits(ts) WHERE empty = 1;

CREATE TABLE IF NOT EXISTS species (
    name TEXT PRIMARY KEY,
    scientific TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL DEFAULT 'bird',
    first_seen REAL,
    last_seen REAL
);
"""

# Columns that came later. empties.py explains the first three; the others are what bird_look.py saw in the recording:
# "flock" is how many of the species were there at the same time, "also" the other species, as [{"species", "confidence", "count"}].
# "shot" is how good a picture its still makes, and "favorite" a visit somebody has given a star.
ADDED = (("triage", "TEXT"), ("triaged", "REAL"), ("clip_removed", "REAL"), ("activity", "REAL"), ("no_bird", "REAL"),
         ("flock", "INTEGER"), ("also", "TEXT"), ("shot", "REAL"), ("favorite", "INTEGER"))
# One row for every species of every visit with a bird, for counting.
SIGHTINGS = """
DROP VIEW IF EXISTS sightings;
CREATE VIEW sightings AS
    SELECT id, ts, camera, species, confidence, verified, COALESCE(flock, 1) AS count FROM visits
    WHERE empty = 0 AND species IS NOT NULL AND species != ''
    UNION ALL
    SELECT v.id, v.ts, v.camera, json_extract(j.value, '$.species'), json_extract(j.value, '$.confidence'), v.verified,
           COALESCE(json_extract(j.value, '$.count'), 1)
    FROM visits v, json_each(v.also) j WHERE v.empty = 0 AND v.also IS NOT NULL AND v.species IS NOT NULL AND v.species != '';
"""
HAS_SPECIES = "(species = ? OR (also IS NOT NULL AND EXISTS (SELECT 1 FROM json_each(also) j WHERE json_extract(j.value, '$.species') = ?)))"
MAX_ALSO = 6


def clean_also(items, main: str | None) -> list[dict]:
    """The other species of a visit, from names or from what the classifier found."""
    out: list[dict] = []
    for item in items or []:
        item = item if isinstance(item, dict) else {"species": item}
        name = bird_names.proper(item.get("species"))
        if not name or name == main or any(o["species"] == name for o in out):
            continue
        sure, count = item.get("confidence"), item.get("count")
        out.append({"species": name, "confidence": round(float(sure), 4) if isinstance(sure, (int, float)) and not isinstance(sure, bool) else None,
                    "count": min(99, max(1, count)) if type(count) is int else 1})
    return out[:MAX_ALSO]

# Common feeder visitors, offered as correction suggestions. Not a classifier.
SUGGESTED_SPECIES = [
    "Northern Cardinal",
    "Blue Jay",
    "Tufted Titmouse",
    "Black-capped Chickadee",
    "Carolina Chickadee",
    "White-breasted Nuthatch",
    "Downy Woodpecker",
    "Red-bellied Woodpecker",
    "Hairy Woodpecker",
    "American Goldfinch",
    "House Finch",
    "Purple Finch",
    "White-crowned Sparrow",
    "White-throated Sparrow",
    "Song Sparrow",
    "Dark-eyed Junco",
    "Mourning Dove",
    "Common Grackle",
    "Red-winged Blackbird",
    "European Starling",
    "American Robin",
    "Northern Mockingbird",
    "Carolina Wren",
    "House Sparrow",
    "Brown-headed Cowbird",
    "Eastern Bluebird",
    "Pileated Woodpecker",
    "Red-headed Woodpecker",
    "Rose-breasted Grosbeak",
    "Indigo Bunting",
    "Baltimore Oriole",
    "Cedar Waxwing",
    "American Crow",
    "Blue Jay",
    "Squirrel",
]


def _strict_bool(value) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        s = value.strip().lower()
        if s in ("true", "1", "yes", "on"):
            return True
        if s in ("false", "0", "no", "off", ""):
            return False
    raise ValueError("verified must be a boolean")


def _dedupe(items: list[str]) -> list[str]:
    seen = set()
    out = []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


class VisitDB:
    def __init__(self, path: Path, tz_name: str = "UTC"):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self.tz = ZoneInfo(tz_name or "UTC")
        except Exception:
            self.tz = ZoneInfo("UTC")
        self.lock = threading.Lock()
        # One long-lived connection keeps the page cache warm and avoids the WAL
        # checkpoint SQLite runs whenever the last connection closes. Windows
        # cannot delete or replace an open file, so there we open per operation.
        self._keep_open = os.name != "nt"
        self._conn: sqlite3.Connection | None = None
        with self.lock, self._connect() as conn:
            conn.executescript(SCHEMA)
            have = {r["name"] for r in conn.execute("PRAGMA table_info(visits)")}
            for name, kind in ADDED:
                if name not in have:
                    conn.execute(f"ALTER TABLE visits ADD COLUMN {name} {kind}")
            conn.executescript(SIGHTINGS)
            if conn.execute("PRAGMA user_version").fetchone()[0] < 2:  # the first way of finding more birds was too easy to fool
                conn.execute("""UPDATE visits SET also = NULL, flock = NULL WHERE also IS NOT NULL AND backend = 'roost'
                                AND NOT EXISTS (SELECT 1 FROM json_each(also) j WHERE json_extract(j.value, '$.confidence') IS NULL)""")
                conn.execute("PRAGMA user_version = 2")
            if conn.execute("PRAGMA user_version").fetchone()[0] < 3:  # names typed before there was a list to pick from
                self._spell(conn)
                conn.execute("PRAGMA user_version = 3")

    @staticmethod
    def _spell(conn) -> None:
        for (name,) in conn.execute("SELECT DISTINCT species FROM visits WHERE COALESCE(species, '') != ''").fetchall():
            if bird_names.proper(name) != name:
                conn.execute("UPDATE visits SET species = ? WHERE species = ?", (bird_names.proper(name), name))
                conn.execute("DELETE FROM species WHERE name = ?", (name,))
        for r in conn.execute("SELECT id, species, also FROM visits WHERE also IS NOT NULL AND also != '[]'").fetchall():
            also = json.dumps(clean_also(json.loads(r["also"]), r["species"]))
            if also != r["also"]:
                conn.execute("UPDATE visits SET also = ? WHERE id = ?", (also, r["id"]))

    def _open(self) -> sqlite3.Connection:
        # Sharing across threads is safe because every caller holds self.lock.
        conn = sqlite3.connect(self.path, timeout=30, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        for pragma in (
            "busy_timeout = 30000",
            "journal_mode = WAL",
            "synchronous = NORMAL",
            "cache_size = -8192",  # KiB, so 8 MB
            "temp_store = MEMORY",
        ):
            try:
                conn.execute("PRAGMA " + pragma).fetchall()
            except sqlite3.OperationalError:
                pass  # e.g. a filesystem without WAL support; the default still works
        return conn

    @contextmanager
    def _connect(self):
        """Yield a connection for one transaction. The caller must hold self.lock."""
        conn = self._conn
        if conn is None:
            conn = self._open()
            if self._keep_open:
                self._conn = conn
        try:
            yield conn
            conn.commit()
        except BaseException as exc:
            try:
                conn.rollback()
            except sqlite3.Error:
                pass
            if conn is self._conn and isinstance(exc, sqlite3.DatabaseError):
                # Start fresh next time rather than reuse a possibly broken handle.
                self._conn = None
                conn.close()
            raise
        finally:
            if not self._keep_open:
                conn.close()

    def close(self) -> None:
        """Close the shared connection. It reopens on the next use."""
        with self.lock:
            conn, self._conn = self._conn, None
            if conn is not None:
                conn.close()

    def _row(self, row: sqlite3.Row | None) -> dict | None:
        if row is None:
            return None
        item = dict(row)
        try:
            item["detections"] = json.loads(item.get("detections") or "[]")
        except Exception:
            item["detections"] = []
        try:
            item["also"] = json.loads(item.get("also") or "[]") if item.get("species") and not item.get("empty") else []
        except ValueError:
            item["also"] = []
        item["count"] = max(1, int(item.pop("flock", None) or 1))
        item["favorite"] = bool(item.get("favorite"))
        item["verified"] = bool(item.get("verified"))
        item["empty"] = bool(item.get("empty"))
        item["time"] = datetime.fromtimestamp(float(item["ts"]), self.tz).isoformat(timespec="seconds")
        if item.get("snapshot_path"):
            item["snapshot_url"] = "/media/" + str(item["snapshot_path"]).lstrip("/")
        else:
            item["snapshot_url"] = None
        if item.get("clip_path"):
            item["clip_url"] = "/media/" + str(item["clip_path"]).lstrip("/")
        else:
            item["clip_url"] = None
        return item

    def create_visit(
        self,
        *,
        camera: str = "",
        snapshot_path: str | None = None,
        clip_path: str | None = None,
        species: str | None = None,
        confidence: float | None = None,
        detections: list | None = None,
        source: str = "",
        status: str = "pending",
        notes: str = "",
        ts: float | None = None,
        backend: str = "",
    ) -> dict:
        now = time.time()
        ts = now if ts is None else float(ts)
        with self.lock, self._connect() as conn:
            cur = conn.execute(
                """INSERT INTO visits
                   (ts, camera, snapshot_path, clip_path, species, confidence, detections,
                    verified, empty, status, notes, source, backend, created, updated)
                   VALUES (?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?, ?, ?, ?, ?)""",
                (
                    ts,
                    camera or "",
                    snapshot_path,
                    clip_path,
                    species,
                    confidence,
                    json.dumps(detections or []),
                    status,
                    notes or "",
                    source or "",
                    backend or "",
                    now,
                    now,
                ),
            )
            visit_id = cur.lastrowid
            row = conn.execute("SELECT * FROM visits WHERE id = ?", (visit_id,)).fetchone()
        return self._row(row)

    def get(self, visit_id: int) -> dict | None:
        with self.lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM visits WHERE id = ?", (int(visit_id),)).fetchone()
        return self._row(row)

    def recent_open(self, camera: str, within: float, now: float | None = None) -> dict | None:
        now = time.time() if now is None else now
        with self.lock, self._connect() as conn:
            row = conn.execute(
                """SELECT * FROM visits
                   WHERE camera = ? AND ts >= ? AND empty = 0
                   ORDER BY ts DESC LIMIT 1""",
                (camera or "", now - within),
            ).fetchone()
        return self._row(row)

    def near(self, camera: str, ts: float, within: float) -> dict | None:
        """The visit closest to a moment, if there is one within that many seconds."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM visits WHERE camera = ? AND ts BETWEEN ? AND ? ORDER BY ABS(ts - ?) LIMIT 1",
                (camera, ts - within, ts + within, ts)).fetchone()
            return self._row(row)

    def forget_clip(self, clip_path: str) -> None:
        """The file is about to be replaced by a better one."""
        with self.lock, self._connect() as conn:
            still = clip_path.replace("clips/", "snapshots/", 1).rsplit(".", 1)[0] + ".jpg"
            conn.execute("UPDATE visits SET snapshot_path = NULL WHERE clip_path = ? AND snapshot_path = ?", (clip_path, still))
            conn.execute("UPDATE visits SET clip_path = NULL WHERE clip_path = ?", (clip_path,))

    def attach_media(self, visit_id: int, *, snapshot_path: str | None = None, clip_path: str | None = None) -> dict | None:
        fields = []
        values = []
        if snapshot_path:
            fields.append("snapshot_path = COALESCE(snapshot_path, ?)")
            values.append(snapshot_path)
        if clip_path:
            fields.append("clip_path = COALESCE(clip_path, ?)")
            values.append(clip_path)
        if not fields:
            return self.get(visit_id)
        fields.append("updated = ?")
        values.append(time.time())
        values.append(int(visit_id))
        with self.lock, self._connect() as conn:
            conn.execute(f"UPDATE visits SET {', '.join(fields)} WHERE id = ?", values)
            row = conn.execute("SELECT * FROM visits WHERE id = ?", (int(visit_id),)).fetchone()
        return self._row(row)

    def set_identification(
        self,
        visit_id: int,
        *,
        species: str | None,
        confidence: float | None,
        detections: list | None,
        status: str,
        backend: str,
        activity: float | None = None,
        no_bird: float | None = None,
        count: int | None = None,
        also: list | None = None,
        shot: float | None = None,
    ) -> dict | None:
        others = clean_also(also, species) if species else []
        with self.lock, self._connect() as conn:
            changed = conn.execute(
                """UPDATE visits
                   SET species = ?, confidence = ?, detections = ?, status = ?, verified = ?, backend = ?, updated = ?,
                       activity = ?, no_bird = ?, flock = ?, also = ?, shot = ?, empty = 0, triage = CASE WHEN triage = 'filed' THEN NULL ELSE triage END
                   WHERE id = ? AND verified = 0""",
                (
                    species,
                    confidence,
                    json.dumps(detections or []),
                    status,
                    1 if status == "verified" else 0,
                    backend or "",
                    time.time(),
                    activity,
                    no_bird,
                    count if species else None,
                    None if also is None else json.dumps(others),
                    shot,
                    int(visit_id),
                ),
            ).rowcount
            if species and changed:
                for name in [species] + [o["species"] for o in others]:
                    self._remember(conn, name)
            row = conn.execute("SELECT * FROM visits WHERE id = ?", (int(visit_id),)).fetchone()
        return self._row(row)

    def set_company(self, visit_id: int, count: int, also: list, shot: float | None = None) -> None:
        """Who else was there, for a visit that has its name already."""
        with self.lock, self._connect() as conn:
            row = conn.execute("SELECT species FROM visits WHERE id = ? AND empty = 0", (int(visit_id),)).fetchone()
            if row and row["species"]:
                conn.execute("UPDATE visits SET flock = ?, also = ?, shot = ? WHERE id = ?", (count, json.dumps(clean_also(also, row["species"])), shot, int(visit_id)))

    def update_visit(self, visit_id: int, patch: dict) -> dict | None:
        # Read and write in one locked transaction so a concurrent identification
        # cannot be overwritten by a stale copy (e.g. a notes-only edit).
        with self.lock, self._connect() as conn:
            result = self._update_visit(conn, visit_id, patch)
            if result and result.get("species") and not result.get("empty"):
                for name in [result["species"]] + [o["species"] for o in result["also"]]:
                    self._remember(conn, name)
        return result

    def _update_visit(self, conn: sqlite3.Connection, visit_id: int, patch: dict) -> dict | None:
        row = conn.execute("SELECT * FROM visits WHERE id = ?", (int(visit_id),)).fetchone()
        current = self._row(row)
        if current is None:
            return None
        if isinstance(patch.get("species"), str):
            patch = {**patch, "species": bird_names.proper(patch["species"])}
        species = current.get("species")
        confidence = current.get("confidence")
        verified = current.get("verified")
        empty = current.get("empty")
        notes = current.get("notes") or ""
        status = current.get("status") or "pending"
        detections = current.get("detections") or []

        if "species" in patch:
            species = patch.get("species")
            if species is not None:
                species = str(species).strip() or None
        if "confidence" in patch and patch.get("confidence") is not None:
            confidence = float(patch["confidence"])
        if "notes" in patch:
            notes = str(patch.get("notes") or "")
        if "detections" in patch and isinstance(patch.get("detections"), list):
            detections = patch["detections"]
        if patch.get("empty") in (True, 1, "1", "true", "yes"):
            empty = True
            species = None
            confidence = None
            verified = True
            status = "empty"
        elif patch.get("empty") in (False, 0, "0", "false", "no"):
            empty = False
            if status == "empty":
                status = "pending"
        if "species" in patch and species and empty and "empty" not in patch:
            # Naming a species on an empty visit means it was not empty after all.
            empty = False
            if status == "empty":
                status = "pending"
        if "verified" in patch:
            verified = _strict_bool(patch.get("verified"))
        if "species" in patch and species and not empty:
            verified = True if "verified" not in patch else _strict_bool(patch.get("verified"))
            confidence = 1.0 if verified and "confidence" not in patch else confidence
        if empty:
            status = "empty"
        elif verified:
            status = "verified"
        elif "verified" in patch or status in ("verified", "empty"):
            status = "identified" if species else "pending"

        if isinstance(patch.get("favorite"), bool):
            conn.execute("UPDATE visits SET favorite = ? WHERE id = ?", (int(patch["favorite"]), int(visit_id)))
        also = clean_also(patch["also"] if isinstance(patch.get("also"), list) else current["also"], species) if species and not empty else []
        count = current["count"] if species == current.get("species") else 1
        if type(patch.get("count")) is int:
            count = min(99, max(1, patch["count"]))
        conn.execute(
            """UPDATE visits
               SET species = ?, confidence = ?, detections = ?, verified = ?, empty = ?,
                   status = ?, notes = ?, updated = ?, also = ?, flock = ?
               WHERE id = ?""",
            (
                species,
                confidence,
                json.dumps(detections or []),
                1 if verified else 0,
                1 if empty else 0,
                status,
                notes,
                time.time(),
                json.dumps(also),
                count,
                int(visit_id),
            ),
        )
        row = conn.execute("SELECT * FROM visits WHERE id = ?", (int(visit_id),)).fetchone()
        return self._row(row)

    def remember_species(self, name: str) -> None:
        with self.lock, self._connect() as conn:
            self._remember(conn, name)

    @staticmethod
    def _remember(conn: sqlite3.Connection, name: str) -> None:
        name = (name or "").strip()
        if not name:
            return
        now = time.time()
        conn.execute(
            """INSERT INTO species (name, first_seen, last_seen) VALUES (?, ?, ?)
               ON CONFLICT(name) DO UPDATE SET last_seen = excluded.last_seen""",
            (name, now, now),
        )

    def list_visits(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
        species: str | None = None,
        status: str | None = None,
        camera: str | None = None,
        since: float | None = None,
    ) -> list[dict]:
        clauses = []
        values: list = []
        if species:
            clauses.append(HAS_SPECIES)
            values += [species, species]
        if status:
            clauses.append("status = ?")
            values.append(status)
        if camera:
            clauses.append("camera = ?")
            values.append(camera)
        if since is not None:
            clauses.append("ts >= ?")
            values.append(float(since))
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        limit = max(1, min(int(limit), 500))
        offset = max(0, int(offset))
        sql = f"SELECT * FROM visits{where} ORDER BY ts DESC, id DESC LIMIT ? OFFSET ?"
        values.extend([limit, offset])
        with self.lock, self._connect() as conn:
            rows = conn.execute(sql, values).fetchall()
        return [self._row(r) for r in rows]

    def _day_start(self, days_ago: int = 0) -> float:
        now = datetime.now(self.tz)
        start = (now - timedelta(days=days_ago)).replace(hour=0, minute=0, second=0, microsecond=0)
        return start.timestamp()

    def summary(self) -> dict:
        today = self._day_start(0)
        week = self._day_start(6)
        with self.lock, self._connect() as conn:
            rows = conn.execute(
                """SELECT species, COUNT(*) AS all_time,
                          SUM(ts >= ?) AS week, SUM(ts >= ?) AS today
                   FROM sightings GROUP BY species""",
                (week, today),
            ).fetchall()
            total = conn.execute("SELECT COUNT(*) AS n FROM visits WHERE empty = 0").fetchone()["n"]
            pending = conn.execute(
                "SELECT COUNT(*) AS n FROM visits WHERE verified = 0 AND empty = 0"
            ).fetchone()["n"]
            today_visits = conn.execute(
                "SELECT COUNT(*) AS n FROM visits WHERE ts >= ? AND empty = 0", (today,)
            ).fetchone()["n"]

        def leaderboard(period: str) -> list[dict]:
            counts = [{"species": r["species"], "count": r[period]} for r in rows if r[period]]
            return sorted(counts, key=lambda c: (-c["count"], c["species"]))

        return {
            "today": {
                "visits": today_visits,
                "species": leaderboard("today"),
            },
            "week": {"species": leaderboard("week")},
            "all_time": {"visits": total, "species": leaderboard("all_time")},
            "pending_review": pending,
            "timezone": str(self.tz),
        }

    def regulars(self) -> set[str]:
        """The kinds that have been named as the main bird of a visit."""
        with self.lock, self._connect() as conn:
            return {r["species"] for r in conn.execute("SELECT DISTINCT species FROM visits WHERE empty = 0 AND COALESCE(species, '') != ''")}

    def life_list(self) -> list[dict]:
        """Every kind of bird that has been here, the newest arrival first."""
        with self.lock, self._connect() as conn:
            rows = conn.execute("""SELECT species, COUNT(*) AS visits, MIN(ts) AS first, MAX(ts) AS last, MAX(count) AS most, SUM(verified) AS verified
                                   FROM sightings GROUP BY species ORDER BY first DESC""").fetchall()
            out = []
            for r in rows:
                if is_animal(r["species"]):
                    continue
                months = [0] * 12
                hours = [0] * 24
                days = set()
                for s in conn.execute("SELECT ts FROM sightings WHERE species = ?", (r["species"],)):
                    at = datetime.fromtimestamp(s["ts"], self.tz)
                    months[at.month - 1] += 1
                    hours[at.hour] += 1
                    days.add(at.date())
                best = conn.execute("""SELECT * FROM visits WHERE species = ? AND empty = 0 AND snapshot_path IS NOT NULL
                                       ORDER BY COALESCE(favorite, 0) DESC, verified DESC, COALESCE(shot, 0) DESC, confidence DESC, ts DESC LIMIT 1""", (r["species"],)).fetchone()
                out.append({"species": r["species"], "visits": r["visits"], "first": r["first"], "last": r["last"], "most": r["most"], "verified": r["verified"],
                            "days": len(days), "months": months, "hours": hours, "best": self._row(best)})
        return out

    def species_list(self) -> dict:
        with self.lock, self._connect() as conn:
            rows = conn.execute(
                """SELECT species AS name, COUNT(*) AS count,
                          MAX(ts) AS last_seen
                   FROM sightings
                   GROUP BY species
                   ORDER BY count DESC, name ASC"""
            ).fetchall()
        observed = [
            {"species": r["name"], "count": r["count"], "last_seen": r["last_seen"]}
            for r in rows
        ]
        names = _dedupe([r["species"] for r in observed] + SUGGESTED_SPECIES)
        return {"observed": observed, "suggestions": names, "known": list(bird_names.known()[0])}
