"""Firmware library, builder and remote updates.

Stored .fw files are sent to the camera through its own signed connection (camera.py). Nothing here can
be reached without signing in to Roost, and nothing here gives a file to anyone but an admin.

A job follows one update:  pending > downloading > rebooting > succeeded | failed | cancelled
"""
from __future__ import annotations

import os
import re
import secrets
import sqlite3
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from fw_builder import BuilderError, build_custom_fw
from fw_validate import MAX_SIZE, FwValidationError, validate_fw

ACTIVE = "('pending', 'requested', 'downloading', 'rebooting')"
SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")
LOST_AFTER = 180  # seconds a job may go without the update it belongs to, e.g. after Roost restarted

SCHEMA = """
CREATE TABLE IF NOT EXISTS firmware (
    id TEXT PRIMARY KEY,
    filename TEXT NOT NULL,
    version TEXT NOT NULL,
    build_date TEXT NOT NULL,
    system_build TEXT NOT NULL,
    size INTEGER NOT NULL,
    md5 TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    external_url TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    uploaded_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS ota_jobs (
    id TEXT PRIMARY KEY,
    camera_id TEXT NOT NULL,
    firmware_id TEXT NOT NULL,
    status TEXT NOT NULL,
    progress INTEGER NOT NULL DEFAULT 0,
    total INTEGER NOT NULL DEFAULT 0,
    error TEXT NOT NULL DEFAULT '',
    download_token TEXT NOT NULL DEFAULT '',
    download_url TEXT NOT NULL DEFAULT '',
    force INTEGER NOT NULL DEFAULT 0,
    created REAL NOT NULL,
    updated REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS ota_jobs_camera ON ota_jobs(camera_id, created);
"""
# Added later, so a database made by an earlier version gets them too.
COLUMNS = (("firmware", "mode"), ("firmware", "target"), ("firmware", "build"), ("firmware", "key_id"),
           ("firmware", "scrubbed"), ("ota_jobs", "link_id"), ("ota_jobs", "filename"), ("ota_jobs", "build"))


def ota_path(path: str) -> bool:
    return (path == "/api/ota/build" or path == "/api/ota/firmware" or path.startswith("/api/ota/firmware/")
            or bool(re.fullmatch(r"/api/cameras/[^/]+/ota/(deploy|status|cancel)", path)))


def safe_filename(name: str) -> str:
    name = SAFE_NAME.sub("_", unquote(name or "").replace("\\", "/").split("/")[-1]).strip("._")[:120] or "firmware"
    return name if name.lower().endswith(".fw") else name + ".fw"


