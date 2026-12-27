"""Full Birds API for Roost: review queue, gallery, patterns, dataset export and model settings.

This module is the single integration point for every ``/api/birds/...`` request.
It is pure Python stdlib and builds on the existing ``db.VisitDB`` and
``bird_id.BirdIdentifier`` objects; it never changes their schema.

Typical wiring in ``server.py``::

    from birds_api import BirdsRouter
    STATE.birds_api = BirdsRouter(STATE.db, STATE.birds, STATE.cfg, data_dir=STATE.data)

    # inside do_GET / do_POST / do_PUT / do_PATCH, after auth:
    if path.startswith("/api/birds"):
        resp = STATE.birds_api.handle(self.command, path, urlparse(self.path).query,
                                      body, self.headers.get("Content-Type") or "")
        return send_response(self, resp)

Every response is a ``BirdsResponse``: a 3-tuple ``(status_code, content_type,
body_bytes)`` that also carries ``.headers`` (used for the export
``Content-Disposition``) so existing ``_send`` helpers keep working.
"""
from __future__ import annotations

import csv
import io
import json
import os
import re
import tempfile
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

try:
    from db import HAS_SPECIES, SUGGESTED_SPECIES, _dedupe
except Exception:  # pragma: no cover - db always ships with Roost
    SUGGESTED_SPECIES = []

    def _dedupe(items):
        seen, out = set(), []
        for item in items:
            if item not in seen:
                seen.add(item)
                out.append(item)
        return out

from empties import BY_KEY, PERSON, Empties

JSON_TYPE = "application/json"
MODEL_FILE = "birds_model.json"
BACKENDS = ["auto", "onnx", "tflite", "huggingface", "speciesnet", "openai", "roost", "pending"]
DEFAULT_CONFIDENCE_THRESHOLD = 0.5
DEFAULT_AUTO_VERIFY_THRESHOLD = 0.9
MAX_BULK = 5000  # visits confirmed or reopened by one bulk request
MAX_LIMIT = 500
MAX_DAYS = 3660

_REVIEW_RE = re.compile(r"^/api/birds/review/([^/]+)/(confirm|empty|reopen)/?$")
_VISIT_RE = re.compile(r"^/api/birds/visits/([^/]+)/?$")


class BirdsResponse(tuple):
    """``(status_code, content_type, body_bytes)`` plus optional extra headers."""

    def __new__(cls, status: int, content_type: str, body: bytes, headers: dict | None = None):
        obj = super().__new__(cls, (int(status), str(content_type), bytes(body)))
        obj.headers = dict(headers or {})
        return obj

    @property
    def status(self) -> int:
        return self[0]

    @property
    def content_type(self) -> str:
        return self[1]

    @property
    def body(self) -> bytes:
        return self[2]


def json_response(status: int, obj, headers: dict | None = None) -> BirdsResponse:
    return BirdsResponse(status, JSON_TYPE, json.dumps(obj, default=str).encode("utf-8"), headers)


def error_response(status: int, message: str) -> BirdsResponse:
    return json_response(status, {"error": message})


def required_role(method: str, path: str) -> str:
    """Minimum share role a request needs: reads are ``viewer``, changes are ``operator``, settings ``admin``."""
    if path.rstrip("/") == "/api/birds/settings" and method.upper() not in ("GET", "HEAD"):
        return "admin"
    return "viewer" if method.upper() in ("GET", "HEAD") else "operator"


def send_response(handler, resp) -> None:
    """Write a BirdsResponse to a BaseHTTPRequestHandler, including extra headers."""
    status, content_type, body = resp[0], resp[1], resp[2]
    handler.send_response(status)
    handler.send_header("Content-Type", content_type)
    handler.send_header("Content-Length", str(len(body)))
    for key, value in (getattr(resp, "headers", None) or {}).items():
        handler.send_header(key, value)
    handler.end_headers()
    if handler.command != "HEAD":
        handler.wfile.write(body)


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------

def _norm_query(query) -> dict[str, list[str]]:
    if query is None:
        return {}
    if isinstance(query, dict):
        out = {}
        for key, value in query.items():
            if isinstance(value, (list, tuple)):
                out[str(key)] = [str(v) for v in value]
            elif value is None:
                out[str(key)] = []
            else:
                out[str(key)] = [str(value)]
        return out
    if isinstance(query, bytes):
        query = query.decode("utf-8", "replace")
    text = str(query)
    if "?" in text:
        text = text.split("?", 1)[1]
    return parse_qs(text, keep_blank_values=True)


def _q1(query: dict, key: str, default=None):
    values = query.get(key)
    if not values:
        return default
    value = values[0]
    return default if value == "" else value


def _int_param(query: dict, key: str, default: int, low: int, high: int) -> int:
    raw = _q1(query, key)
    if raw is None:
        return default
    try:
        value = int(str(raw).strip())
    except ValueError:
        raise ValueError("%s must be an integer" % key)
    return max(low, min(value, high))


def _parse_json_body(body) -> dict:
    if body is None or body == b"" or body == "":
        return {}
    if isinstance(body, dict):
        return body
    if isinstance(body, bytes):
        try:
            body = body.decode("utf-8")
        except UnicodeDecodeError:
            raise ValueError("invalid json")
    try:
        data = json.loads(body or "{}")
    except json.JSONDecodeError:
        raise ValueError("invalid json")
    if not isinstance(data, dict):
        raise ValueError("body must be a JSON object")
    return data


