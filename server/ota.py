"""Remote camera cloud receiver and firmware OTA management for Roost.

Cameras flashed for T23ZN-Aiw4211L can reach these endpoints through a public
HTTPS tunnel. Firmware packages are validated before they are stored, and
downloads are token-gated with HTTP Range support and no redirects.
"""
from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import re
import secrets
import socket
import sqlite3
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from fw_builder import BuilderError, build_custom_fw, validate_request
from fw_validate import FwValidationError, validate_fw
from ota_pb import (
    decode_ota_finish,
    decode_ota_request,
    decode_ota_success,
    encode_ota_finish_response,
    encode_ota_request_response,
    encode_ota_success_response,
    looks_like_protobuf,
)

ACTIVE_JOB = ("pending", "requested", "downloading", "rebooting")
SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")
CAMERA_ID = re.compile(r"^[A-Za-z0-9._-]{1,80}$")
LOG_LIMIT = 256 * 1024
ONLINE_SECONDS = 15 * 60
MAX_FW_BYTES = 64 * 1024 * 1024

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
    uploaded_at REAL NOT NULL,
    mode TEXT NOT NULL DEFAULT '',
    target TEXT NOT NULL DEFAULT '',
    base_version TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS cameras (
    id TEXT PRIMARY KEY,
    serial TEXT NOT NULL DEFAULT '',
    firmware_version TEXT NOT NULL DEFAULT '',
    system_build TEXT NOT NULL DEFAULT '',
    git_sha TEXT NOT NULL DEFAULT '',
    mcu_version TEXT NOT NULL DEFAULT '',
    last_seen REAL,
    remote_ip TEXT NOT NULL DEFAULT '',
    last_event TEXT NOT NULL DEFAULT '',
    online INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS ota_jobs (
    id TEXT PRIMARY KEY,
    camera_id TEXT NOT NULL,
    firmware_id TEXT NOT NULL,
    status TEXT NOT NULL,
    progress INTEGER NOT NULL DEFAULT 0,
    total INTEGER NOT NULL DEFAULT 0,
    error TEXT NOT NULL DEFAULT '',
    download_token TEXT NOT NULL,
    download_url TEXT NOT NULL DEFAULT '',
    force INTEGER NOT NULL DEFAULT 0,
    created REAL NOT NULL,
    updated REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS ota_jobs_camera ON ota_jobs(camera_id, created);
CREATE TABLE IF NOT EXISTS ota_tokens (
    token TEXT PRIMARY KEY,
    firmware_id TEXT NOT NULL,
    job_id TEXT NOT NULL,
    filename TEXT NOT NULL,
    created REAL NOT NULL
);
"""


def camera_cloud_path(path: str) -> bool:
    if path in (
        "/iot-essence/queryNodeDomainAndIp",
        "/device/getWebsocketTicket",
        "/device/latestVersion",
        "/device/direct/connect",
        "/api/heartbeat",
        "/device/direct/uploadLog",
        "/api/log",
        "/device/direct/errorReport",
        "/device/direct/reportOtaSize",
        "/ws",
    ):
        return True
    return (
        path.startswith("/deviceMsg/")
        or path.startswith("/api/dc/video/")
        or path.startswith("/api/ota/download/")
    )


def ota_admin_path(path: str) -> bool:
    if path in ("/api/ota/firmware", "/api/ota/build"):
        return True
    if path.startswith("/api/ota/firmware/"):
        return True
    return bool(re.fullmatch(r"/api/cameras/[^/]+/ota/(deploy|status|cancel)", path))


def _safe_filename(name: str, default: str = "upload.bin") -> str:
    raw = unquote(name or "").replace("\\", "/").split("/")[-1]
    cleaned = SAFE_NAME.sub("_", raw).strip("._")
    if not cleaned or cleaned in (".", ".."):
        return default
    return cleaned[:180]


def _json_obj(body: bytes) -> dict:
    if not body:
        return {}
    try:
        data = json.loads(body.decode("utf-8") or "{}")
    except (ValueError, UnicodeDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _ok(extra: dict | None = None) -> dict:
    out = {"result": 0, "msg": "Success"}
    if extra:
        out.update(extra)
    return out


class OtaHub:
    def __init__(self, state):
        self.state = state
        self.data = Path(state.cfg["data_dir"])
        self.fw_dir = self.data / "firmware"
        self.log_dir = self.data / "logs"
        self.fw_dir.mkdir(parents=True, exist_ok=True)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.data / "ota.sqlite3"
        self.lock = threading.RLock()
        self._conn = sqlite3.connect(self.db_path, timeout=30, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self.lock:
            self._conn.executescript(SCHEMA)
            for column, decl in (
                ("mode", "TEXT NOT NULL DEFAULT ''"),
                ("target", "TEXT NOT NULL DEFAULT ''"),
                ("base_version", "TEXT NOT NULL DEFAULT ''"),
            ):
                try:
                    self._conn.execute("ALTER TABLE firmware ADD COLUMN %s %s" % (column, decl))
                except sqlite3.OperationalError:
                    pass
            self._conn.commit()
        self._ensure_default_camera()

    def close(self) -> None:
        with self.lock:
            self._conn.close()

    def _ensure_default_camera(self) -> None:
        cam = str(self.state.cfg.get("camera_name") or "birdfeeder")
        with self.lock:
            self._conn.execute(
                "INSERT OR IGNORE INTO cameras(id, serial) VALUES (?, ?)",
                (cam, cam),
            )
            self._conn.commit()

    def public_host(self, handler=None) -> str:
        cfg = self.state.cfg
        for key in ("cloud_public_host",):
            host = str(cfg.get(key) or "").strip()
            if host:
                return host.split(":")[0]
        for raw in (
            cfg.get("public_base_url"),
            (self.state.remote or {}).get("url"),
        ):
            host = urlparse(str(raw or "")).hostname
            if host:
                return host
        if handler is not None:
            host = (handler.headers.get("Host") or "").split(":")[0]
            if host:
                return host
        return "roost.local"

    def public_ip(self, host: str) -> str:
        configured = str(self.state.cfg.get("cloud_public_ip") or "").strip()
        if configured:
            try:
                ipaddress.IPv4Address(configured)
                return configured
            except ValueError:
                pass
        try:
            ipaddress.IPv4Address(host)
            return host
        except ValueError:
            pass
        try:
            infos = socket.getaddrinfo(host, None, socket.AF_INET, socket.SOCK_STREAM)
            for info in infos:
                addr = info[4][0]
                ipaddress.IPv4Address(addr)
                return addr
        except (OSError, ValueError):
            pass
        return "127.0.0.1"

    def public_base(self, handler=None) -> str:
        cfg = self.state.cfg
        for raw in (cfg.get("public_base_url"), (self.state.remote or {}).get("url")):
            url = str(raw or "").rstrip("/")
            if url.startswith("https://") or url.startswith("http://"):
                return url
        host = self.public_host(handler)
        return "https://" + host

    def _camera_id(self, payload: dict, fallback: str | None = None) -> str:
        for key in ("serialNumber", "serial", "deviceSn", "sn", "camera", "cameraId", "deviceId"):
            val = str(payload.get(key) or "").strip()
            if val and CAMERA_ID.fullmatch(val):
                return val
        if fallback and CAMERA_ID.fullmatch(fallback):
            return fallback
        return str(self.state.cfg.get("camera_name") or "birdfeeder")

    def touch_camera(self, camera_id: str, *, remote_ip: str = "", event: str = "", extra: dict | None = None) -> dict:
        extra = extra or {}
        now = time.time()
        with self.lock:
            row = self._conn.execute("SELECT * FROM cameras WHERE id = ?", (camera_id,)).fetchone()
            if row is None:
                self._conn.execute(
                    "INSERT INTO cameras(id, serial, last_seen, remote_ip, last_event, online) VALUES (?, ?, ?, ?, ?, 1)",
                    (camera_id, camera_id, now, remote_ip, event),
                )
            fields = {
                "last_seen": now,
                "online": 1,
            }
            if remote_ip:
                fields["remote_ip"] = remote_ip
            if event:
                fields["last_event"] = event
            mapping = {
                "firmwareVersion": "firmware_version",
                "firmware_version": "firmware_version",
                "version": "firmware_version",
                "systemBuild": "system_build",
                "system_build": "system_build",
                "gitSha": "git_sha",
                "mcuVersion": "mcu_version",
                "serialNumber": "serial",
            }
            for src, dst in mapping.items():
                if extra.get(src) not in (None, ""):
                    fields[dst] = str(extra[src])
            sets = ", ".join(f"{k} = ?" for k in fields)
            self._conn.execute(f"UPDATE cameras SET {sets} WHERE id = ?", [*fields.values(), camera_id])
            self._conn.commit()
            row = self._conn.execute("SELECT * FROM cameras WHERE id = ?", (camera_id,)).fetchone()
        try:
            with self.state.lock:
                self.state.status["updated"] = int(now)
                if event:
                    self.state.status["last_event"] = event
        except Exception:
            pass
        return dict(row)

    def camera_row(self, camera_id: str) -> dict | None:
        with self.lock:
            row = self._conn.execute("SELECT * FROM cameras WHERE id = ?", (camera_id,)).fetchone()
            if row is None:
                row = self._conn.execute("SELECT * FROM cameras WHERE serial = ?", (camera_id,)).fetchone()
        return dict(row) if row else None

    def list_firmware(self) -> list[dict]:
        with self.lock:
            rows = self._conn.execute("SELECT * FROM firmware ORDER BY uploaded_at DESC").fetchall()
        return [dict(r) for r in rows]

    def list_cameras(self) -> list[dict]:
        with self.lock:
            rows = self._conn.execute("SELECT * FROM cameras ORDER BY last_seen DESC, id").fetchall()
        out = []
        for row in rows:
            item = dict(row)
            last = item.get("last_seen")
            online = False
            if last not in (None, ""):
                try:
                    online = (time.time() - float(last)) <= ONLINE_SECONDS
                except (TypeError, ValueError):
                    online = False
            item["online"] = online
            item["current_job"] = self.current_job(item["id"])
            out.append(item)
        seen = [item for item in out if item.get("last_seen") not in (None, "")]
        return seen or out

    def get_firmware(self, fw_id: str) -> dict | None:
        with self.lock:
            row = self._conn.execute("SELECT * FROM firmware WHERE id = ?", (fw_id,)).fetchone()
        return dict(row) if row else None

    def firmware_file(self, fw_id: str) -> Path | None:
        if not re.fullmatch(r"[A-Za-z0-9]{8,32}", fw_id or ""):
            return None
        path = self.fw_dir / (fw_id + ".fw")
        return path if path.is_file() else None

    def firmware_bytes(self, fw_id: str) -> bytes | None:
        path = self.firmware_file(fw_id)
        return path.read_bytes() if path else None

    def save_firmware(self, blob: bytes, filename: str, notes: str = "", external_url: str = "",
                      extra: dict | None = None) -> dict:
        if len(blob) > MAX_FW_BYTES:
            raise FwValidationError("firmware is too large")
        info = validate_fw(blob)
        fw_id = secrets.token_hex(8)
        safe = _safe_filename(filename, "firmware.fw")
        if not safe.lower().endswith(".fw"):
            safe += ".fw"
        path = self.fw_dir / (fw_id + ".fw")
        path.write_bytes(blob)
        rec = {
            "id": fw_id,
            "filename": safe,
            "version": info["version"],
            "build_date": info["build_date"],
            "system_build": info["system_build"],
            "size": info["size"],
            "md5": info["md5"],
            "sha256": info["sha256"],
            "external_url": (external_url or "").strip(),
            "notes": notes or "",
            "uploaded_at": time.time(),
            "mode": str((extra or {}).get("mode") or ""),
            "target": str((extra or {}).get("target") or ""),
            "base_version": str((extra or {}).get("base_version") or ""),
        }
        with self.lock:
            self._conn.execute(
                """INSERT INTO firmware(id, filename, version, build_date, system_build, size, md5, sha256,
                   external_url, notes, uploaded_at, mode, target, base_version)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (rec["id"], rec["filename"], rec["version"], rec["build_date"], rec["system_build"], rec["size"],
                 rec["md5"], rec["sha256"], rec["external_url"], rec["notes"], rec["uploaded_at"],
                 rec["mode"], rec["target"], rec["base_version"]),
            )
            self._conn.commit()
        return rec

    def delete_firmware(self, fw_id: str) -> str | None:
        with self.lock:
            active = self._conn.execute(
                f"SELECT id FROM ota_jobs WHERE firmware_id = ? AND status IN ({','.join('?' * len(ACTIVE_JOB))})",
                (fw_id, *ACTIVE_JOB),
            ).fetchone()
            if active:
                return "active"
            row = self._conn.execute("SELECT id FROM firmware WHERE id = ?", (fw_id,)).fetchone()
            if row is None:
                return "missing"
            self._conn.execute("DELETE FROM firmware WHERE id = ?", (fw_id,))
            self._conn.commit()
        (self.fw_dir / (fw_id + ".fw")).unlink(missing_ok=True)
        return None

    def _job_dict(self, row) -> dict:
        job = dict(row)
        job["force"] = bool(job.get("force"))
        return job

    def current_job(self, camera_id: str) -> dict | None:
        with self.lock:
            row = self._conn.execute(
                f"""SELECT * FROM ota_jobs WHERE camera_id = ? AND status IN ({','.join('?' * len(ACTIVE_JOB))})
                    ORDER BY created DESC LIMIT 1""",
                (camera_id, *ACTIVE_JOB),
            ).fetchone()
        return self._job_dict(row) if row else None

    def job_history(self, camera_id: str, limit: int = 20) -> list[dict]:
        with self.lock:
            rows = self._conn.execute(
                "SELECT * FROM ota_jobs WHERE camera_id = ? ORDER BY created DESC LIMIT ?",
                (camera_id, limit),
            ).fetchall()
        return [self._job_dict(r) for r in rows]

    def deploy(self, camera_id: str, firmware_id: str, force: bool = False, download_url_override: str = "",
               handler=None) -> dict:
        fw = self.get_firmware(firmware_id)
        if fw is None:
            raise ValueError("firmware not found")
        cam = self.camera_row(camera_id) or self.touch_camera(camera_id)
        installed = str(cam.get("system_build") or "")
        if installed and installed == fw["system_build"] and not force:
            raise PermissionError("system_build matches the camera; recovery_app would skip flashing system.bin")
        existing = self.current_job(camera_id)
        if existing:
            raise RuntimeError("an OTA job is already active for this camera")
        job_id = secrets.token_hex(8)
        token = secrets.token_urlsafe(24)
        filename = fw["filename"]
        override = (download_url_override or fw.get("external_url") or "").strip()
        if override:
            download_url = override
        else:
            download_url = "%s/api/ota/download/%s/%s" % (self.public_base(handler), token, filename)
        now = time.time()
        with self.lock:
            self._conn.execute(
                """INSERT INTO ota_jobs(id, camera_id, firmware_id, status, progress, total, error,
                   download_token, download_url, force, created, updated)
                   VALUES (?, ?, ?, 'pending', 0, ?, '', ?, ?, ?, ?, ?)""",
                (job_id, camera_id, firmware_id, fw["size"], token, download_url, 1 if force else 0, now, now),
            )
            self._conn.execute(
                "INSERT INTO ota_tokens(token, firmware_id, job_id, filename, created) VALUES (?, ?, ?, ?, ?)",
                (token, firmware_id, job_id, filename, now),
            )
            self._conn.commit()
            row = self._conn.execute("SELECT * FROM ota_jobs WHERE id = ?", (job_id,)).fetchone()
        return self._job_dict(row)

    def cancel(self, camera_id: str) -> dict | None:
        job = self.current_job(camera_id)
        if job is None:
            return None
        if job["status"] != "pending":
            raise RuntimeError("only a pending OTA job can be cancelled")
        return self._set_job(job["id"], status="cancelled")

    def _set_job(self, job_id: str, **fields) -> dict:
        fields["updated"] = time.time()
        sets = ", ".join(f"{k} = ?" for k in fields)
        with self.lock:
            self._conn.execute(f"UPDATE ota_jobs SET {sets} WHERE id = ?", [*fields.values(), job_id])
            self._conn.commit()
            row = self._conn.execute("SELECT * FROM ota_jobs WHERE id = ?", (job_id,)).fetchone()
        return self._job_dict(row)

    def status_payload(self, camera_id: str) -> dict:
        cam = self.camera_row(camera_id) or {
            "id": camera_id, "firmware_version": "", "system_build": "", "git_sha": "",
            "mcu_version": "", "last_seen": None, "remote_ip": "", "online": 0,
        }
        last = cam.get("last_seen")
        online = False
        if last not in (None, ""):
            try:
                online = (time.time() - float(last)) <= ONLINE_SECONDS
            except (TypeError, ValueError):
                online = False
        history = self.job_history(camera_id)
        current = self.current_job(camera_id)
        if current is None and history:
            current = history[0]
        return {
            "camera_id": camera_id,
            "firmware_version": cam.get("firmware_version") or "",
            "system_build": cam.get("system_build") or "",
            "git_sha": cam.get("git_sha") or "",
            "mcu_version": cam.get("mcu_version") or "",
            "online": online,
            "last_seen": last,
            "remote_ip": cam.get("remote_ip") or "",
            "current_job": current,
            "history": history,
        }

    def token_firmware(self, token: str, filename: str) -> tuple[dict, Path] | None:
        with self.lock:
            row = self._conn.execute("SELECT * FROM ota_tokens WHERE token = ?", (token,)).fetchone()
        if row is None:
            return None
        if _safe_filename(filename) != _safe_filename(row["filename"]):
            return None
        fw = self.get_firmware(row["firmware_id"])
        if fw is None:
            return None
        path = self.fw_dir / (fw["id"] + ".fw")
        if not path.is_file():
            return None
        return fw, path

    def store_log(self, kind: str, body: bytes) -> None:
        stamp = int(time.time() * 1000)
        name = _safe_filename(kind, "log") + f"-{stamp}.log"
        data = body[:LOG_LIMIT]
        (self.log_dir / name).write_bytes(data)

    def parse_ota_payload(self, kind: str, body: bytes, content_type: str) -> dict:
        if looks_like_protobuf(body, content_type):
            if kind == "otaRequest":
                return decode_ota_request(body)
            if kind == "otaSuccess":
                return decode_ota_success(body)
            if kind == "otaFinish":
                return decode_ota_finish(body)
        return _json_obj(body)

    def handle_ota_request(self, payload: dict, remote_ip: str) -> dict:
        camera_id = self._camera_id(payload)
        self.touch_camera(camera_id, remote_ip=remote_ip, event="otaRequest", extra=payload)
        job = self.current_job(camera_id)
        if job is None:
            # Also look up by configured camera name if the serial is new.
            job = self.current_job(str(self.state.cfg.get("camera_name") or "birdfeeder"))
            if job is not None:
                camera_id = job["camera_id"]
        if job is None:
            return {"result": 0, "msg": "Success", "needOta": False, "newestFirmwareId": ""}
        fw = self.get_firmware(job["firmware_id"]) or {}
        if job["status"] == "pending":
            job = self._set_job(job["id"], status="requested")
        return {
            "result": 0,
            "msg": "Success",
            "needOta": True,
            "newestFirmwareId": job["firmware_id"],
            "url": job["download_url"],
            "md5": fw.get("md5") or "",
            "size": fw.get("size") or 0,
            "version": fw.get("version") or "",
            "otaId": job["id"],
        }

    def handle_ota_success(self, payload: dict, remote_ip: str) -> dict:
        camera_id = self._camera_id(payload)
        self.touch_camera(camera_id, remote_ip=remote_ip, event="otaSuccess", extra=payload)
        job = self._job_for(camera_id, payload.get("otaId"))
        if job:
            self._set_job(job["id"], status="rebooting")
        return _ok()

    def handle_ota_finish(self, payload: dict, remote_ip: str) -> dict:
        camera_id = self._camera_id(payload)
        extra = dict(payload)
        self.touch_camera(camera_id, remote_ip=remote_ip, event="otaFinish", extra=extra)
        job = self._job_for(camera_id, payload.get("otaId"))
        result = payload.get("result")
        try:
            result_n = int(result)
        except (TypeError, ValueError):
            result_n = 0 if result in (None, "", "Success", "success") else 1
        if job:
            if result_n == 0:
                fw = self.get_firmware(job["firmware_id"]) or {}
                self._set_job(job["id"], status="succeeded", progress=job.get("total") or fw.get("size") or 0)
                if fw.get("system_build"):
                    self.touch_camera(camera_id, extra={"systemBuild": fw["system_build"],
                                                        "firmwareVersion": payload.get("version") or fw.get("version")})
            else:
                self._set_job(job["id"], status="failed", error="otaFinish result %s" % result_n)
        return _ok()

    def _job_for(self, camera_id: str, ota_id) -> dict | None:
        if ota_id:
            with self.lock:
                row = self._conn.execute("SELECT * FROM ota_jobs WHERE id = ?", (str(ota_id),)).fetchone()
            if row:
                return self._job_dict(row)
        job = self.current_job(camera_id)
        if job:
            return job
        return self.current_job(str(self.state.cfg.get("camera_name") or "birdfeeder"))

    def report_size(self, payload: dict, remote_ip: str) -> dict:
        camera_id = self._camera_id(payload)
        self.touch_camera(camera_id, remote_ip=remote_ip, event="reportOtaSize", extra=payload)
        job = self._job_for(camera_id, payload.get("otaId") or payload.get("ota_id"))
        downloaded = payload.get("downloaded", payload.get("bytes", payload.get("size", payload.get("progress", 0))))
        total = payload.get("total", payload.get("totalSize", 0))
        try:
            downloaded_n = int(downloaded or 0)
        except (TypeError, ValueError):
            downloaded_n = 0
        try:
            total_n = int(total or 0)
        except (TypeError, ValueError):
            total_n = 0
        if job:
            fields = {"status": "downloading", "progress": downloaded_n}
            if total_n:
                fields["total"] = total_n
            self._set_job(job["id"], **fields)
        return _ok()

    def latest_version(self, payload: dict) -> dict:
        camera_id = self._camera_id(payload)
        job = self.current_job(camera_id) or self.current_job(str(self.state.cfg.get("camera_name") or "birdfeeder"))
        cam = self.camera_row(camera_id) or {}
        if job is None:
            builds = self.list_firmware()
            newer = None
            current = str(cam.get("firmware_version") or "")
            for fw in builds:
                if fw["version"] and fw["version"] != current:
                    newer = fw
                    break
            if newer is None:
                return _ok({"data": {"newestFirmwareId": "", "version": current, "needOta": False}})
            return _ok({"data": {
                "newestFirmwareId": newer["id"],
                "version": newer["version"],
                "md5": newer["md5"],
                "size": newer["size"],
                "needOta": True,
            }})
        fw = self.get_firmware(job["firmware_id"]) or {}
        return _ok({"data": {
            "newestFirmwareId": job["firmware_id"],
            "version": fw.get("version") or "",
            "md5": fw.get("md5") or "",
            "size": fw.get("size") or 0,
            "url": job.get("download_url") or "",
            "needOta": True,
            "otaId": job["id"],
        }})


def _wants_protobuf(handler, body: bytes) -> bool:
    return looks_like_protobuf(body, handler.headers.get("Content-Type") or "")


def _send_ota(handler, payload: dict, encoder, protobuf: bool) -> None:
    if protobuf:
        handler._send(200, encoder(payload), "application/x-protobuf")
        return
    data = dict(payload)
    wrapped = dict(payload)
    wrapped.setdefault("data", data)
    handler._json(200, wrapped)


def handle_camera(handler, method: str, path: str, body: bytes) -> bool:
    """Return True if this request was a camera cloud path."""
    if not camera_cloud_path(path):
        return False
    hub: OtaHub = handler.state_ota()
    remote_ip = handler._client()
    query = parse_qs(urlparse(handler.path).query)

    if path == "/iot-essence/queryNodeDomainAndIp" and method == "GET":
        node = (query.get("node") or ["us"])[0]
        host = hub.public_host(handler)
        ip = hub.public_ip(host)
        data = {host: [ip]}
        lan = handler_cfg_lan(handler)
        if lan:
            data["vmq-%s.addx.live" % node] = [ip]
        handler._json(200, {"result": 0, "msg": "Success", "data": data})
        return True

    if path == "/device/getWebsocketTicket" and method == "POST":
        payload = _json_obj(body)
        camera_id = hub._camera_id(payload)
        hub.touch_camera(camera_id, remote_ip=remote_ip, event="websocketTicket", extra=payload)
        host = hub.public_host(handler)
        token = secrets.token_urlsafe(24)
        handler._json(200, _ok({"data": {
            "signalServer": "wss://%s:443" % host,
            "signalServerIpAddress": hub.public_ip(host),
            "websocketPath": "/ws",
            "accessToken": token,
        }}))
        return True

    if path == "/device/latestVersion" and method == "POST":
        handler._json(200, hub.latest_version(_json_obj(body)))
        return True

    if path == "/device/direct/connect" and method == "POST":
        payload = _json_obj(body)
        hub.touch_camera(hub._camera_id(payload), remote_ip=remote_ip, event="connect", extra=payload)
        handler._json(200, _ok())
        return True

    if path == "/api/heartbeat" and method == "POST":
        payload = _json_obj(body)
        hub.touch_camera(hub._camera_id(payload), remote_ip=remote_ip, event="heartbeat", extra=payload)
        handler._json(200, {"result": 0, "timestamp": int(time.time())})
        return True

    if path.startswith("/deviceMsg/") and method == "POST":
        kind = path[len("/deviceMsg/"):].strip("/")
        payload = hub.parse_ota_payload(kind, body, handler.headers.get("Content-Type") or "")
        protobuf = _wants_protobuf(handler, body)
        if kind == "otaRequest":
            result = hub.handle_ota_request(payload, remote_ip)
            _send_ota(handler, result, encode_ota_request_response, protobuf)
            return True
        if kind == "otaSuccess":
            result = hub.handle_ota_success(payload, remote_ip)
            _send_ota(handler, result, encode_ota_success_response, protobuf)
            return True
        if kind == "otaFinish":
            result = hub.handle_ota_finish(payload, remote_ip)
            _send_ota(handler, result, encode_ota_finish_response, protobuf)
            return True
        camera_id = hub._camera_id(payload)
        hub.touch_camera(camera_id, remote_ip=remote_ip, event=kind, extra=payload)
        event = {"event": kind, "camera": camera_id, **{k: v for k, v in payload.items() if k != "event"}}
        if kind in ("pir", "pirAlarm"):
            event["event"] = "pir"
        if kind == "lowBattery":
            event["event"] = "low_battery"
        try:
            handler.server_state().record_event(event)
        except Exception:
            pass
        handler._json(200, _ok())
        return True

    if path.startswith("/api/dc/video/") and method in ("PUT", "POST"):
        raw_name = unquote(path[len("/api/dc/video/"):])
        if not raw_name or ".." in raw_name or "/" in raw_name or "\\" in raw_name:
            handler._json(400, {"error": "bad path"})
            return True
        name = _safe_filename(raw_name, "")
        if not name:
            handler._json(400, {"error": "bad path"})
            return True
        if not body:
            handler._json(400, {"error": "empty body"})
            return True
        suffix = Path(name).suffix.lower() or ".mp4"
        folder = "snapshots" if suffix in (".jpg", ".jpeg", ".png", ".webp") else "clips"
        stored = handler.server_state().store_media(folder, body, suffix, prefix="remote_")
        kind = "snapshot" if folder == "snapshots" else "clip"
        handler.server_state().record_event({"event": kind, "file": stored, "source": "remote"})
        if kind == "clip":
            handler.server_state().note_visit(source="clip", clip_name=stored)
        else:
            handler.server_state().note_visit(source="snapshot", snapshot_name=stored)
        handler._json(200, _ok({"file": stored}))
        return True

    if path in ("/device/direct/uploadLog", "/api/log", "/device/direct/errorReport") and method == "POST":
        hub.store_log(path.rsplit("/", 1)[-1], body)
        handler._json(200, _ok())
        return True

    if path == "/device/direct/reportOtaSize" and method == "POST":
        handler._json(200, hub.report_size(_json_obj(body), remote_ip))
        return True

    if path.startswith("/api/ota/download/") and method in ("GET", "HEAD"):
        rest = path[len("/api/ota/download/"):]
        token, _, filename = rest.partition("/")
        found = hub.token_firmware(token, filename)
        if not found:
            handler._json(404, {"error": "not found"})
            return True
        _fw, file_path = found
        handler._send_file(file_path, "no-store")
        return True

    if path == "/ws" and method == "GET":
        handle_websocket(handler, hub, remote_ip)
        return True

    handler._json(404, {"error": "not found"})
    return True


def handler_cfg_lan(handler) -> bool:
    cfg = handler.server_state().cfg
    if cfg.get("cloud_lan_mode") in (True, "true", "1", 1):
        return True
    public = str(cfg.get("public_base_url") or cfg.get("cloud_public_host") or "")
    remote = str((handler.server_state().remote or {}).get("url") or "")
    return not public and not remote


def handle_admin(handler, method: str, path: str, body: bytes) -> bool:
    if not ota_admin_path(path):
        return False
    hub: OtaHub = handler.state_ota()
    admin_only = path == "/api/ota/build" or path.endswith("/file")
    needed = "admin" if admin_only or method not in ("GET", "HEAD") else "viewer"
    if handler._require(needed) is None:
        return True

    if path == "/api/ota/firmware" and method == "GET":
        handler._json(200, {"firmware": hub.list_firmware(), "cameras": hub.list_cameras()})
        return True

    if path == "/api/ota/build" and method == "POST":
        handle_build(handler, hub, body)
        return True

    file_match = re.fullmatch(r"/api/ota/firmware/([A-Za-z0-9]{8,32})/file", path)
    if file_match and method in ("GET", "HEAD"):
        fw = hub.get_firmware(file_match.group(1))
        file_path = hub.firmware_file(file_match.group(1))
        if fw is None or file_path is None:
            handler._json(404, {"error": "firmware not found"})
            return True
        handler._send_file(file_path, "no-store")
        return True

    if path == "/api/ota/firmware" and method == "POST":
        filename = handler.headers.get("X-Firmware-Filename") or "firmware.fw"
        notes = handler.headers.get("X-Firmware-Notes") or ""
        external = handler.headers.get("X-Firmware-Url") or ""
        query = parse_qs(urlparse(handler.path).query)
        filename = (query.get("filename") or [filename])[0]
        notes = (query.get("notes") or [notes])[0]
        external = (query.get("external_url") or [external])[0]
        blob = body
        ctype = handler.headers.get("Content-Type") or ""
        if "multipart/form-data" in ctype:
            parsed = parse_multipart(body, ctype)
            blob = parsed.get("file") or parsed.get("firmware") or b""
            filename = parsed.get("filename") or filename
            notes = parsed.get("notes") or notes
            external = parsed.get("external_url") or external
        elif body[:1] == b"{":
            handler._json(400, {"error": "upload the .fw as raw bytes or multipart form data"})
            return True
        try:
            rec = hub.save_firmware(blob, filename, notes=notes, external_url=external)
        except FwValidationError as exc:
            handler._json(400, {"error": str(exc)})
            return True
        handler._json(200, {"ok": True, "firmware": rec})
        return True

    if path.startswith("/api/ota/firmware/") and method == "DELETE":
        fw_id = path[len("/api/ota/firmware/"):]
        if "/" in fw_id:
            handler._json(404, {"error": "not found"})
            return True
        result = hub.delete_firmware(fw_id)
        if result == "missing":
            handler._json(404, {"error": "firmware not found"})
        elif result == "active":
            handler._json(409, {"error": "firmware is referenced by an active OTA job"})
        else:
            handler._json(200, {"ok": True})
        return True

    m = re.fullmatch(r"/api/cameras/([^/]+)/ota/(deploy|status|cancel)", path)
    if not m:
        handler._json(404, {"error": "not found"})
        return True
    camera_id, action = m.group(1), m.group(2)
    if not CAMERA_ID.fullmatch(camera_id):
        handler._json(400, {"error": "bad camera id"})
        return True
    if action == "status" and method == "GET":
        handler._json(200, hub.status_payload(camera_id))
        return True
    if action == "deploy" and method == "POST":
        payload = _json_obj(body)
        fw_id = str(payload.get("firmware_id") or "")
        force = bool(payload.get("force"))
        override = str(payload.get("download_url_override") or "")
        try:
            job = hub.deploy(camera_id, fw_id, force=force, download_url_override=override, handler=handler)
        except PermissionError as exc:
            handler._json(409, {"error": str(exc)})
            return True
        except RuntimeError as exc:
            handler._json(409, {"error": str(exc)})
            return True
        except ValueError as exc:
            handler._json(404, {"error": str(exc)})
            return True
        handler._json(200, {"ok": True, "job": job})
        return True
    if action == "cancel" and method == "POST":
        try:
            job = hub.cancel(camera_id)
        except RuntimeError as exc:
            handler._json(409, {"error": str(exc)})
            return True
        if job is None:
            handler._json(404, {"error": "no pending OTA job"})
            return True
        handler._json(200, {"ok": True, "job": job})
        return True
    handler._json(405, {"error": "method not allowed"})
    return True


def handle_build(handler, hub: OtaHub, body: bytes) -> None:
    ctype = handler.headers.get("Content-Type") or ""
    stock = b""
    payload: dict = {}
    if "multipart/form-data" in ctype:
        parsed = parse_multipart(body, ctype)
        stock = parsed.get("file") or b""
        payload = {k: v for k, v in parsed.items() if k not in ("file",)}
    elif body[:1] == b"{":
        payload = _json_obj(body)
    else:
        handler._json(400, {"error": "send multipart form data or JSON with firmware_id"})
        return
    try:
        spec = validate_request(payload)
    except BuilderError as exc:
        handler._json(400, {"error": str(exc)})
        return
    if not stock and spec["firmware_id"]:
        stock = hub.firmware_bytes(spec["firmware_id"]) or b""
        stored = hub.get_firmware(spec["firmware_id"])
        if stored and not payload.get("filename"):
            spec["filename"] = stored.get("filename") or spec["filename"]
    if not stock:
        handler._json(400, {"error": "upload a stock .fw or choose a stored firmware build"})
        return
    try:
        built, info = build_custom_fw(stock, spec)
        rec = hub.save_firmware(
            built,
            "roost-%s-%s.fw" % (spec["mode"], spec["host"].replace(".", "-")),
            notes="Built in %s mode for %s" % (spec["mode"], spec["origin"]),
            extra=info,
        )
    except BuilderError as exc:
        handler._json(400, {"error": str(exc)})
        return
    except FwValidationError as exc:
        handler._json(400, {"error": str(exc)})
        return
    except FileNotFoundError as exc:
        handler._json(500, {"error": str(exc)})
        return
    rec["download_path"] = "/api/ota/firmware/%s/file" % rec["id"]
    handler._json(200, {"ok": True, "firmware": rec})


def parse_multipart(body: bytes, content_type: str) -> dict:
    m = re.search(r"boundary=([^;]+)", content_type)
    if not m:
        return {}
    boundary = m.group(1).strip().strip('"').encode()
    parts = body.split(b"--" + boundary)
    out: dict = {}
    for part in parts:
        if not part or part in (b"--", b"--\r\n", b"\r\n"):
            continue
        header_blob, _, data = part.partition(b"\r\n\r\n")
        if data.endswith(b"\r\n"):
            data = data[:-2]
        headers = header_blob.decode("utf-8", "replace")
        name_m = re.search(r'name="([^"]+)"', headers)
        if not name_m:
            continue
        name = name_m.group(1)
        file_m = re.search(r'filename="([^"]*)"', headers)
        if file_m:
            out["file"] = data
            out["filename"] = file_m.group(1)
        else:
            out[name] = data.decode("utf-8", "replace")
    return out


def handle_websocket(handler, hub: OtaHub, remote_ip: str) -> None:
    key = handler.headers.get("Sec-WebSocket-Key")
    if (handler.headers.get("Upgrade") or "").lower() != "websocket" or not key:
        handler._json(400, {"error": "websocket upgrade required"})
        return
    accept = hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()
    import base64
    handler.send_response(101, "Switching Protocols")
    handler.send_header("Upgrade", "websocket")
    handler.send_header("Connection", "Upgrade")
    handler.send_header("Sec-WebSocket-Accept", base64.b64encode(accept).decode())
    handler.end_headers()
    hub.touch_camera(str(handler.server_state().cfg.get("camera_name") or "birdfeeder"),
                     remote_ip=remote_ip, event="websocket")
    handler.close_connection = True
    try:
        handler.connection.settimeout(60)
        while True:
            hdr = handler.rfile.read(2)
            if len(hdr) < 2:
                break
            opcode = hdr[0] & 0x0F
            masked = hdr[1] & 0x80
            length = hdr[1] & 0x7F
            if length == 126:
                ext = handler.rfile.read(2)
                if len(ext) < 2:
                    break
                length = int.from_bytes(ext, "big")
            elif length == 127:
                ext = handler.rfile.read(8)
                if len(ext) < 8:
                    break
                length = int.from_bytes(ext, "big")
            mask = handler.rfile.read(4) if masked else b""
            payload = handler.rfile.read(length) if length else b""
            if masked and mask:
                payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
            if opcode == 8:
                break
            if opcode == 9:
                # pong
                handler.wfile.write(bytes([0x8A, len(payload)]) + payload)
                handler.wfile.flush()
            hub.touch_camera(str(handler.server_state().cfg.get("camera_name") or "birdfeeder"),
                             remote_ip=remote_ip, event="websocket")
    except Exception:
        pass