class OtaHub:
    def __init__(self, state):
        self.state = state
        data = Path(state.cfg["data_dir"])
        self.fw_dir = data / "firmware"
        self.fw_dir.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.db = sqlite3.connect(data / "ota.sqlite3", timeout=30, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        with self.lock, self.db:
            self.db.executescript(SCHEMA)
            for table, column in COLUMNS:
                if column not in {r["name"] for r in self.db.execute(f"PRAGMA table_info({table})")}:
                    self.db.execute(f"ALTER TABLE {table} ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")

    @property
    def link(self):
        return self.state.camera  # of the camera this request is about

    def _links(self) -> dict:
        return {u.key: u.link for u in list(self.state.units.all.values())}

    def close(self) -> None:
        with self.lock:
            self.db.close()

    def _rows(self, sql: str, *args) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, args)]

    # ---- stored files ------------------------------------------------------

    def firmware(self, fw_id: str) -> dict:
        found = self._rows("SELECT * FROM firmware WHERE id = ?", fw_id)
        if not found:
            raise LookupError("firmware not found")
        return found[0]

    def data(self, fw_id: str) -> bytes:
        self.firmware(fw_id)  # only names from the database are ever used as a path
        try:
            return (self.fw_dir / (fw_id + ".fw")).read_bytes()
        except OSError:
            raise LookupError("the stored file is missing") from None

    def save(self, blob: bytes, filename: str, notes: str = "", extra: dict | None = None) -> dict:
        row = {"id": secrets.token_hex(8), "filename": safe_filename(filename), **validate_fw(blob),
               "notes": (notes or "")[:500], "uploaded_at": time.time(), **(extra or {})}
        # The file may hold the camera's key, so only the server's own user may read it.
        path = self.fw_dir / (row["id"] + ".fw")
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as fh:
            fh.write(blob)
        with self.lock, self.db:
            self.db.execute(f"INSERT INTO firmware({','.join(row)}) VALUES ({','.join('?' * len(row))})", list(row.values()))
        return self.show(self.firmware(row["id"]))

    def delete(self, fw_id: str) -> None:
        self.firmware(fw_id)
        self.sync()
        if self._rows(f"SELECT id FROM ota_jobs WHERE firmware_id = ? AND status IN {ACTIVE}", fw_id):
            raise ValueError("this firmware is being installed right now")
        with self.lock, self.db:
            self.db.execute("DELETE FROM firmware WHERE id = ?", (fw_id,))
        (self.fw_dir / (fw_id + ".fw")).unlink(missing_ok=True)

    def show(self, fw: dict) -> dict:
        out = {k: fw[k] for k in ("id", "filename", "version", "build_date", "system_build", "size", "md5", "sha256",
                                  "notes", "uploaded_at", "mode", "target", "build")}
        return {**out, "scrubbed": fw["scrubbed"] == "1", "private": bool(fw["key_id"]),
                "old_key": bool(fw["key_id"]) and fw["key_id"] != self.link.key_id(),
                "for": next((k for k, link in self._links().items() if link.paired() and link.key_id() == fw["key_id"]), None)}

    # ---- the camera and its jobs -------------------------------------------

    def camera_id(self) -> str:
        return self.state.unit.key

    def camera(self) -> dict:
        self.sync()
        d, info = self.link.describe(), self.link.info
        jobs = self._rows("SELECT * FROM ota_jobs WHERE camera_id = ? ORDER BY created DESC LIMIT 10", self.camera_id())
        hidden = {"download_token", "download_url", "force", "link_id"}
        jobs = [{k: v for k, v in j.items() if k not in hidden} for j in jobs]
        active = next((j for j in jobs if j["status"] in ACTIVE), None)
        return {"id": self.camera_id(), "paired": d["paired"], "online": d["online"], "last_seen": d["last_seen"],
                "home": d["home"], "url": d["url"], "system": info.get("system") or "", "card": info.get("card"),
                "current_job": active, "history": jobs}

    def _set(self, job: dict, **fields) -> None:
        if all(job[k] == v for k, v in fields.items()):
            return
        fields["updated"] = time.time()
        with self.lock, self.db:
            self.db.execute(f"UPDATE ota_jobs SET {', '.join(k + ' = ?' for k in fields)} WHERE id = ?",
                            [*fields.values(), job["id"]])

    def sync(self) -> None:
        """Bring the running job up to date with what the camera reported."""
        links = self._links()
        with self.lock:
            for job in self._rows(f"SELECT * FROM ota_jobs WHERE status IN {ACTIVE}"):
                link = links.get(job["camera_id"])
                if link is None:
                    self._set(job, status="failed", error="the camera was removed from Roost")
                    continue
                now, last = link.describe(), link.last_update or {}  # describe() also ends stalled updates
                up, system = now["update"] or {}, link.info.get("system")
                if job["link_id"] and up.get("id") == job["link_id"]:
                    status = {"downloading": "downloading", "installing": "rebooting"}.get(up["state"], "pending")
                    self._set(job, status=status, progress=up["at"])
                elif job["link_id"] and last.get("id") == job["link_id"]:
                    result = last["result"]
                    if result == "cancelled":
                        self._set(job, status="cancelled")
                    elif not result.startswith("finished"):
                        self._set(job, status="failed", error=result.removeprefix("failed: "))
                    elif job["build"] and system != job["build"]:
                        self._set(job, status="failed", error=f"the camera restarted, but it still runs {system or 'the old firmware'}")
                    else:
                        self._set(job, status="succeeded", progress=job["total"])
                elif job["build"] and system == job["build"] and now["online"]:
                    self._set(job, status="succeeded", progress=job["total"])
                elif time.time() - job["updated"] > LOST_AFTER:
                    self._set(job, status="failed", error="Roost was restarted during the update. Check which firmware the camera runs")

    def deploy(self, camera_id: str, fw_id: str) -> dict:
        self._known(camera_id)
        fw, data = self.firmware(fw_id), self.data(fw_id)
        if fw["key_id"] and fw["key_id"] != self.link.key_id():
            raise ValueError("this firmware was built for another camera or with an older key. Build it again")
        with self.lock:
            self.sync()
            if fw["build"] and fw["build"] == self.link.info.get("system"):
                raise ValueError("the camera already runs this firmware")
            link_id = self.link.update_firmware(data)  # checks the file again, and that the camera is ready
            now = time.time()
            with self.db:
                self.db.execute(
                    "INSERT INTO ota_jobs(id, camera_id, firmware_id, status, total, download_token, created, updated, link_id, filename, build)"
                    " VALUES (?, ?, ?, 'pending', ?, '', ?, ?, ?, ?, ?)",
                    (secrets.token_hex(8), self.camera_id(), fw_id, fw["size"], now, now, link_id, fw["filename"], fw["build"]))
        return self.camera()

    def cancel(self, camera_id: str) -> dict:
        self._known(camera_id)
        if not self.camera()["current_job"]:
            raise ValueError("no update is running")
        self.link.cancel_update()
        return self.camera()

    def _known(self, camera_id: str) -> None:
        if camera_id != self.camera_id():
            raise LookupError("no camera with that name")