def _extract_image(content_type: str, body: bytes) -> bytes:
    """Raw image body, or the first file part of a multipart/form-data upload."""
    if not body:
        return b""
    content_type = content_type or ""
    if "multipart/form-data" in content_type and "boundary=" in content_type:
        boundary = content_type.split("boundary=", 1)[1].strip().strip('"').encode()
        for part in body.split(b"--" + boundary):
            if b"Content-Disposition" not in part:
                continue
            header, _, data = part.partition(b"\r\n\r\n")
            if not data:
                continue
            data = data.rstrip(b"\r\n")
            if b"filename=" in header or b'name="image"' in header or b'name="file"' in header:
                return data
        return b""
    return body


def _as_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _threshold(value, name: str) -> float:
    if isinstance(value, bool):
        raise ValueError("%s must be a number between 0 and 1" % name)
    number = _as_float(value)
    if number is None or number != number or not 0.0 <= number <= 1.0:
        raise ValueError("%s must be a number between 0 and 1" % name)
    return round(number, 4)


def _atomic_write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix="." + path.name, dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, sort_keys=True)
            fh.write("\n")
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


# --------------------------------------------------------------------------
# router
# --------------------------------------------------------------------------

class BirdsRouter:
    """Handles every ``/api/birds/...`` request for Roost."""

    def __init__(self, db, classifier=None, config: dict | None = None, data_dir=None, empties=None):
        self.db = db
        self.classifier = classifier
        self.config = config if isinstance(config, dict) else {}
        if data_dir:
            self.data_dir = Path(data_dir)
        elif self.config.get("data_dir"):
            self.data_dir = Path(str(self.config["data_dir"]))
        else:
            self.data_dir = Path(getattr(db, "path", ".")).parent
        self.empties = empties or Empties(db, self.data_dir)
        self.model_path_file = self.data_dir / MODEL_FILE
        self.lock = threading.RLock()
        self._saved = self._load_saved()
        self._apply_saved()

    # ---- public entry points -------------------------------------------------

    def handles(self, path: str) -> bool:
        path = urlsplit(path or "").path
        return path == "/api/birds" or path.startswith("/api/birds/")

    def handle(self, method: str, path: str, query=None, body: bytes = b"", content_type: str = "") -> BirdsResponse:
        """Dispatch one request. Always returns a BirdsResponse (never raises)."""
        try:
            return self._dispatch(method, path, query, body, content_type)
        except ValueError as exc:
            return error_response(400, str(exc))
        except Exception as exc:  # keep the HTTP server alive on unexpected errors
            return error_response(500, "birds api error: %s" % type(exc).__name__)

    # alias for callers that prefer a verb name
    dispatch = handle

    def __call__(self, method, path, query=None, body=b"", content_type="") -> BirdsResponse:
        return self.handle(method, path, query, body, content_type)

    # ---- routing -------------------------------------------------------------

    def _dispatch(self, method, path, query, body, content_type) -> BirdsResponse:
        method = (method or "GET").upper()
        if method == "HEAD":
            method = "GET"
        raw_path = urlsplit(path or "").path
        if "?" in (path or "") and query in (None, "", {}):
            query = path
        q = _norm_query(query)
        p = raw_path.rstrip("/") if len(raw_path) > 1 else raw_path
        if not self.handles(p):
            return error_response(404, "not found")

        routes = {
            "/api/birds/review": {"GET": self.review},
            "/api/birds/review/groups": {"GET": self.review_groups},
            "/api/birds/review/bulk-confirm": {"POST": self.bulk_confirm},
            "/api/birds/review/bulk-reopen": {"POST": self.bulk_reopen},
            "/api/birds/review/bulk-empty": {"POST": self.bulk_empty},
            "/api/birds/gallery": {"GET": self.gallery},
            "/api/birds/patterns": {"GET": self.patterns},
            "/api/birds/life-list": {"GET": lambda q: json_response(200, {"species": self.db.life_list()})},
            "/api/birds/dataset": {"GET": self.dataset},
            "/api/birds/dataset/export": {"GET": self.dataset_export},
            "/api/birds/model": {"GET": self.model_get, "PUT": self.model_put, "POST": self.model_put,
                                 "PATCH": self.model_put},
            "/api/birds/settings": {"GET": self.settings_get, "PUT": self.settings_put, "PATCH": self.settings_put},
            "/api/birds/summary": {"GET": self.summary},
            "/api/birds/visits": {"GET": self.visits},
            "/api/birds/species": {"GET": self.species},
            "/api/birds/classifier": {"GET": self.classifier_status},
            "/api/birds/identify": {"POST": self.identify},
        }
        if p in routes:
            fn = routes[p].get(method)
            if fn is None:
                return self._method_not_allowed(sorted(routes[p]))
            if p == "/api/birds/identify":
                return fn(body, content_type)
            if method != "GET":
                return fn(body)
            return fn(q)

        m = _REVIEW_RE.match(p)
        if m:
            if method not in ("POST", "PUT", "PATCH"):
                return self._method_not_allowed(["POST"])
            visit_id = self._visit_id(m.group(1))
            action = m.group(2)
            if action == "confirm":
                return self.confirm(visit_id, body)
            if action == "empty":
                return self.mark_empty(visit_id, body)
            return self.reopen(visit_id, body)

        m = _VISIT_RE.match(p)
        if m:
            visit_id = self._visit_id(m.group(1))
            if method == "GET":
                return self.visit_get(visit_id)
            if method in ("PATCH", "PUT", "POST"):
                return self.visit_update(visit_id, body)
            return self._method_not_allowed(["GET", "PATCH"])

        return error_response(404, "not found")

    @staticmethod
    def _method_not_allowed(allowed: list[str]) -> BirdsResponse:
        return json_response(405, {"error": "method not allowed", "allowed": allowed},
                             {"Allow": ", ".join(allowed)})

    @staticmethod
    def _visit_id(raw: str) -> int:
        raw = unquote(raw)
        if not raw.isdigit():
            raise ValueError("bad visit id")
        return int(raw)

    # ---- time helpers --------------------------------------------------------

    @property
    def tz(self):
        return getattr(self.db, "tz", None)

    def _local(self, ts: float) -> datetime:
        return datetime.fromtimestamp(float(ts), self.tz)

    def _iso(self, ts) -> str | None:
        if ts is None:
            return None
        return self._local(ts).isoformat(timespec="seconds")

    def _parse_bound(self, value: str, end: bool) -> float:
        """Parse from/to: unix seconds, YYYY-MM-DD (local day) or ISO datetime."""
        text = str(value).strip()
        if re.fullmatch(r"\d+(\.\d+)?", text):
            return float(text)
        try:
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
                day = date.fromisoformat(text)
                start = datetime(day.year, day.month, day.day, tzinfo=self.tz)
                if end:
                    nxt = day + timedelta(days=1)
                    return datetime(nxt.year, nxt.month, nxt.day, tzinfo=self.tz).timestamp()
                return start.timestamp()
            dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            raise ValueError("dates must be YYYY-MM-DD, ISO datetime, or unix seconds")
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=self.tz)
        return dt.timestamp()

    # ---- SQL helpers ---------------------------------------------------------

    def _rows(self, sql: str, values=()) -> list[dict]:
        with self.db.lock, self.db._connect() as conn:
            rows = conn.execute(sql, tuple(values)).fetchall()
        return [dict(r) for r in rows]

    def _one(self, sql: str, values=()) -> dict:
        rows = self._rows(sql, values)
        return rows[0] if rows else {}

    def _visits_from_rows(self, rows: list[dict]) -> list[dict]:
        return [self.db._row(r) for r in rows]

    def _pending_count(self) -> int:
        return int(self._one("SELECT COUNT(*) AS n FROM visits WHERE verified = 0 AND empty = 0").get("n") or 0)

    def suggested_species(self, limit: int = 12) -> list[str]:
        """Most frequent species seen so far, topped up with common feeder visitors."""
        return _dedupe(self._species_names() + list(SUGGESTED_SPECIES))[:limit]

    def _species_names(self) -> list[str]:
        rows = self._rows(
            """SELECT species, COUNT(*) AS n FROM sightings
               GROUP BY species ORDER BY n DESC, species ASC"""
        )
        return [r["species"] for r in rows]

    # ---- review queue --------------------------------------------------------

    # What each queue on the Review screen holds.
    QUEUES = {
        "review": "verified = 0 AND empty = 0",
        "imported": "source = 'import' AND verified = 0 AND empty = 0",
        "filed": "verified = 0 AND empty = 1",
        "empty": "verified = 1 AND empty = 1",
        "labelled": "verified = 1 AND empty = 0",
    }

    def review(self, q: dict) -> BirdsResponse:
        limit = _int_param(q, "limit", 50, 1, MAX_LIMIT)
        offset = _int_param(q, "offset", 0, 0, 10_000_000)
        queue = str(_q1(q, "queue", "review"))
        if queue not in self.QUEUES:
            raise ValueError("queue must be one of " + ", ".join(self.QUEUES))
        rows = self._rows(
            "SELECT * FROM visits WHERE " + self.QUEUES[queue] + " ORDER BY ts DESC, id DESC LIMIT ? OFFSET ?",
            (limit, offset),
        )
        counts = self._one("SELECT " + ", ".join(f"SUM({where}) AS {name}" for name, where in self.QUEUES.items()) + " FROM visits")
        visits = self._visits_from_rows(rows)
        for visit in visits:
            visit["suggested"] = self._visit_suggestions(visit)
        return json_response(200, {
            "visits": visits,
            "pending_count": self._pending_count(),
            "queue": queue,
            "counts": {name: int(counts.get(name) or 0) for name in self.QUEUES},
            "suggested_species": self.suggested_species(),
            "limit": limit,
            "offset": offset,
        })

    @staticmethod
    def _visit_suggestions(visit: dict, k: int = 3) -> list[dict]:
        out = []
        for det in visit.get("detections") or []:
            if isinstance(det, dict) and det.get("species"):
                out.append({"species": str(det["species"]), "confidence": det.get("confidence")})
        if not out and visit.get("species"):
            out.append({"species": visit["species"], "confidence": visit.get("confidence")})
        return out[:k]

    def confirm(self, visit_id: int, body) -> BirdsResponse:
        data = _parse_json_body(body)
        patch: dict = {"verified": True, "empty": False}
        species = data.get("species")
        if species is not None and str(species).strip():
            patch["species"] = str(species).strip()
        if "notes" in data:
            patch["notes"] = str(data.get("notes") or "")
        for key in ("also", "count"):
            if key in data:
                patch[key] = data[key]
        visit = self.db.update_visit(visit_id, patch)
        if visit is None:
            return error_response(404, "visit not found")
        return json_response(200, {"ok": True, "visit": visit, "pending_count": self._pending_count()})

    def review_groups(self, q: dict) -> BirdsResponse:
        """Unreviewed visits per species at or above a confidence, for confirming them together."""
        raw = _q1(q, "min_confidence")
        floor = _threshold(DEFAULT_AUTO_VERIFY_THRESHOLD if raw is None else raw, "min_confidence")
        rows = self._rows(
            """SELECT species, COUNT(*) AS count, MAX(id) AS up_to_id FROM visits
               WHERE verified = 0 AND empty = 0 AND species IS NOT NULL AND species != '' AND confidence >= ?
               GROUP BY species ORDER BY count DESC, species ASC""",
            (floor,),
        )
        return json_response(200, {
            "groups": rows, "min_confidence": floor, "pending_count": self._pending_count()})

    def bulk_confirm(self, body) -> BirdsResponse:
        """Confirm every unreviewed visit of one species at or above a confidence.

        ``up_to_id`` limits it to visits that existed when the caller looked, so a
        bird that lands meanwhile is not confirmed unseen. The model's confidence is kept.
        """
        data = _parse_json_body(body)
        species = data.get("species")
        if not isinstance(species, str) or not species.strip():
            raise ValueError("species is required")
        floor = _threshold(data.get("min_confidence"), "min_confidence")
        up_to = data.get("up_to_id")
        if isinstance(up_to, bool) or not isinstance(up_to, int):
            raise ValueError("up_to_id must be a visit id")
        with self.db.lock, self.db._connect() as conn:
            ids = [r["id"] for r in conn.execute(
                """SELECT id FROM visits WHERE verified = 0 AND empty = 0
                   AND species = ? AND confidence >= ? AND id <= ? ORDER BY id DESC LIMIT ?""",
                (species.strip(), floor, up_to, MAX_BULK),
            )]
            now = time.time()
            conn.executemany("UPDATE visits SET verified = 1, status = 'verified', updated = ? WHERE id = ?",
                             [(now, i) for i in ids])
        return json_response(200, {
            "ok": True, "confirmed": len(ids), "ids": ids, "pending_count": self._pending_count()})

    @staticmethod
    def _ids(body) -> list[int]:
        ids = _parse_json_body(body).get("ids")
        if not isinstance(ids, list) or not ids or len(ids) > MAX_BULK or not all(type(i) is int for i in ids):
            raise ValueError("ids must be a list of 1 to %d visit ids" % MAX_BULK)
        return ids

    def bulk_empty(self, body) -> BirdsResponse:
        """Agree that these visits, which Roost has filed as Empty, are that."""
        ids, now = self._ids(body), time.time()
        with self.db.lock, self.db._connect() as conn:
            done = conn.executemany("UPDATE visits SET verified = 1, updated = ? WHERE id = ? AND empty = 1 AND verified = 0", [(now, i) for i in ids]).rowcount
        return json_response(200, {"ok": True, "confirmed": done, "pending_count": self._pending_count()})

    def bulk_reopen(self, body) -> BirdsResponse:
        """Undo a bulk confirm: send those visits back to the review queue."""
        ids = self._ids(body)
        with self.db.lock, self.db._connect() as conn:
            now = time.time()
            reopened = conn.executemany(
                """UPDATE visits SET verified = 0, updated = ?,
                          status = CASE WHEN COALESCE(species, '') = '' THEN 'pending' ELSE 'identified' END
                   WHERE id = ? AND verified = 1 AND empty = 0""",
                [(now, i) for i in ids],
            ).rowcount
        return json_response(200, {"ok": True, "reopened": reopened, "pending_count": self._pending_count()})

    def mark_empty(self, visit_id: int, body) -> BirdsResponse:
        data = _parse_json_body(body)
        patch: dict = {"empty": True}
        if "notes" in data:
            patch["notes"] = str(data.get("notes") or "")
        if self.db.update_visit(visit_id, patch) is None:
            return error_response(404, "visit not found")
        # Spec: species is the empty string (db.update_visit stores NULL). A person counts as no bird.
        with self.db.lock, self.db._connect() as conn:
            conn.execute(
                "UPDATE visits SET species = ?, verified = 1, empty = 1, status = 'empty', updated = ? WHERE id = ?",
                (PERSON if data.get("person") is True else "", time.time(), visit_id),
            )
            row = conn.execute("SELECT * FROM visits WHERE id = ?", (visit_id,)).fetchone()
        visit = self.db._row(row)
        return json_response(200, {"ok": True, "visit": visit, "pending_count": self._pending_count()})

    def reopen(self, visit_id: int, body) -> BirdsResponse:
        """Send a reviewed visit back to the review queue."""
        data = _parse_json_body(body)
        current = self.db.get(visit_id)
        if current is None:
            return error_response(404, "visit not found")
        species = None if current.get("empty") else current.get("species")
        status = "identified" if species else "pending"
        now = time.time()
        notes = str(data.get("notes") or "") if "notes" in data else (current.get("notes") or "")
        with self.db.lock, self.db._connect() as conn:
            conn.execute(
                """UPDATE visits SET verified = 0, empty = 0, species = ?, status = ?, notes = ?, updated = ?, triage = 'kept', triaged = ?
                   WHERE id = ?""",
                (species, status, notes, now, now, visit_id),
            )
        return json_response(200, {"ok": True, "visit": self.db.get(visit_id), "pending_count": self._pending_count()})

    # ---- gallery -------------------------------------------------------------

    def _gallery_filters(self, q: dict) -> tuple[str, list]:
        clauses: list[str] = []
        values: list = []
        species = _q1(q, "species")
        if species:
            clauses.append(HAS_SPECIES)
            values += [species, species]
        status = str(_q1(q, "status", "all")).strip().lower()
        if status in ("", "all"):
            pass
        elif status == "birds":
            clauses.append("empty = 0 AND COALESCE(species, '') != ''")
        elif status == "verified":
            clauses.append("verified = 1 AND empty = 0")
        elif status in ("pending", "unverified"):
            clauses.append("verified = 0 AND empty = 0")
        elif status == "empty":
            clauses.append("empty = 1")
        elif status == "identified":
            clauses.append("status = ?")
            values.append(status)
        else:
            raise ValueError("status must be one of all, birds, verified, pending, empty")
        start = _q1(q, "from")
        if start is not None:
            clauses.append("ts >= ?")
            values.append(self._parse_bound(start, end=False))
        end = _q1(q, "to")
        if end is not None:
            clauses.append("ts < ?")
            values.append(self._parse_bound(end, end=True))
        camera = _q1(q, "camera")
        if camera:
            clauses.append("camera = ?")
            values.append(camera)
        text = _q1(q, "q")
        if text:
            like = "%" + str(text).replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            clauses.append(
                "(COALESCE(species,'') LIKE ? ESCAPE '\\' OR COALESCE(also,'') LIKE ? ESCAPE '\\' OR COALESCE(notes,'') LIKE ? ESCAPE '\\' "
                "OR COALESCE(camera,'') LIKE ? ESCAPE '\\' OR COALESCE(source,'') LIKE ? ESCAPE '\\')"
            )
            values.extend([like, like, like, like, like])
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        return where, values

    def gallery(self, q: dict) -> BirdsResponse:
        limit = _int_param(q, "limit", 60, 1, MAX_LIMIT)
        offset = _int_param(q, "offset", 0, 0, 10_000_000)
        where, values = self._gallery_filters(q)
        total = int(self._one("SELECT COUNT(*) AS n FROM visits" + where, values).get("n") or 0)
        around, near = self._gallery_filters({**q, "status": ["all"]})
        counts = self._one("""SELECT SUM(empty = 0 AND COALESCE(species, '') != '') AS birds, SUM(empty = 0 AND verified = 0) AS pending,
                                     SUM(empty = 1) AS empty FROM visits""" + around, near)
        rows = self._rows(
            "SELECT * FROM visits" + where + " ORDER BY ts DESC, id DESC LIMIT ? OFFSET ?",
            values + [limit, offset],
        )
        return json_response(200, {
            "visits": self._visits_from_rows(rows),
            "total": total,
            "limit": limit,
            "offset": offset,
            "species": self._species_names(),
            "counts": {k: int(v or 0) for k, v in counts.items()},  # the same filters, for every status
            "filters": {
                "species": _q1(q, "species"),
                "status": str(_q1(q, "status", "all")).lower(),
                "from": _q1(q, "from"),
                "to": _q1(q, "to"),
                "q": _q1(q, "q"),
            },
        })

    # ---- patterns ------------------------------------------------------------

    def patterns(self, q: dict) -> BirdsResponse:
        days = _int_param(q, "days", 30, 1, MAX_DAYS)
        now = time.time()
        today = self._local(now).date()
        first = today - timedelta(days=days - 1)
        start = datetime(first.year, first.month, first.day, tzinfo=self.tz).timestamp()
        rows = self._rows(
            "SELECT ts, species, confidence, verified, empty FROM visits WHERE ts >= ? AND ts <= ? ORDER BY ts ASC",
            (start, now),
        )

        hourly = [0] * 24
        per_day: dict[str, dict] = {}
        day = first
        while day <= today:
            per_day[day.isoformat()] = {"date": day.isoformat(), "count": 0, "unique_species": 0, "_species": set()}
            day += timedelta(days=1)

        stats: dict[str, dict] = {}
        totals = {"visits": 0, "verified": 0, "pending": 0, "empty": 0, "unique_species": 0}
        all_species = set()
        for r in rows:
            local = self._local(r["ts"])
            key = local.date().isoformat()
            empty = bool(r["empty"])
            verified = bool(r["verified"])
            species = (r["species"] or "").strip()
            totals["visits"] += 1
            if empty:
                totals["empty"] += 1
                continue
            if verified:
                totals["verified"] += 1
            else:
                totals["pending"] += 1
            hourly[local.hour] += 1
            bucket = per_day.get(key)
            if bucket is not None:
                bucket["count"] += 1
        for r in self._rows("SELECT id, ts, species, confidence, verified FROM sightings WHERE ts >= ? AND ts <= ? ORDER BY ts ASC", (start, now)):
            local, species, verified = self._local(r["ts"]), r["species"], bool(r["verified"])
            bucket = per_day.get(local.date().isoformat())
            all_species.add(species)
            if bucket is not None:
                bucket["_species"].add(species)
            s = stats.setdefault(species, {
                "species": species, "count": 0, "verified_count": 0, "_conf": [], "_hours": [0] * 24,
                "_first": r["ts"], "_last": r["ts"],
            })
            s["count"] += 1
            if verified:
                s["verified_count"] += 1
            if r["confidence"] is not None:
                s["_conf"].append(float(r["confidence"]))
            s["_hours"][local.hour] += 1
            s["_first"] = min(s["_first"], r["ts"])
            s["_last"] = max(s["_last"], r["ts"])
        totals["unique_species"] = len(all_species)

        daily = []
        for bucket in per_day.values():
            bucket["unique_species"] = len(bucket.pop("_species"))
            daily.append(bucket)

        species_stats = []
        for s in stats.values():
            hours = s.pop("_hours")
            peak = max(range(24), key=lambda h: (hours[h], -h))
            conf = s.pop("_conf")
            species_stats.append({
                "species": s["species"],
                "count": s["count"],
                "verified_count": s["verified_count"],
                "avg_confidence": round(sum(conf) / len(conf), 4) if conf else None,
                "peak_hour": peak,
                "first_seen": self._iso(s["_first"]),
                "last_seen": self._iso(s["_last"]),
                "hourly": hours,
            })
        species_stats.sort(key=lambda s: (-s["count"], s["species"]))

        busiest = max(range(24), key=lambda h: (hourly[h], -h)) if any(hourly) else None
        return json_response(200, {
            "days": days,
            "timezone": str(self.tz),
            "from": first.isoformat(),
            "to": today.isoformat(),
            "hourly": [{"hour": h, "count": hourly[h]} for h in range(24)],
            "daily": daily,
            "species_stats": species_stats,
            "totals": totals,
            "busiest_hour": busiest,
        })

    # ---- dataset -------------------------------------------------------------

    _LABELED = "(verified = 1 OR (species IS NOT NULL AND species != ''))"

    def dataset(self, q: dict | None = None) -> BirdsResponse:
        totals = self._one(
            """SELECT COUNT(*) AS total,
                      SUM(CASE WHEN """ + self._LABELED + """ THEN 1 ELSE 0 END) AS labeled,
                      SUM(CASE WHEN verified = 1 AND empty = 0 THEN 1 ELSE 0 END) AS verified,
                      SUM(CASE WHEN empty = 1 THEN 1 ELSE 0 END) AS empty_count,
                      SUM(CASE WHEN verified = 0 AND empty = 0 THEN 1 ELSE 0 END) AS pending
               FROM visits"""
        )
        breakdown = self._rows(
            """SELECT species, COUNT(*) AS count,
                      SUM(CASE WHEN verified = 1 THEN 1 ELSE 0 END) AS verified_count
               FROM sightings
               GROUP BY species ORDER BY count DESC, species ASC"""
        )
        species_breakdown = [
            {"species": r["species"], "count": int(r["count"]), "verified_count": int(r["verified_count"] or 0)}
            for r in breakdown
        ]
        return json_response(200, {
            # SUM() is NULL on an empty table.
            "total_visits": int(totals["total"] or 0),
            "labeled_count": int(totals["labeled"] or 0),
            "verified_count": int(totals["verified"] or 0),
            "empty_count": int(totals["empty_count"] or 0),
            "pending_count": int(totals["pending"] or 0),
            "species_breakdown": species_breakdown,
            "export": {
                "json": "/api/birds/dataset/export?format=json",
                "csv": "/api/birds/dataset/export?format=csv",
            },
        })

    EXPORT_FIELDS = [
        "id", "ts", "time", "camera", "species", "confidence", "count", "also", "verified", "empty", "status",
        "notes", "source", "backend", "snapshot_path", "clip_path", "snapshot_url", "clip_url",
    ]

    def dataset_export(self, q: dict) -> BirdsResponse:
        fmt = str(_q1(q, "format", "json")).strip().lower()
        if fmt not in ("json", "csv"):
            raise ValueError("format must be json or csv")
        rows = self._rows("SELECT * FROM visits WHERE " + self._LABELED + " ORDER BY ts ASC, id ASC")
        visits = self._visits_from_rows(rows)
        filename = "roost-bird-dataset.%s" % fmt
        disposition = {"Content-Disposition": 'attachment; filename="%s"' % filename}
        if fmt == "json":
            payload = {
                "exported_at": self._iso(time.time()),
                "timezone": str(self.tz),
                "count": len(visits),
                "visits": visits,
            }
            return json_response(200, payload, disposition)
        buf = io.StringIO()
        writer = csv.writer(buf, lineterminator="\n")
        writer.writerow(self.EXPORT_FIELDS + ["detections"])
        for v in visits:
            row = []
            for field in self.EXPORT_FIELDS:
                value = v.get(field)
                if isinstance(value, bool):
                    value = 1 if value else 0
                row.append("" if value is None else value)
            row.append(json.dumps(v.get("detections") or []))
            writer.writerow(row)
        return BirdsResponse(200, "text/csv; charset=utf-8", buf.getvalue().encode("utf-8"), disposition)

    # ---- model settings ------------------------------------------------------

    def _load_saved(self) -> dict:
        try:
            if self.model_path_file.is_file():
                data = json.loads(self.model_path_file.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    return data
        except Exception:
            pass
        return {}

    def _cfg_get(self, key: str, default=None):
        if self.classifier is not None and isinstance(getattr(self.classifier, "cfg", None), dict):
            if key in self.classifier.cfg:
                return self.classifier.cfg.get(key)
        return self.config.get(key, default)

    def _cfg_set(self, key: str, value) -> None:
        self.config[key] = value
        if self.classifier is not None:
            cfg = getattr(self.classifier, "cfg", None)
            if not isinstance(cfg, dict):
                cfg = {}
                try:
                    self.classifier.cfg = cfg
                except Exception:
                    return
            if cfg is not self.config:
                cfg[key] = value
            # Drop cached sessions so a new model path takes effect.
            for attr in ("_onnx", "_tflite", "_hf"):
                if hasattr(self.classifier, attr):
                    try:
                        setattr(self.classifier, attr, None)
                    except Exception:
                        pass

    _MODEL_MAP = {
        "backend": "bird_backend",
        "model_path": "bird_model_path",
        "labels_path": "bird_labels_path",
        "hf_model": "bird_hf_model",
        "endpoint_url": "bird_openai_base_url",
        "endpoint_model": "bird_openai_model",
    }

    def _apply_saved(self) -> None:
        for key, cfg_key in self._MODEL_MAP.items():
            if key in self._saved and isinstance(self._saved[key], str):
                self._cfg_set(cfg_key, self._saved[key])

    def _classifier_status(self) -> dict:
        if self.classifier is None:
            return {
                "requested": str(self._cfg_get("bird_backend", "auto") or "auto"),
                "active": "pending",
                "available": ["pending"],
                "mode": "pending-review",
                "supports": BACKENDS[1:],
                "note": "No classifier is attached.",
            }
        try:
            return dict(self.classifier.status())
        except Exception as exc:
            return {"active": "pending", "available": ["pending"], "supports": BACKENDS[1:],
                    "mode": "pending-review", "note": "classifier status failed: %s" % type(exc).__name__}

    def model_info(self) -> dict:
        status = self._classifier_status()
        supports = list(status.get("supports") or BACKENDS[1:])
        if "auto" not in supports:
            supports = ["auto"] + supports
        return {
            "backend": str(self._cfg_get("bird_backend", "auto") or "auto"),
            "model_path": str(self._cfg_get("bird_model_path", "") or ""),
            "labels_path": str(self._cfg_get("bird_labels_path", "") or ""),
            "hf_model": str(self._cfg_get("bird_hf_model", "") or ""),
            "endpoint_url": str(self._cfg_get("bird_openai_base_url", "") or ""),
            "endpoint_model": str(self._cfg_get("bird_openai_model", "") or ""),
            "endpoint_key_set": bool(self._cfg_get("bird_openai_api_key", "")),
            "confidence_threshold": float(self._saved.get("confidence_threshold", DEFAULT_CONFIDENCE_THRESHOLD)),
            "auto_verify_threshold": float(self._saved.get("auto_verify_threshold", DEFAULT_AUTO_VERIFY_THRESHOLD)),
            "auto_verify_enabled": self._saved.get("auto_verify_enabled") is True,
            "status": status,
            "supports": supports,
            "available": list(status.get("available") or ["pending"]),
            "active_backend": status.get("active", "pending"),
            "persisted": self.model_path_file.is_file(),
        }

    def apply_thresholds(self, result: dict) -> dict:
        """Apply the saved thresholds to a classifier result.

        A weak guess is not logged as a species; it stays in ``detections`` as a
        suggestion for the reviewer. A strong one is verified only if that was turned on.
        """
        confidence = _as_float(result.get("confidence"))
        if not result.get("species") or confidence is None:
            return result
        with self.lock:
            low = float(self._saved.get("confidence_threshold", DEFAULT_CONFIDENCE_THRESHOLD))
            high = float(self._saved.get("auto_verify_threshold", DEFAULT_AUTO_VERIFY_THRESHOLD))
            auto = self._saved.get("auto_verify_enabled") is True
        if confidence < low:
            return {**result, "species": None, "confidence": None, "status": "pending"}
        if auto and confidence >= high:
            return {**result, "status": "verified"}
        return result

    def model_get(self, q: dict | None = None) -> BirdsResponse:
        with self.lock:
            return json_response(200, self.model_info())

    _MODEL_KEYS = {"backend", "model_path", "labels_path", "hf_model", "endpoint_url", "endpoint_model",
                   "confidence_threshold", "auto_verify_threshold", "auto_verify_enabled"}

    def model_put(self, body) -> BirdsResponse:
        data = _parse_json_body(body)
        updates: dict = {}
        if "backend" in data:
            backend = str(data.get("backend") or "auto").strip().lower()
            if backend not in BACKENDS:
                raise ValueError("backend must be one of " + ", ".join(BACKENDS))
            updates["backend"] = backend
        for key in ("model_path", "labels_path", "hf_model", "endpoint_url", "endpoint_model"):
            if key in data:
                value = data.get(key)
                if value is None:
                    value = ""
                if not isinstance(value, str):
                    raise ValueError("%s must be a string" % key)
                if "\x00" in value or len(value) > 1024:
                    raise ValueError("%s is invalid" % key)
                updates[key] = value.strip()
        for key in ("confidence_threshold", "auto_verify_threshold"):
            if key in data:
                updates[key] = _threshold(data.get(key), key)
        if "auto_verify_enabled" in data:
            if not isinstance(data["auto_verify_enabled"], bool):
                raise ValueError("auto_verify_enabled must be true or false")
            updates["auto_verify_enabled"] = data["auto_verify_enabled"]
        unknown = set(data) - self._MODEL_KEYS
        if unknown:
            raise ValueError("unknown model setting: " + ", ".join(sorted(unknown)))

        with self.lock:
            saved = dict(self._saved)
            saved.update(updates)
            conf = float(saved.get("confidence_threshold", DEFAULT_CONFIDENCE_THRESHOLD))
            auto = float(saved.get("auto_verify_threshold", DEFAULT_AUTO_VERIFY_THRESHOLD))
            if auto < conf:
                raise ValueError("auto_verify_threshold must be greater than or equal to confidence_threshold")
            try:
                _atomic_write_json(self.model_path_file, saved)
            except OSError as exc:
                return error_response(500, "could not save model settings: %s" % exc.strerror)
            self._saved = saved
            self._apply_saved()
            info = self.model_info()
        info["ok"] = True
        return json_response(200, info)

    # ---- settings of the Birds screens ---------------------------------------

    def settings_get(self, q: dict | None = None) -> BirdsResponse:
        """The settings for empty visits, and those of the classifier that people change."""
        with self.lock:
            model = self.model_info()
        group = "Recognition"
        return json_response(200, {"settings": self.empties.describe() + [
            {"key": "confidence_threshold", "group": group, "label": "Trust the classifier from",
             "help": "Guesses below this stay Unidentified and show up as suggestions under Review.",
             "kind": "float", "min": 0, "max": 1, "unit": "", "choices": [], "value": model["confidence_threshold"], "default": DEFAULT_CONFIDENCE_THRESHOLD},
            {"key": "auto_verify_enabled", "group": group, "label": "Confirm very confident birds automatically",
             "help": "They skip To review.", "kind": "bool", "min": None, "max": None, "unit": "", "choices": [],
             "value": model["auto_verify_enabled"], "default": False},
            {"key": "auto_verify_threshold", "group": group, "label": "Confirm automatically at",
             "help": "How sure the classifier has to be for that.", "kind": "float", "min": 0, "max": 1, "unit": "", "choices": [],
             "value": model["auto_verify_threshold"], "default": DEFAULT_AUTO_VERIFY_THRESHOLD},
        ], "stats": self.empties.stats()})

    _RECOGNITION = {"confidence_threshold": DEFAULT_CONFIDENCE_THRESHOLD, "auto_verify_enabled": False,
                    "auto_verify_threshold": DEFAULT_AUTO_VERIFY_THRESHOLD}

    def settings_put(self, body) -> BirdsResponse:
        """Save some of them. All or nothing; null goes back to the default."""
        data = _parse_json_body(body)
        unknown = set(data) - set(BY_KEY) - set(self._RECOGNITION)
        if unknown:
            raise ValueError("unknown setting: " + ", ".join(sorted(unknown)))
        ours = {k: v for k, v in data.items() if k in BY_KEY}
        for key, value in ours.items():
            if value is not None:
                BY_KEY[key].clean(value)  # before anything is saved
        model = {k: self._RECOGNITION[k] if v is None else v for k, v in data.items() if k in self._RECOGNITION}
        if model:
            done = self.model_put(model)
            if done.status != 200:
                return done
        if ours:
            self.empties.save(ours, _atomic_write_json)
            self.empties.tick()
        return self.settings_get()

    # ---- existing endpoints (kept compatible with server.py) -----------------

    def summary(self, q: dict | None = None) -> BirdsResponse:
        summary = self.db.summary()
        summary["classifier"] = self._classifier_status()
        return json_response(200, summary)

    def visits(self, q: dict) -> BirdsResponse:
        limit = _int_param(q, "limit", 50, 1, MAX_LIMIT)
        offset = _int_param(q, "offset", 0, 0, 10_000_000)
        since = _q1(q, "since")
        visits = self.db.list_visits(
            limit=limit,
            offset=offset,
            species=_q1(q, "species"),
            status=_q1(q, "status"),
            camera=_q1(q, "camera"),
            since=self._parse_bound(since, end=False) if since is not None else None,
        )
        return json_response(200, {"visits": visits})

    def visit_get(self, visit_id: int) -> BirdsResponse:
        visit = self.db.get(visit_id)
        if not visit:
            return error_response(404, "visit not found")
        return json_response(200, {"visit": visit})

    def visit_update(self, visit_id: int, body) -> BirdsResponse:
        patch = _parse_json_body(body)
        if patch.get("empty") in (True, 1, "1", "true", "yes"):
            return self.mark_empty(visit_id, patch)
        visit = self.db.update_visit(visit_id, patch)
        if not visit:
            return error_response(404, "visit not found")
        return json_response(200, {"ok": True, "visit": visit})

    def species(self, q: dict | None = None) -> BirdsResponse:
        return json_response(200, self.db.species_list())

    def classifier_status(self, q: dict | None = None) -> BirdsResponse:
        status = self._classifier_status()
        info = self.model_info()
        status["confidence_threshold"] = info["confidence_threshold"]
        status["auto_verify_threshold"] = info["auto_verify_threshold"]
        return json_response(200, status)

    def identify(self, body, content_type: str = "") -> BirdsResponse:
        raw = body if isinstance(body, bytes) else (body or "").encode()
        image = _extract_image(content_type or "", raw)
        if not image:
            return error_response(400, "image required")
        if self.classifier is None:
            result = {"species": None, "confidence": None, "detections": [], "status": "pending",
                      "backend": "pending", "reason": "no classifier"}
        else:
            result = self.classifier.identify(image)
        return json_response(200, {"ok": True, "result": result, "classifier": self._classifier_status()})


def handle_birds(db, classifier, config, method, path, query=None, body: bytes = b"", content_type: str = ""):
    """Stateless convenience wrapper. Prefer one long-lived ``BirdsRouter`` per process."""
    return BirdsRouter(db, classifier, config).handle(method, path, query, body, content_type)
