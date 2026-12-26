"""SQLite visit log for Roost's built-in bird feeder history.

The database file is roost.sqlite3 inside the data directory. It is independent
of any other bird-visit application.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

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
CREATE INDEX IF NOT EXISTS visits_ts ON visits(ts);
CREATE INDEX IF NOT EXISTS visits_species ON visits(species);

CREATE TABLE IF NOT EXISTS species (
    name TEXT PRIMARY KEY,
    scientific TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL DEFAULT 'bird',
    first_seen REAL,
    last_seen REAL
);
"""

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
        with self._connect() as conn:
            conn.executescript(SCHEMA)

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(self.path, timeout=30)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _row(self, row: sqlite3.Row | None) -> dict | None:
        if row is None:
            return None
        item = dict(row)
        try:
            item["detections"] = json.loads(item.get("detections") or "[]")
        except Exception:
            item["detections"] = []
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
        return self.get(visit_id)

    def set_identification(
        self,
        visit_id: int,
        *,
        species: str | None,
        confidence: float | None,
        detections: list | None,
        status: str,
        backend: str,
    ) -> dict | None:
        current = self.get(visit_id)
        if current is None:
            return None
        if current.get("verified"):
            return current
        with self.lock, self._connect() as conn:
            conn.execute(
                """UPDATE visits
                   SET species = ?, confidence = ?, detections = ?, status = ?, backend = ?, updated = ?
                   WHERE id = ? AND verified = 0""",
                (
                    species,
                    confidence,
                    json.dumps(detections or []),
                    status,
                    backend or "",
                    time.time(),
                    int(visit_id),
                ),
            )
        if species:
            self.remember_species(species)
        return self.get(visit_id)

    def update_visit(self, visit_id: int, patch: dict) -> dict | None:
        # Read and write under one lock so a concurrent identification cannot be
        # overwritten by a stale copy (e.g. a notes-only edit).
        with self.lock:
            result = self._update_visit_locked(visit_id, patch)
        if result and result.get("species") and not result.get("empty"):
            self.remember_species(result["species"])
        return result

    def _update_visit_locked(self, visit_id: int, patch: dict) -> dict | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM visits WHERE id = ?", (int(visit_id),)).fetchone()
        current = self._row(row)
        if current is None:
            return None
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

        with self._connect() as conn:
            conn.execute(
                """UPDATE visits
                   SET species = ?, confidence = ?, detections = ?, verified = ?, empty = ?,
                       status = ?, notes = ?, updated = ?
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
                    int(visit_id),
                ),
            )
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM visits WHERE id = ?", (int(visit_id),)).fetchone()
        return self._row(row)

    def remember_species(self, name: str) -> None:
        name = (name or "").strip()
        if not name:
            return
        now = time.time()
        with self.lock, self._connect() as conn:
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
            clauses.append("species = ?")
            values.append(species)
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

    def _counts(self, since: float | None) -> list[dict]:
        sql = """SELECT species, COUNT(*) AS count
                 FROM visits
                 WHERE empty = 0 AND species IS NOT NULL AND species != ''"""
        values: list = []
        if since is not None:
            sql += " AND ts >= ?"
            values.append(since)
        sql += " GROUP BY species ORDER BY count DESC, species ASC"
        with self.lock, self._connect() as conn:
            rows = conn.execute(sql, values).fetchall()
        return [{"species": r["species"], "count": r["count"]} for r in rows]

    def summary(self) -> dict:
        today = self._day_start(0)
        week = self._day_start(6)
        with self.lock, self._connect() as conn:
            total = conn.execute("SELECT COUNT(*) AS n FROM visits").fetchone()["n"]
            pending = conn.execute(
                "SELECT COUNT(*) AS n FROM visits WHERE verified = 0 AND empty = 0"
            ).fetchone()["n"]
            today_visits = conn.execute(
                "SELECT COUNT(*) AS n FROM visits WHERE ts >= ?", (today,)
            ).fetchone()["n"]
        return {
            "today": {
                "visits": today_visits,
                "species": self._counts(today),
            },
            "week": {"species": self._counts(week)},
            "all_time": {"visits": total, "species": self._counts(None)},
            "pending_review": pending,
            "timezone": str(self.tz),
        }

    def species_list(self) -> dict:
        with self.lock, self._connect() as conn:
            rows = conn.execute(
                """SELECT COALESCE(species, '') AS name, COUNT(*) AS count,
                          MAX(ts) AS last_seen
                   FROM visits
                   WHERE empty = 0 AND species IS NOT NULL AND species != ''
                   GROUP BY species
                   ORDER BY count DESC, name ASC"""
            ).fetchall()
        observed = [
            {"species": r["name"], "count": r["count"], "last_seen": r["last_seen"]}
            for r in rows
        ]
        names = _dedupe([r["species"] for r in observed] + SUGGESTED_SPECIES)
        return {"observed": observed, "suggestions": names}