def handle(handler, hub: OtaHub, method: str, path: str) -> None:
    """All requests under ota_path(). The body is read only after the sign-in has been checked."""
    if handler._require("viewer" if method in ("GET", "HEAD") and not path.endswith("/file") else "admin") is None:
        return
    query = {k: v[0] for k, v in parse_qs(urlparse(handler.path).query).items()}
    try:
        if path == "/api/ota/firmware" and method == "GET":
            handler._json(200, {"firmware": [hub.show(f) for f in hub._rows("SELECT * FROM firmware ORDER BY uploaded_at DESC")],
                                "cameras": [hub.camera()]})
        elif path == "/api/ota/firmware" and method == "POST":
            fw = hub.save(handler._read_body(MAX_SIZE), query.get("filename", ""), query.get("notes", ""))
            handler._json(200, {"ok": True, "firmware": fw})
        elif path == "/api/ota/build" and method == "POST":
            stock = handler._read_body(MAX_SIZE) or (hub.data(query["base"]) if query.get("base") else b"")
            if not stock:
                raise BuilderError("choose your stock .fw file first")
            data, extra = build_custom_fw(hub.link, hub.camera_id(), stock, query.get("mode", ""), query.get("home", ""),
                                          query.get("url", ""), query.get("scrub") == "1")
            fw = hub.save(data, f"{extra['build']}-{extra['mode']}.fw", extra=extra)
            handler._json(200, {"ok": True, "firmware": fw})
        elif m := re.fullmatch(r"/api/ota/firmware/([0-9a-f]{16})(/file)?", path):
            if method == "GET" and m[2]:
                handler._send(200, hub.data(m[1]), "application/octet-stream",
                              {"Content-Disposition": f'attachment; filename="{hub.firmware(m[1])["filename"]}"', "Cache-Control": "no-store"})
            elif method == "DELETE" and not m[2]:
                hub.delete(m[1])
                handler._json(200, {"ok": True})
            else:
                handler._json(405, {"error": "method not allowed"})
        elif m := re.fullmatch(r"/api/cameras/([^/]+)/ota/(deploy|status|cancel)", path):
            name = unquote(m[1])
            hub.state.here.unit = hub.state.units.by_key(name)
            if hub.state.here.unit is None:
                raise LookupError("no camera with that name")
            if (method, m[2]) == ("GET", "status"):
                hub._known(name)
                handler._json(200, hub.camera())
            elif (method, m[2]) == ("POST", "deploy"):
                handler._json(200, {"ok": True, "camera": hub.deploy(name, query.get("firmware", ""))})
            elif (method, m[2]) == ("POST", "cancel"):
                handler._json(200, {"ok": True, "camera": hub.cancel(name)})
            else:
                handler._json(405, {"error": "method not allowed"})
        else:
            handler._json(404, {"error": "not found"})
    except LookupError as exc:
        handler._json(404, {"error": str(exc.args[0])})
    except ValueError as exc:  # includes BuilderError and FwValidationError
        handler._json(400, {"error": str(exc)})
