#!/usr/bin/env python3
"""Roost: self-hosted local backend for VicoHome T23ZN cameras.

Includes native camera settings, sharing, Home Assistant MQTT discovery,
and a built-in bird identification visit log.

Zero cloud. Receives local event/status posts and snapshot/clip uploads,
optionally pulls the camera RTSP stream and writes HLS + JPEG snapshots,
and publishes Home Assistant MQTT discovery entities.

Configuration: environment variables override config.yaml.
"""
from __future__ import annotations

import base64
import collections
import gzip
import hashlib
import hmac
import html
import json
import os
import re
import secrets
import shutil
import socket
import struct
import subprocess
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from native_features import FEATURE_CATALOG, merge_settings
from alerts import Alerts
from animals import Animals, is_animal
from known import Known
from garden import Garden
from updates import STAYED_UP, Updates
from public_page import PublicPage
from movies import Movies, parse_day
from power import Power, sun
from importer import Importer, when
from db import VisitDB
from live import CAMERA, mask_url
from camera import BadSignature, WrongClock
from card import recorded_at
from units import MAIN, Unit, Units
import ota
import wake
from bird_id import BirdIdentifier
from unsubscribird import DEFAULTS as UNSUB_DEFAULTS, Unsubscribird
from empties import Empties
from birds_api import BirdsRouter, _atomic_write_json as write_json, required_role as birds_required_role
from ha_api import SERVER_VERSION, HomeAssistantBridge

STATIC_DIR = Path(__file__).resolve().parent / "static"

CONTENT_TYPES = {
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp",
    ".mp4": "video/mp4", ".webm": "video/webm",
    ".m3u8": "application/vnd.apple.mpegurl", ".ts": "video/mp2t",
    ".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8", ".svg": "image/svg+xml",
}
GZIP_TYPES = ("application/json", "application/javascript", "image/svg+xml")
GZIP_MIN_BYTES = 1024

# Uploaded media is written once under a unique name and never edited.
DISK_LOW = 2_000_000_000  # bytes
CACHE_MEDIA = "private, max-age=2592000, immutable"
CACHE_ASSET = "public, max-age=31536000, immutable"
CACHE_REVALIDATE = "no-cache"
CACHE_NEVER = "no-store"

SESSION_COOKIE = "roost_session"
SHARE_COOKIE = "vico_token"
SESSION_SECONDS = 30 * 24 * 3600
MAX_SESSIONS = 200
MAX_FAILURES = 10  # wrong passwords from one address before it has to wait
FAILURE_WINDOW = 10 * 60  # seconds

DEFAULTS = {
    "http_host": "0.0.0.0",
    "http_port": 8787,
    "data_dir": "/data",
    "camera_name": "birdfeeder",
    "camera_rtsp_url": "",
    "rtsp_main_path": "MainStream",
    "rtsp_sub_path": "SubStream",
    "enable_hls": False,
    "mqtt_host": "",
    "mqtt_port": 1883,
    "mqtt_user": "",
    "mqtt_password": "",
    "mqtt_prefix": "vicohome_local",
    "discovery_prefix": "homeassistant",
    "public_base_url": "",
    "admin_token": "",
    "device_token": "",
    "timezone": "UTC",
    "bird_backend": "auto",
    "bird_model_path": "",
    "bird_labels_path": "",
    "bird_hf_model": "",
    "bird_openai_base_url": "",
    "bird_openai_api_key": "",
    "bird_openai_model": "",
    "bird_visit_window": 120,
    "shadow_mqtt_enabled": False,
    "shadow_mqtt_topic": "",
    **UNSUB_DEFAULTS,
}


def _parse_simple_yaml(text: str) -> dict:
    data = {}
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        key, val = line.split(":", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if val.lower() in ("true", "yes"):
            data[key] = True
        elif val.lower() in ("false", "no"):
            data[key] = False
        elif val.isdigit():
            data[key] = int(val)
        else:
            data[key] = val
    return data


def load_config(path: str | None = None) -> dict:
    cfg = dict(DEFAULTS)
    path = path or os.environ.get("ROOST_CONFIG") or os.environ.get("VICO_CONFIG", "")
    if path and Path(path).is_file():
        cfg.update(_parse_simple_yaml(Path(path).read_text(encoding="utf-8")))
    env_map = {
        "VICO_HTTP_HOST": "http_host",
        "VICO_HTTP_PORT": "http_port",
        "VICO_DATA_DIR": "data_dir",
        "VICO_CAMERA_NAME": "camera_name",
        "VICO_CAMERA_RTSP_URL": "camera_rtsp_url",
        "VICO_ENABLE_HLS": "enable_hls",
        "VICO_MQTT_HOST": "mqtt_host",
        "VICO_MQTT_PORT": "mqtt_port",
        "VICO_MQTT_USER": "mqtt_user",
        "VICO_MQTT_PASSWORD": "mqtt_password",
        "VICO_MQTT_PREFIX": "mqtt_prefix",
        "VICO_DISCOVERY_PREFIX": "discovery_prefix",
        "VICO_PUBLIC_BASE_URL": "public_base_url",
        "VICO_ADMIN_TOKEN": "admin_token",
        "VICO_DEVICE_TOKEN": "device_token",
        "VICO_UNSUBSCRIBIRD_URL": "unsubscribird_url",
        "VICO_UNSUBSCRIBIRD_PUBLIC_URL": "unsubscribird_public_url",
        "VICO_UNSUBSCRIBIRD_BRIDGE_TOPIC": "unsubscribird_bridge_topic",
        "VICO_UNSUBSCRIBIRD_SERIAL": "unsubscribird_serial",
        "VICO_UNSUBSCRIBIRD_FORWARD": "unsubscribird_forward",
        "VICO_UNSUBSCRIBIRD_CLIP_URL": "unsubscribird_clip_url",
        "ROOST_HTTP_HOST": "http_host",
        "ROOST_HTTP_PORT": "http_port",
        "ROOST_DATA_DIR": "data_dir",
        "ROOST_CAMERA_NAME": "camera_name",
        "ROOST_CAMERA_RTSP_URL": "camera_rtsp_url",
        "ROOST_ENABLE_HLS": "enable_hls",
        "ROOST_MQTT_HOST": "mqtt_host",
        "ROOST_MQTT_PORT": "mqtt_port",
        "ROOST_MQTT_USER": "mqtt_user",
        "ROOST_MQTT_PASSWORD": "mqtt_password",
        "ROOST_MQTT_PREFIX": "mqtt_prefix",
        "ROOST_ADMIN_TOKEN": "admin_token",
        "ROOST_DEVICE_TOKEN": "device_token",
        "ROOST_TIMEZONE": "timezone",
        "VICO_TIMEZONE": "timezone",
        "ROOST_BIRD_BACKEND": "bird_backend",
        "ROOST_BIRD_MODEL_PATH": "bird_model_path",
        "ROOST_BIRD_LABELS_PATH": "bird_labels_path",
        "ROOST_BIRD_HF_MODEL": "bird_hf_model",
        "ROOST_BIRD_OPENAI_BASE_URL": "bird_openai_base_url",
        "ROOST_BIRD_OPENAI_API_KEY": "bird_openai_api_key",
        "ROOST_BIRD_OPENAI_MODEL": "bird_openai_model",
        "ROOST_SHADOW_MQTT_ENABLED": "shadow_mqtt_enabled",
        "ROOST_SHADOW_MQTT_TOPIC": "shadow_mqtt_topic",
    }
    for env, key in env_map.items():
        if env in os.environ and os.environ[env] != "":
            val = os.environ[env]
            if key in ("http_port", "mqtt_port"):
                cfg[key] = int(val)
            elif key in ("enable_hls", "unsubscribird_forward", "shadow_mqtt_enabled"):
                cfg[key] = val.lower() in ("1", "true", "yes", "on")
            else:
                cfg[key] = val
    return cfg


def mqtt_remaining_length(n: int) -> bytes:
    out = bytearray()
    while True:
        byte = n % 128
        n //= 128
        if n:
            byte |= 0x80
        out.append(byte)
        if not n:
            return bytes(out)


def mqtt_str(s: str) -> bytes:
    b = s.encode("utf-8")
    return struct.pack("!H", len(b)) + b


# What the camera's Wi-Fi chip says about why it switched the camera on.
CAMERA_GONE = 1800  # seconds without a word before a camera counts as gone
START_REASONS = {0: "motion", 1: "Connect", 2: "its reset button", 3: "its bell button", 4: "a tamper alarm", 5: "charger plugged in", 6: "its timer",
                 7: "low battery", 8: "switched on", 9: "it had stopped responding", 10: "its software crashed", 11: "Wi-Fi trouble",
                 12: "its Wi-Fi chip started over", 14: "motion", 15: "Wi-Fi trouble", 16: "charged enough", 17: "a firmware update", 18: "it restarted itself",
                 23: "Roost woke it", 24: "it restarted without a reason"}


def has_index(mp4: bytes) -> bool:
    """Whether a recording was finished. The part that says where everything is comes last."""
    at = 0
    while at + 8 <= len(mp4):
        size = int.from_bytes(mp4[at:at + 4], "big")
        if size < 8 or size > len(mp4) - at:
            return False
        if mp4[at + 4:at + 8] == b"moov":
            return True
        at += size
    return False


class MqttPublisher:
    RETRY_SECONDS = 15

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.lock = threading.Lock()
        self.sock = None
        # After a failed connect, skip publishing until this time. Without it, every
        # message of a state update waits for its own connect timeout, on the camera's
        # upload request.
        self.retry_at = 0.0

    @property
    def enabled(self) -> bool:
        return bool(self.cfg.get("mqtt_host"))

    def _connect(self) -> None:
        if self.sock:
            return
        s = socket.create_connection((self.cfg["mqtt_host"], int(self.cfg["mqtt_port"])), timeout=5)
        client_id = mqtt_str("roost-server")
        flags = 0x02  # clean session
        payload = client_id
        user = self.cfg.get("mqtt_user") or ""
        password = self.cfg.get("mqtt_password") or ""
        if user:
            flags |= 0x80
            payload += mqtt_str(user)
        if password:
            flags |= 0x40
            payload += mqtt_str(password)
        # Keepalive 0: this publisher never sends pings, so any other value lets the
        # broker drop the connection while the camera is quiet.
        vh = mqtt_str("MQTT") + bytes([4, flags]) + struct.pack("!H", 0)
        body = vh + payload
        packet = bytes([0x10]) + mqtt_remaining_length(len(body)) + body
        s.sendall(packet)
        ack = s.recv(4)
        if len(ack) < 4 or ack[0] != 0x20 or ack[3] != 0:
            s.close()
            raise RuntimeError("MQTT CONNACK failed")
        self.sock = s

    def publish(self, topic: str, payload: str | bytes, retain: bool = False) -> bool:
        if not self.enabled:
            return False
        if isinstance(payload, str):
            payload = payload.encode("utf-8")
        with self.lock:
            if self.sock is None:
                if time.monotonic() < self.retry_at:
                    return False
                try:
                    self._connect()
                except Exception:
                    self.retry_at = time.monotonic() + self.RETRY_SECONDS
                    return False
            try:
                body = mqtt_str(topic) + payload
                header = 0x30 | (0x01 if retain else 0x00)
                packet = bytes([header]) + mqtt_remaining_length(len(body)) + body
                self.sock.sendall(packet)
                return True
            except Exception:
                try:
                    if self.sock:
                        self.sock.close()
                except Exception:
                    pass
                self.sock = None
                return False


DISCOVERY_ENTITIES = [
    ("binary_sensor", "motion", {"device_class": "motion", "name": "Motion"}),
    ("sensor", "battery", {"device_class": "battery", "unit_of_measurement": "%", "name": "Battery"}),
    ("binary_sensor", "charging", {"device_class": "battery_charging", "name": "Charging"}),
    ("sensor", "rssi", {"device_class": "signal_strength", "unit_of_measurement": "dBm", "name": "Wi-Fi RSSI"}),
    ("sensor", "wakeup", {"name": "Wake reason"}),
    ("sensor", "last_event", {"name": "Last event"}),
    ("camera", "snapshot", {"name": "Snapshot"}),
    ("binary_sensor", "dormancy", {"name": "Dormancy / night sleep"}),
    ("sensor", "charging_mode", {"name": "Charging mode"}),
    ("binary_sensor", "solar", {"name": "Solar charging"}),
    ("sensor", "solar_state", {"name": "Solar state"}),
    ("sensor", "solar_voltage", {"name": "Solar voltage", "device_class": "voltage", "unit_of_measurement": "V"}),
    ("sensor", "sd_free", {"unit_of_measurement": "MB", "name": "SD free"}),
    ("sensor", "sd_used", {"unit_of_measurement": "MB", "name": "SD used"}),
    ("binary_sensor", "charge_auto_power_on", {"name": "Auto power on at charge threshold"}),
    ("sensor", "charge_auto_power_on_capacity", {"name": "Auto power on capacity", "unit_of_measurement": "%"}),
    ("binary_sensor", "dormancy_plan", {"name": "Dormancy plan"}),
]


def _alert_category(kind: str) -> str | None:
    """Map an event kind to the notification preference that controls it."""
    k = str(kind or "").lower()
    if k in ("pir", "motion", "pir_wake", "motion_detected"):
        return "motion"
    if "bird" in k or "visit" in k:
        return "birds"
    if "batt" in k and "low" in k:
        return "battery"
    return None


class State:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.lock = threading.Lock()
        self.events: list[dict] = []
        self.data = Path(cfg["data_dir"])
        self.data.mkdir(parents=True, exist_ok=True)
        (self.data / "snapshots").mkdir(exist_ok=True)
        (self.data / "clips").mkdir(exist_ok=True)
        self.here = threading.local()  # which camera the request in this thread is about
        self.units = Units(self)
        self.recordings_lock = threading.Lock()
        self.disk_told = False
        self.small_lock = threading.BoundedSemaphore(2)
        self.classify_lock = threading.Lock()
        self.ota = ota.OtaHub(self)
        self.mqtt = MqttPublisher(cfg)
        self.unsub = Unsubscribird(cfg, self.mqtt, self.data)
        self.db = VisitDB(self.data / "roost.sqlite3", str(cfg.get("timezone") or "UTC"))
        self.birds = BirdIdentifier(cfg)
        self.empties = Empties(self.db, self.data, self.classify_visit, self.study_company)
        self.birds_api = BirdsRouter(self.db, self.birds, cfg, data_dir=self.data, empties=self.empties)
        self.ha = HomeAssistantBridge(self, self.db, cfg, self.data)
        self.alerts = Alerts(self.data, self.db, self.web_address, self.camera_label)
        self.importer = Importer(self)
        self.power = Power(self)
        self.movies = Movies(self)
        self.garden = Garden(self)
        self.animals = Animals(self)
        self.known = Known(self)
        self.updates = Updates(self, SERVER_VERSION)
        self.public = PublicPage(self)
        self.told: collections.deque = collections.deque(maxlen=500)  # visits that had their alert
        self.gone: set[str] = set()  # cameras that have not called for a long time
        self.shadow = None
        self.ha_commands = None
        self.shares_path = self.data / "shares.json"
        self.shares = []
        if self.shares_path.is_file():
            try:
                loaded = json.loads(self.shares_path.read_text(encoding="utf-8"))
                if isinstance(loaded, list):
                    self.shares = loaded
            except Exception:
                pass
        self.remote_path = self.data / "remote.json"
        self.remote = self._load_remote()
        self._password_seen = ""
        self._password_lock = threading.Lock()
        self._failures: dict[str, list[float]] = {}
        self.sessions_path = self.data / "sessions.json"
        self.sessions: dict[str, dict] = self._load_sessions()
        self._latest_snapshot: dict[str, tuple[int, Path | None]] = {}

    # ---- alerts ----------------------------------------------------------------

    def web_address(self) -> str:
        """Where Roost can be opened from anywhere, if there is such an address."""
        remote = self.remote if self.remote.get("enabled") else {}
        return str(remote.get("url") or self.units.all[MAIN].link.saved.get("url") or "")

    def camera_label(self, key: str) -> str:
        unit = next((u for u in self.units.all.values() if u.key == key), None)
        return self.units.name(unit) if unit else "the feeder"

    @staticmethod
    def write(path: Path, data: dict) -> None:
        write_json(path, data)

    def camera_there(self, now: float) -> bool:
        """Whether a camera has been in touch the whole day, so that no visits means no birds."""
        return any(u.link.paired() and (u.link.online() or u.link.asleep()) for u in list(self.units.all.values())) and not self.gone

    def watch_cameras(self) -> None:
        """Once a minute: say when a camera has gone, and when it is back."""
        for unit in list(self.units.all.values()):
            link = unit.link
            if not link.paired() or not link.seen:
                continue
            there = link.online() or link.asleep()
            quiet = time.time() - link.seen
            if there == (unit.id in self.gone) and (there or quiet > CAMERA_GONE):
                (self.gone.discard if there else self.gone.add)(unit.id)
                name, now = self.units.name(unit), datetime.fromtimestamp(link.seen, self.db.tz).strftime("%H:%M")
                self.alerts.send("camera", {"title": f"{name} is back" if there else f"{name} is gone",
                                            "message": "" if there else f"It last called at {now}. Its battery may be empty, or it lost the Wi-Fi.", "camera": unit.key, "online": there})

    def watch(self) -> None:
        def loop(name, every, what):
            while True:
                time.sleep(every)
                try:
                    what()
                except Exception as exc:
                    print(f"roost: {name} failed: {exc!r}", flush=True)
        threading.Thread(target=self.shrink_all, daemon=True, name="roost-small").start()
        for job in (("watching the cameras", 60, self.watch_cameras), ("the evening's recap", 300, self.movies.tick), ("the weather", 600, self.garden.tick), ("watching the disk", 600, self.watch_disk), ("learning from confirmed visits", 120, self.learn), ("looking for known birds", 15, self.known.tick), ("checking for an update", 900, self.updates.tick)):
            threading.Thread(target=loop, args=job, daemon=True, name="roost-watch").start()
        proven = threading.Timer(STAYED_UP, self.updates.started)
        proven.daemon = True
        proven.start()

    def in_use(self) -> bool:
        """Whether a restart would be in somebody's way."""
        return bool(self.importer.todo) or any(u.live.seen_by_people() for u in list(self.units.all.values()))

    # ---- cameras ---------------------------------------------------------------
    # Everything below works on "the camera of this request", or the first one.

    @property
    def unit(self) -> Unit:
        return getattr(self.here, "unit", None) or self.units.all[MAIN]

    @property
    def camera(self):
        return self.unit.link

    @property
    def live(self):
        return self.unit.live

    @property
    def status(self) -> dict:
        return self.unit.status

    @property
    def settings(self) -> dict:
        return self.unit.settings

    @settings.setter
    def settings(self, value: dict) -> None:
        self.unit.settings = value

    @property
    def settings_path(self) -> Path:
        return self.unit.settings_path

    def base_topic(self) -> str:
        return f"{self.cfg['mqtt_prefix']}/{self.cfg['camera_name']}"

    def publish_discovery(self) -> int:
        if not self.mqtt.enabled:
            return 0
        device = {
            "identifiers": [f"vicohome_local_{self.cfg['camera_name']}"],
            "name": f"VicoHome {self.cfg['camera_name']}",
            "manufacturer": "VicoHome",
            "model": "CG625-BD2-W5K1",
        }
        count = 0
        prefix = self.cfg["discovery_prefix"]
        base = self.base_topic()
        for component, object_id, extra in DISCOVERY_ENTITIES:
            topic = f"{prefix}/{component}/{self.cfg['camera_name']}/{object_id}/config"
            payload = {
                "name": extra["name"],
                "unique_id": f"vicohome_local_{self.cfg['camera_name']}_{object_id}",
                "device": device,
            }
            if component == "camera":
                payload["topic"] = f"{base}/snapshot"
            else:
                payload["state_topic"] = f"{base}/{object_id}"
            for k, v in extra.items():
                if k != "name":
                    payload[k] = v
            if self.mqtt.publish(topic, json.dumps(payload), retain=True):
                count += 1
        return count

    def publish_state(self) -> None:
        if not self.mqtt.enabled:
            return
        base = self.base_topic()
        with self.lock:
            st = dict(self.status)
        mapping = {
            "motion": "ON" if st.get("motion") else "OFF",
            "battery": st.get("battery"),
            "charging": None if st.get("charging") is None else ("ON" if st.get("charging") else "OFF"),
            "dormancy": None if st.get("dormancy") is None else ("ON" if st.get("dormancy") in (True, 1, "1", "on", "ON") else "OFF"),
            "charging_mode": st.get("charging_mode"),
            "solar": None if st.get("solar") is None else ("ON" if st.get("solar") in (True, 1, "1", "on", "ON") else "OFF"),
            "solar_state": st.get("solar_state"),
            "solar_voltage": st.get("solar_voltage"),
            "sd_free": st.get("sd_free"),
            "sd_used": st.get("sd_used"),
            "rssi": st.get("rssi"),
            "wakeup": st.get("wakeup"),
            "last_event": st.get("last_event"),
        }
        for key, val in mapping.items():
            if val is None:
                continue
            self.mqtt.publish(f"{base}/{key}", str(val), retain=True)

    def _low_battery_transition(self, battery, kind: str) -> dict | None:
        """Caller holds self.lock. Emit one low_battery alert per downward crossing."""
        if kind == "low_battery":
            return None
        try:
            level = float(battery)
        except (TypeError, ValueError):
            return None
        threshold = 20
        ha = getattr(self, "ha", None)
        if ha is not None:
            try:
                raw = ha.ha_config().get("low_battery_threshold")
                threshold = 20 if raw in (None, "") else int(raw)
            except Exception:
                threshold = 20
        if level > threshold:
            self._low_battery_alerted = False
            return None
        if getattr(self, "_low_battery_alerted", False):
            return None
        self._low_battery_alerted = True
        alert = {"event": "low_battery", "battery": battery, "threshold": threshold,
                 "received": int(time.time()), "alert": "battery"}
        self.events.append(alert)
        self.events = self.events[-200:]
        return alert

    def camera_called(self, report: dict) -> None:
        """Take over what the camera's regular call says. Only a start or motion is an event."""
        unit = self.unit
        unit.take_over_live(report)
        with self.lock:
            unit.status["updated"] = int(time.time())
            for name in ("rssi", "charging"):
                if report.get(name, 0) != 0 or report.get(name) is False:  # a signal of 0 means it could not be measured
                    unit.status[name] = report[name]
            if "card_mb" in report:
                total, free = report["card_mb"], report.get("card_free_mb", 0)
                unit.status.update(sd_total=total, sd_free=free, sd_used=max(0, total - free))  # in MB
            if -110 < report.get("rssi", 0) < 0:
                unit.status["rssi"] = report["rssi"]
            if "charge_mv" in report:
                state = sun(report["charge_mv"], report.get("charging"))
                unit.status.update(solar_voltage=round(report["charge_mv"] / 1000, 2), solar_state=state, solar=state == "charging")
            low = None
            if 0 < report.get("battery", 0) <= 100:
                unit.status["battery"] = report["battery"]
                low = self._low_battery_transition(report["battery"], "status") if unit.main else None
            if unit.status["motion"] and time.time() - unit.moved > MOTION_SHOWN:
                unit.status["motion"] = False
        self.power.note(unit, report)
        if low:
            self.ha_notify("event", low)
            self.alerts.send("battery", {"message": f"{self.units.name(unit)} is at {low['battery']}%.", "battery": low["battery"], "camera": unit.key})
        moves, unit.moves = unit.moves, report.get("moves", 0)
        if report.get("started"):
            if report.get("wake") == 0:
                self.motion(unit, woke=True, report=report)
            else:
                new = (unit.link.last_update or {}).get("result") == "finished" and time.time() - unit.link.last_update["ended"] < 180
                self.record_event({"event": "camera_started", "source": "camera", "why": "its software was updated" if new else START_REASONS.get(report.get("wake"), "unknown"),
                                   **({"before": report["before"]} if report.get("before") else {}),
                                   **({"millivolts": report["millivolts"]} if "millivolts" in report else {})})
        elif "moves" in report and report["moves"] > moves:
            self.motion(unit, woke=False, report=report)
        if unit.expecting and report.get("recording") is True:
            unit.expecting = 0.0
        elif unit.expecting and report.get("recording") is False and time.time() - unit.expecting > 8:
            # The camera's program thinks it was nothing, or is waiting out its own cooldown.
            unit.recorder.start("motion", unit.seconds("pir", "pirRecordTime", 15), unit.expecting)
            unit.expecting = 0.0

    def motion(self, unit: Unit, woke: bool, report: dict) -> None:
        """The camera's motion sensor saw something."""
        now = time.time()
        if not woke and unit.link.night_ends(now) and "dark" in unit.link.info:
            return  # it is about to sleep through
        if not woke and (not unit.settings["pir"].get("pirSensor", True) or now - unit.moved < self.power.pause(unit)):
            return
        # Its Wi-Fi chip should not have woken it so soon after a recording. If it did all the same: back to sleep.
        early = woke and unit.moved and now - unit.moved < self.power.pause(unit) - 10
        unit.moved = unit.moved if early else now
        self.record_event({"event": "pir_wake" if woke else "motion", "source": "camera"})
        if unit.main:
            self.unsub.forward({"event": "pir_wake" if woke else "motion", "source": "camera"})
        if early:
            unit.link.recorded()
            return
        self.note_visit(source="event", camera=unit.key)
        # Woken by motion, the camera records to its card by itself, which starts sooner. Asking for live video at
        # the same time has made it start over, so Roost only records when it was awake already, or without a card,
        # or when nothing good has come from the card the last few times.
        if woke and report.get("card"):
            unit.no_clip += 1
            unit.expecting = now if unit.no_clip <= 3 else 0.0
        elif report.get("recording"):
            return  # the camera is still at it, from the motion before
        if not (woke and report.get("card")) or unit.no_clip > 3:
            unit.recorder.start("motion", unit.seconds("pir", "pirRecordTime", 15), now)

    def keep_recording(self, unit: Unit, body: bytes, why: str, moved: float) -> str:
        """Add a recording that Roost made itself to the library."""
        self.here.unit = unit
        with self.recordings_lock:
            if unit.recorder.stopped:  # the camera's own recording has just come in
                return ""
            name = self.store_media("clips", body, ".mp4", prefix=unit.prefix, at=moved)
            unit.recorder.made[name] = moved
            self.record_event({"event": "clip", "file": name})
            if unit.main:
                self.unsub.forward({"event": "clip", "file": name}, clip_name=name)
            if why == "motion":
                self.note_visit(source="clip", clip_name=name, camera=unit.key, at=moved)
        return name

    def card_recording(self, unit: Unit, body: bytes, name: str) -> dict:
        """A recording from the camera's SD card has arrived. Its name says when it was made."""
        if not has_index(body):  # the camera went off while it was recording: nothing can play this
            self.record_event({"event": "clip_damaged", "file": name})
            return {"ok": False}
        at = recorded_at(name)
        if not at and time.time() - unit.moved < 180:
            at = unit.moved  # its clock was not set yet
        unit.no_clip = 0
        with self.recordings_lock:
            copy = None
            if at:
                copy = next((k for k, t in unit.recorder.made.items() if -60 < t - at < 60), None)
                if unit.moved and abs(unit.moved - at) < 60:
                    unit.recorder.cancel()  # this one is better: it started sooner
            if copy:  # the same moment, recorded by Roost from live video
                self.db.forget_clip("clips/" + copy)
            result = self.store_upload("clips", body, at=at)
            if copy:
                unit.recorder.made.pop(copy, None)
                (self.data / "clips" / copy).unlink(missing_ok=True)
                (self.data / "snapshots" / (Path(copy).stem + ".jpg")).unlink(missing_ok=True)
        if at and time.time() - at < 180:
            unit.link.recorded()
        return result

    def record_event(self, event: dict) -> dict:
        event = dict(event)
        event.setdefault("received", int(time.time()))
        kind = str(event.get("event") or event.get("type") or "status")
        unit = self.unit
        event.setdefault("cam", unit.id)
        event.setdefault("alert", _alert_category(kind))
        low_battery_event = None
        with self.lock:
            self.events.append(event)
            self.events = self.events[-200:]
            if kind != "bird_visit":
                self.status["last_event"] = kind
                self.status["updated"] = event["received"]
            if kind in ("pir", "motion", "pir_wake"):
                self.status["motion"] = True
                self.status["wakeup"] = event.get("wakeup") or kind
            if "wakeup" in event:
                self.status["wakeup"] = event["wakeup"]
            if "battery" in event:
                self.status["battery"] = event["battery"]
                low_battery_event = self._low_battery_transition(event["battery"], kind)
            if "charging" in event:
                self.status["charging"] = event["charging"]
            if "isCharging" in event:
                self.status["charging"] = event["isCharging"]
            if "batteryLevel" in event:
                self.status["battery"] = event["batteryLevel"]
                if "battery" not in event:
                    low_battery_event = self._low_battery_transition(event["batteryLevel"], kind)
            for src, dst in (
                ("chargingMode", "charging_mode"),
                ("charging_mode", "charging_mode"),
                ("solar", "solar"),
                ("isSolar", "solar"),
                ("solar_state", "solar_state"),
                ("solarState", "solar_state"),
                ("solar_voltage", "solar_voltage"),
                ("solarVoltage", "solar_voltage"),
                ("dormancy", "dormancy"),
                ("dormancyStatus", "dormancy"),
                ("sd_total", "sd_total"),
                ("sd_used", "sd_used"),
                ("sd_free", "sd_free"),
            ):
                if src in event and event[src] not in ("", None):
                    self.status[dst] = event[src]
            sd = event.get("sdCard")
            if isinstance(sd, dict):
                for src, dst in (("total", "sd_total"), ("used", "sd_used"), ("free", "sd_free")):
                    if src in sd:
                        self.status[dst] = sd[src]
            if "rssi" in event and event["rssi"] not in ("", None):
                self.status["rssi"] = event["rssi"]
            if kind in ("motion_clear", "idle"):
                self.status["motion"] = False
            snapshot = dict(self.status)
        if unit.main:
            self.publish_state()
        self.ha_notify("event", event)
        if kind in ("pir", "motion", "pir_wake"):
            self.alerts.send("motion", {"message": f"At {self.units.name(unit)}", "camera": unit.key})
        return snapshot


    def _media_rel(self, folder: str, name: str) -> str:
        return f"{folder}/{name}"

    def _read_media(self, rel: str | None) -> bytes | None:
        if not rel:
            return None
        rel = str(rel).lstrip("/")
        if ".." in rel or rel.startswith("/"):
            return None
        target = (self.data / rel).resolve()
        if not str(target).startswith(str(self.data.resolve())):
            return None
        if target.is_file():
            return target.read_bytes()
        return None

    def small(self, name: str) -> Path | None:
        """A small copy of a picture, for lists. Made the first time somebody wants it."""
        big, to = self.data / "snapshots" / name, self.data / "small" / name
        if "/" in name or name.startswith(".") or not name.endswith(".jpg") or not big.is_file():
            return None
        try:
            if to.is_file() and to.stat().st_mtime >= big.stat().st_mtime:
                return to
            with self.small_lock:
                if not to.is_file() or to.stat().st_mtime < big.stat().st_mtime:
                    to.parent.mkdir(exist_ok=True)
                    tmp = to.with_name(f".{threading.get_ident()}-{name}")
                    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(big), "-vf", "scale='min(560,iw)':-2:flags=area", "-q:v", "4", str(tmp)],
                                   check=True, timeout=20, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    os.replace(tmp, to)
            return to
        except (OSError, subprocess.SubprocessError):
            return big

    def watch_disk(self) -> None:
        """Say once when there is little space left, and again only after there was plenty."""
        free = shutil.disk_usage(self.data).free
        if free > 2 * DISK_LOW:
            self.disk_told = False
        elif free < DISK_LOW and not self.disk_told:
            self.disk_told = True
            self.record_event({"event": "disk_low", "free_mb": free >> 20, "alert": "battery"})
            self.alerts.send("disk", {"message": f"Only {free / 1e9:.1f} GB are left where Roost keeps its recordings. When it is full, new visits are lost.", "free_mb": free >> 20})

    def shrink_all(self) -> None:
        """Make the small copies that are missing, the latest first, without getting in anybody's way."""
        have = {p.name for p in (self.data / "small").glob("*.jpg")}
        for big in sorted((self.data / "snapshots").glob("*.jpg"), reverse=True)[:3000]:
            if big.name not in have and not big.name.startswith("."):
                self.small(big.name)
                time.sleep(0.2)

    def _frame_from_clip(self, clip: Path, still: Path) -> None:
        """A picture from about a third into the recording, when the visitor has arrived."""
        try:
            for at in ("4", "0"):
                subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-ss", at, "-i", str(clip),
                                "-frames:v", "1", "-q:v", "3", str(still)],
                               check=False, timeout=60, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                if still.is_file() and still.stat().st_size:
                    return
        except (OSError, subprocess.SubprocessError):
            pass

    def classify_visit(self, visit_id: int) -> dict | None:
        """Name the visitor. One at a time, because it keeps a small server busy for a second or two."""
        with self.classify_lock:
            return self._classify_visit(visit_id)

    def _classify_visit(self, visit_id: int) -> dict | None:
        visit = self.db.get(visit_id)
        if not visit:
            return None
        clip = self.data / str(visit.get("clip_path") or "-")
        result = None
        if clip.is_file():
            still = self.data / "snapshots" / (clip.stem + ".jpg")
            tmp = self.data / f"still-{int(visit_id)}.jpg"
            if self.birds.looks_at_recordings():
                result = self.birds.identify_recording(clip, tmp, self.db.regulars())
            if not visit.get("snapshot_path"):
                if not tmp.is_file():
                    self._frame_from_clip(clip, tmp)
                if tmp.is_file() and tmp.stat().st_size:
                    taken = clip.stat().st_mtime
                    os.utime(tmp, (taken, taken))
                    os.replace(tmp, still)
                    visit = self.db.attach_media(visit_id, snapshot_path=self._media_rel("snapshots", still.name)) or visit
                    self.small(still.name)
            tmp.unlink(missing_ok=True)
        if result is None:
            result = self.birds.identify(self._read_media(visit.get("snapshot_path")))
        sight = result.pop("sight", None)
        result = self.birds_api.apply_thresholds(result)
        if sight is not None:
            result = self.animals.recognize(sight, result)
            self.animals.keep(visit_id, sight)
        if visit.get("source") == "import" and self.importer.check and result.get("status") == "verified":
            result = {**result, "status": "identified"}  # somebody wants to see every label
        updated = self.db.set_identification(
            visit_id,
            species=result.get("species"),
            confidence=result.get("confidence"),
            detections=result.get("detections") or [],
            status=result.get("status") or "pending",
            backend=result.get("backend") or "pending",
            activity=result.get("activity"),
            no_bird=result.get("no_bird"),
            count=result.get("count"),
            also=result.get("also"),
            shot=result.get("shot"),
        )
        if updated and updated.get("species"):
            self.ha_notify("visit", updated)
            if visit_id not in self.told:
                self.told.append(visit_id)
                if is_animal(updated["species"]):
                    self.animal_seen(updated)
                    return updated
                if time.time() - float(updated["ts"]) > 6 * 3600:
                    return updated  # an old recording is no news
                worth = self.alerts.bird(updated)
                self.record_event({"event": "bird_seen", "visit_id": visit_id, "species": updated["species"],
                                   "also": [b["species"] for b in updated["also"]], "alert": "birds" if worth else None})
        else:
            self.ha_notify("state")
        return updated

    def animal_seen(self, visit: dict) -> None:
        if time.time() - float(visit["ts"]) > 6 * 3600:
            return
        did = self.animals.seen(visit)
        self.record_event({"event": "animal_seen", "visit_id": visit["id"], "species": visit["species"], "did": did, "alert": "birds"})
        self.alerts.send("squirrel", self.alerts._about(visit, f"{visit['species']} at the feeder!"))

    def learn(self) -> None:
        """Learn from what was confirmed before Roost could, then name what came in without a name. One at a time, with pauses."""
        if not self.birds.looks_at_recordings():
            return
        for visit_id in self.animals.to_study():
            clip = self.data / str((self.db.get(visit_id) or {}).get("clip_path") or "-")
            with self.classify_lock:
                sight = self.birds.sight(clip) if clip.is_file() else None
            self.animals.forget(visit_id) if sight is None else self.animals.keep(visit_id, sight)
            time.sleep(0.5)
        if self.importer.todo:
            return  # that names what it brings in
        with self.db.lock, self.db._connect() as conn:
            nameless = [r["id"] for r in conn.execute("""SELECT id FROM visits WHERE verified = 0 AND empty = 0 AND COALESCE(species, '') = '' AND COALESCE(backend, '') = ''
                                                         AND clip_path IS NOT NULL AND ts < ? ORDER BY ts DESC LIMIT 2000""", (time.time() - 600,))]
        for visit_id in nameless:
            self.classify_visit(visit_id)
            time.sleep(0.5)

    def study_company(self, visit_id: int) -> None:
        """Look for more birds in a visit from before Roost did that. Its name stays."""
        visit = self.db.get(visit_id)
        clip = self.data / str((visit or {}).get("clip_path") or "-")
        if not visit or not clip.is_file() or not self.birds.looks_at_recordings():
            return
        with self.classify_lock:
            result = self.birds.identify_recording(clip, None, self.db.regulars())
        if result.get("sight") is not None:
            self.animals.keep(visit_id, result["sight"])
        self.db.set_company(visit_id, result.get("count") or 1, result.get("also") or [], result.get("shot"))

    def playable(self, path: Path) -> bool:
        """Whether there is a picture in a recording, so that it was not cut off."""
        try:
            out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(path)],
                                 capture_output=True, timeout=60, stdin=subprocess.DEVNULL).stdout
        except (OSError, subprocess.SubprocessError):
            return True  # without ffprobe there is no telling
        return b"video" in out

    def queue_classify(self, visit_id: int) -> None:
        threading.Thread(target=self.classify_visit, args=(visit_id,), daemon=True).start()

    def note_visit(
        self,
        *,
        source: str,
        snapshot_name: str | None = None,
        clip_name: str | None = None,
        camera: str | None = None,
        classify: bool = True,
        at: float | None = None,
        quiet: bool = False,
    ) -> dict:
        camera = camera or self.unit.key
        window = float(self.cfg.get("bird_visit_window") or 120)
        snap_rel = self._media_rel("snapshots", snapshot_name) if snapshot_name else None
        clip_rel = self._media_rel("clips", clip_name) if clip_name else None
        recent = self.db.near(camera, at, 60) if at else self.db.recent_open(camera, window)
        created = False
        if recent and at and not ((snap_rel and recent.get("snapshot_path")) or (clip_rel and recent.get("clip_path"))):
            visit = self.db.attach_media(recent["id"], snapshot_path=snap_rel, clip_path=clip_rel)
        elif recent and not at and (
            (snap_rel and not recent.get("snapshot_path"))
            or (clip_rel and not recent.get("clip_path"))
            or (source == "event" and recent)
        ):
            visit = self.db.attach_media(recent["id"], snapshot_path=snap_rel, clip_path=clip_rel)
        else:
            visit = self.db.create_visit(
                camera=camera,
                snapshot_path=snap_rel,
                clip_path=clip_rel,
                source=source,
                status="pending",
                ts=at,
            )
            created = True
        if classify and visit and (visit.get("snapshot_path") or visit.get("clip_path")) and not (visit.get("verified") and visit.get("snapshot_path")):
            if created or snap_rel or clip_rel:
                self.queue_classify(visit["id"])
        if created and visit and not quiet:
            self.ha_notify("visit", visit)
            event = {"event": "bird_visit", "visit_id": visit.get("id"), "species": visit.get("species"), "source": source}
            if self.birds.looks_at_recordings():
                event["alert"] = None  # once it is clear who it was; see _classify_visit
            self.record_event(event)
        return visit

    def ha_notify(self, kind: str, payload: dict | None = None) -> None:
        """Tell the Home Assistant bridge about a change, off the request thread.

        kind is "event" (camera event), "visit" (bird visit logged/identified/
        confirmed) or "state" (settings/status changed). Failures are swallowed
        so disabled webhooks or MQTT never affect camera uploads.
        """
        ha = getattr(self, "ha", None)
        if ha is None:
            return

        def run() -> None:
            try:
                if kind == "event" and payload is not None:
                    ha.notify_event(payload)
                elif kind == "visit" and payload is not None:
                    ha.notify_visit(payload)
                ha.publish_mqtt_state()
            except Exception:
                pass

        threading.Thread(target=run, daemon=True, name="roost-ha-notify").start()

    def start_ha_commands(self) -> None:
        if not self.mqtt.enabled:
            return
        if self.ha_commands is not None and self.ha_commands.is_alive():
            return
        self.ha_commands = HaCommandListener(self)
        self.ha_commands.start()

    def apply_ha_mqtt_config(self) -> None:
        """Use MQTT settings explicitly saved from the web UI for publishing and commands."""
        saved = self.ha.ha_config()
        explicit = set(self.ha.explicit_config_keys())
        mqtt_keys = {"mqtt_host", "mqtt_port", "mqtt_user", "mqtt_password"}
        if not (explicit & mqtt_keys):
            return
        with self.mqtt.lock:
            if "mqtt_host" in explicit:
                self.cfg["mqtt_host"] = str(saved.get("mqtt_host") or "")
            if "mqtt_port" in explicit:
                try:
                    self.cfg["mqtt_port"] = int(saved.get("mqtt_port") or 1883)
                except (TypeError, ValueError):
                    self.cfg["mqtt_port"] = 1883
            if "mqtt_user" in explicit:
                self.cfg["mqtt_user"] = str(saved.get("mqtt_user") or "")
            if "mqtt_password" in explicit:
                self.cfg["mqtt_password"] = str(saved.get("mqtt_password") or "")
            sock, self.mqtt.sock = self.mqtt.sock, None
            self.mqtt.retry_at = 0.0
        if sock is not None:
            try:
                sock.close()
            except Exception:
                pass
        listener = self.ha_commands
        if listener is not None:
            listener.reconnect()
        if self.mqtt.enabled:
            self.start_ha_commands()
            try:
                self.ha.publish_discovery()
            except Exception:
                pass

    def start_shadow(self) -> None:
        if not self.cfg.get("shadow_mqtt_enabled"):
            return
        if not self.cfg.get("mqtt_host") or not self.cfg.get("shadow_mqtt_topic"):
            return
        self.shadow = ShadowListener(self)
        self.shadow.start()


    def ingest_shadow(self, topic: str, payload: bytes) -> dict | None:
        if not payload:
            return None
        if payload[:3] == b"\xff\xd8\xff" or payload[:8] == b"\x89PNG\r\n\x1a\n":
            suffix = ".jpg" if payload[:3] == b"\xff\xd8\xff" else ".png"
            name = self.store_media("snapshots", payload, suffix, prefix="shadow_")
            self.record_event({"event": "shadow_snapshot", "file": name, "topic": topic})
            return self.note_visit(source="shadow", snapshot_name=name)
        try:
            event = json.loads(payload.decode("utf-8"))
        except Exception:
            return None
        if not isinstance(event, dict):
            return None
        event.setdefault("event", "shadow")
        self.record_event(event)
        kind = str(event.get("event") or event.get("type") or "shadow")
        if kind in ("pir", "motion", "pir_wake", "bird", "visit", "snapshot"):
            return self.note_visit(source="shadow", camera=str(event.get("camera") or self.cfg.get("camera_name")))
        return None

    def store_upload(self, folder: str, body: bytes, at: float | None = None) -> dict:
        """Add a picture or recording to the library and to a visit."""
        unit = self.unit
        name = self.store_media(folder, body, ".jpg" if folder == "snapshots" else ".mp4", prefix=unit.prefix, at=at)
        kind = "snapshot" if folder == "snapshots" else "clip"
        self.record_event({"event": kind, "file": name})
        forward = None
        if unit.main:
            forward = self.unsub.forward({"event": kind, "file": name}, **({"clip_name": name} if kind == "clip" else {"snapshot": body}))
        visit = self.note_visit(source=kind, at=at, camera=unit.key, **{kind + "_name": name})
        return {"ok": True, "file": name, "unsubscribird": forward, "visit": visit}

    def store_media(self, folder: str, body: bytes, suffix: str, prefix: str = "", at: float | None = None) -> str:
        """Save an upload under a unique name and return that name.

        The file appears in one step, so nothing can list, serve or cache a partial upload.
        """
        root = self.data / folder
        stamp = int((at or time.time()) * 1000)
        while True:
            name = f"{prefix}{stamp}{suffix}"
            tmp = root / (name + PARTIAL_SUFFIX)
            stamp += 1
            try:
                fh = tmp.open("xb")  # exclusive, so it also reserves the name
            except FileExistsError:
                continue
            try:
                with fh:
                    taken = (root / name).exists()
                    if not taken:
                        fh.write(body)
                if taken:
                    tmp.unlink(missing_ok=True)
                    continue
                if at:
                    os.utime(tmp, (at, at))
                os.replace(tmp, root / name)
            except OSError:
                tmp.unlink(missing_ok=True)
                raise
            return name

    def latest_snapshot(self) -> Path | None:
        folder = self.data / "snapshots"
        try:
            stamp = folder.stat().st_mtime_ns
        except OSError:
            return None
        unit = self.unit
        cached = self._latest_snapshot.get(unit.id)
        # Adding a file changes the directory mtime. Ignore the cache while that mtime
        # is recent, because two quick uploads can share one timestamp tick.
        if cached and cached[0] == stamp and time.time() - stamp / 1e9 > 2:
            return cached[1]
        newest = max((f for f in _scan_files(folder) if unit.owns(f[0])), key=lambda item: item[1].st_mtime_ns, default=None)
        path = folder / newest[0] if newest else None
        self._latest_snapshot[unit.id] = (stamp, path)
        return path

    @staticmethod
    def _atomic_write(path: Path, text: str) -> None:
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)

    def save_settings(self) -> None:
        self._atomic_write(self.settings_path, json.dumps(self.settings, indent=2))

    def save_shares(self) -> None:
        self._atomic_write(self.shares_path, json.dumps(self.shares, indent=2))

    def update_settings(self, update: dict) -> dict:
        if not isinstance(update, dict):
            raise ValueError("settings must be an object")
        update = json.loads(json.dumps(update))
        unit = self.unit
        if not unit.main and "notifications" in update:  # one choice for all cameras
            self.here.unit = None
            try:
                self.update_settings({"notifications": update.pop("notifications")})
            finally:
                self.here.unit = unit
        with self.lock:
            notes = update.get("notifications")
            if isinstance(notes, dict):
                only_if_unset = notes.pop("onlyIfUnset", False)
                if not isinstance(only_if_unset, bool):
                    raise ValueError("notifications.onlyIfUnset must be a boolean")
                if "updatedAt" in notes:
                    raise ValueError("notifications.updatedAt is managed by the server")
                current = self.settings.get("notifications") or {}
                if only_if_unset is True and current.get("updatedAt") is not None:
                    # A one-time migration from another browser must not overwrite a saved choice.
                    update.pop("notifications")
                    notes = None
                if notes is not None:
                    notes["updatedAt"] = int(time.time())
            plan, power = update.get("sleep"), update.get("power")
            if isinstance(plan, dict) and "dormancyPlanSwitch" in plan and not (isinstance(power, dict) and "batterySaver" in power):
                # Home Assistant's schedule switch
                on, mode = plan["dormancyPlanSwitch"] in (True, 1, "1", "true", "on"), self.settings["power"].get("batterySaver")
                if on or mode == "schedule":
                    update["power"] = {**(power or {}), "batterySaver": "schedule" if on else "never"}
            self.settings = merge_settings(self.settings, update)
            self.save_settings()
            saved = json.loads(json.dumps(self.settings))
            # The saved values are the checked ones. Only what was in this update goes to the camera.
            self.camera.want({g: {k: saved[g][k] for k in v} for g, v in update.items() if isinstance(v, dict)})
        image = update.get("image")
        if isinstance(image, dict) and "whiteLight" in image:
            self.camera.press(f"light {saved['image']['whiteLight']}")
        if unit.main:
            self.publish_settings()
        self.ha_notify("state")
        return self.all_settings()

    def all_settings(self) -> dict:
        """This camera's settings, with the notifications that are the same for every camera."""
        out = json.loads(json.dumps(self.settings))
        out["notifications"] = json.loads(json.dumps(self.units.all[MAIN].settings["notifications"]))
        return out

    def publish_settings(self) -> None:
        if not self.mqtt.enabled:
            return
        base = self.base_topic()
        with self.lock:
            power = dict(self.settings["power"])
            sleep = dict(self.settings["sleep"])
        self.mqtt.publish(
            f"{base}/charge_auto_power_on",
            "ON" if power.get("chargeAutoPowerOnSwitch") else "OFF",
            retain=True,
        )
        self.mqtt.publish(
            f"{base}/charge_auto_power_on_capacity",
            str(power.get("chargeAutoPowerOnCapacity")),
            retain=True,
        )
        self.mqtt.publish(
            f"{base}/dormancy_plan",
            "ON" if sleep.get("dormancyPlanSwitch") else "OFF",
            retain=True,
        )

    def list_clips(self) -> list[dict]:
        files = sorted(_scan_files(self.data / "clips"), key=lambda item: item[1].st_mtime_ns, reverse=True)
        return [
            {"file": name, "bytes": st.st_size, "mtime": int(st.st_mtime), "url": f"/clips/{name}", "cam": m[1] if m else MAIN}
            for name, st in files for m in [re.match(r"(cam\d+)-", name)]
        ]

    def storage(self) -> dict:
        """Bytes held by snapshots and clips, and the room left on the disk they share."""
        used = {f: sum(st.st_size for _, st in _scan_files(self.data / f)) for f in ("snapshots", "clips")}
        try:
            disk = shutil.disk_usage(self.data)
            total, free = disk.total, disk.free
        except OSError:
            total = free = None
        return {**used, "total": total, "free": free}

    # ---- remote access -------------------------------------------------------
    # remote.json: {"enabled": bool, "url": "https://...", "password": "scrypt$..."}.
    # Remote access can only be on while sign-in is, so a tunnel never serves an open hub.

    def _load_remote(self) -> dict:
        try:
            saved = json.loads(self.remote_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as exc:
            # Fail closed: a password may have been set, so don't quietly open the hub.
            raise SystemExit(f"roost: remote.json is unreadable ({exc}). Fix it, or delete it to reset the password.")
        if not isinstance(saved, dict):
            raise SystemExit("roost: remote.json is damaged. Delete it to reset the password.")
        return saved

    def remote_info(self) -> dict:
        return {
            "enabled": self.remote.get("enabled") is True and self.auth_enabled(),
            "never_set": self.remote.get("enabled") is None,
            "url": str(self.remote.get("url") or ""),
            "auth": "config" if self.cfg.get("admin_token") else "password" if self.remote.get("password") else None,
            "device_token_set": bool(self.cfg.get("device_token")),
        }

    def update_remote(self, data: dict) -> None:
        """Apply {enabled, url, password, remove_password}; raises ValueError if it would be unsafe."""
        if not isinstance(data, dict):
            raise ValueError("remote settings must be an object")
        unknown = set(data) - {"enabled", "url", "password", "remove_password"}
        if unknown:
            raise ValueError("unknown remote setting: " + ", ".join(sorted(unknown)))
        with self._password_lock:
            new = dict(self.remote)
            if "url" in data:
                new["url"] = _remote_url(data["url"])
            if "enabled" in data:
                if not isinstance(data["enabled"], bool):
                    raise ValueError("enabled must be true or false")
                new["enabled"] = data["enabled"]
            if data.get("password") is not None:
                password = data["password"]
                if self.cfg.get("admin_token"):
                    raise ValueError("sign-in already uses admin_token from the server configuration")
                if not isinstance(password, str) or password != password.strip() or not 12 <= len(password) <= 200:
                    raise ValueError("the password must be 12 to 200 characters, with no spaces at the ends")
                new["password"] = _hash_password(password)
            if data.get("remove_password") is True:
                new.pop("password", None)
            if new.get("enabled"):
                if not new.get("url"):
                    raise ValueError("enter the https address your tunnel uses")
                if not (self.cfg.get("admin_token") or new.get("password")):
                    raise ValueError("remote access needs a password")
            tmp = self.remote_path.with_name("remote.json.tmp")
            tmp.unlink(missing_ok=True)
            with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as fh:
                json.dump(new, fh, indent=2)
            os.replace(tmp, self.remote_path)
            self.remote = new
            self._password_seen = ""

    def _admin_secret(self) -> str:
        """What proves an admin: the configured token, or the hash of the password set in the UI."""
        return str(self.cfg.get("admin_token") or self.remote.get("password") or "")

    def _is_admin_token(self, token: str) -> bool:
        configured = str(self.cfg.get("admin_token") or "")
        if configured:
            return _digest_eq(token, configured)
        stored = str(self.remote.get("password") or "")
        if not stored:
            return False
        seen = _keyed_hash(stored, token)
        if self._password_seen and hmac.compare_digest(seen, self._password_seen):
            return True  # scrypt is slow on purpose; integrations send the password every time
        with self._password_lock:
            if not _check_password(token, stored):
                return False
            self._password_seen = seen
        return True

    def too_many_failures(self, client: str) -> bool:
        with self.lock:
            recent = [t for t in self._failures.get(client, ()) if t > time.monotonic() - FAILURE_WINDOW]
            return len(recent) >= MAX_FAILURES

    def note_failure(self, client: str) -> None:
        now = time.monotonic()
        with self.lock:
            if len(self._failures) >= 1000:
                self._failures = {k: v for k, v in self._failures.items() if v[-1] > now - FAILURE_WINDOW}
            recent = [t for t in self._failures.get(client, ()) if t > now - FAILURE_WINDOW]
            self._failures[client] = (recent + [now])[-MAX_FAILURES:]

    def auth_enabled(self) -> bool:
        return bool(self._admin_secret())

    def role_for_token(self, token: str | None) -> str | None:
        if not self.auth_enabled():
            return "admin"
        if not token:
            return None
        share = self.share_for_token(token)
        if share:
            return share.get("role") or "viewer"
        return "admin" if self._is_admin_token(token) else None

    def share_for_token(self, token: str) -> dict | None:
        """The active share link this token belongs to, whether or not auth is enabled."""
        digest = _sha256(token)
        with self.lock:
            for share in self.shares:
                if _share_active(share) and hmac.compare_digest(str(share.get("token_hash", "")), digest):
                    return dict(share)
        return None

    # ---- browser sessions ----------------------------------------------------
    # <img> and <video> cannot send an Authorization header, so the web UI trades its
    # token for an HttpOnly cookie. sessions.json never holds a usable credential: it is
    # keyed by a hash of the cookie, and admin sessions store an HMAC of the admin token
    # keyed by the cookie, so changing the token signs every browser out.

    def _load_sessions(self) -> dict[str, dict]:
        try:
            loaded = json.loads(self.sessions_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        if not isinstance(loaded, dict):
            return {}
        return {k: v for k, v in loaded.items()
                if isinstance(v, dict) and isinstance(v.get("expires"), (int, float))}

    def _save_sessions(self) -> None:
        """Caller holds self.lock."""
        self._atomic_write(self.sessions_path, json.dumps(self.sessions, indent=2))

    def create_session(self, token: str) -> str | None:
        """Exchange a valid admin or share token for a new session id."""
        if not token:
            return None
        sid = secrets.token_urlsafe(32)
        now = int(time.time())
        record: dict = {"created": now, "expires": now + SESSION_SECONDS}
        if self._is_admin_token(token):
            record["admin"] = _keyed_hash(sid, self._admin_secret())
        else:
            share = self.share_for_token(token)
            if share is None:
                return None
            record["share_id"] = share.get("id")
        with self.lock:
            live = sorted(
                ((k, v) for k, v in self.sessions.items() if v["expires"] > now),
                key=lambda item: item[1]["expires"],
            )
            self.sessions = dict(live[-(MAX_SESSIONS - 1):])
            self.sessions[_sha256(sid)] = record
            self._save_sessions()
        return sid

    def role_for_session(self, sid: str | None) -> str | None:
        if not sid:
            return None
        with self.lock:
            record = self.sessions.get(_sha256(sid))
            if not record or record["expires"] <= time.time():
                return None
            share_id = record.get("share_id")
            if share_id:
                # Looked up every time, so revoking a share link also ends its sessions.
                for share in self.shares:
                    if share.get("id") == share_id and _share_active(share):
                        return share.get("role") or "viewer"
                return None
        admin = self._admin_secret()
        if admin and hmac.compare_digest(str(record.get("admin", "")), _keyed_hash(sid, admin)):
            return "admin"
        return None

    def end_session(self, sid: str | None) -> None:
        if not sid:
            return
        with self.lock:
            if self.sessions.pop(_sha256(sid), None) is not None:
                self._save_sessions()

    def create_share(self, name: str, role: str, expires_in: int | None) -> dict:
        if role not in ("viewer", "operator"):
            raise ValueError("role must be viewer or operator")
        token = secrets.token_urlsafe(24)
        record = {
            "id": secrets.token_hex(8),
            "name": name or role,
            "role": role,
            "token_hash": hashlib.sha256(token.encode("utf-8")).hexdigest(),
            "created": int(time.time()),
            "expires": int(time.time()) + int(expires_in) if expires_in else None,
            "revoked": False,
        }
        with self.lock:
            self.shares.append(record)
            self.save_shares()
        public = {k: v for k, v in record.items() if k != "token_hash"}
        public["token"] = token
        public["share_path"] = f"/share/{token}"
        return public

    def list_shares(self) -> list[dict]:
        with self.lock:
            return [{k: v for k, v in share.items() if k != "token_hash"} for share in self.shares]

    def revoke_share(self, share_id: str) -> bool:
        with self.lock:
            for share in self.shares:
                if share.get("id") == share_id:
                    share["revoked"] = True
                    self.save_shares()
                    return True
        return False


class ShadowListener(threading.Thread):
    """Optional read-only MQTT subscriber. It never publishes to the watched topic."""

    def __init__(self, state: "State"):
        super().__init__(daemon=True)
        self.state = state
        self.stop_flag = threading.Event()

    def run(self) -> None:
        while not self.stop_flag.is_set():
            try:
                self._session()
            except Exception:
                time.sleep(5)

    def _session(self) -> None:
        cfg = self.state.cfg
        sock = socket.create_connection((cfg["mqtt_host"], int(cfg["mqtt_port"])), timeout=10)
        sock.settimeout(30)
        client_id = mqtt_str("roost-shadow")
        flags = 0x02
        payload = client_id
        user = cfg.get("mqtt_user") or ""
        password = cfg.get("mqtt_password") or ""
        if user:
            flags |= 0x80
            payload += mqtt_str(user)
        if password:
            flags |= 0x40
            payload += mqtt_str(password)
        vh = mqtt_str("MQTT") + bytes([4, flags]) + struct.pack("!H", 60)
        body = vh + payload
        sock.sendall(bytes([0x10]) + mqtt_remaining_length(len(body)) + body)
        ack = sock.recv(4)
        if len(ack) < 4 or ack[0] != 0x20 or ack[3] != 0:
            sock.close()
            raise RuntimeError("shadow MQTT CONNACK failed")
        topic = str(cfg.get("shadow_mqtt_topic"))
        sub_body = struct.pack("!H", 1) + mqtt_str(topic) + bytes([0])
        sock.sendall(bytes([0x82]) + mqtt_remaining_length(len(sub_body)) + sub_body)
        buf = b""
        while not self.stop_flag.is_set():
            try:
                chunk = sock.recv(65536)
            except socket.timeout:
                sock.sendall(bytes([0xC0, 0x00]))
                continue
            if not chunk:
                break
            buf += chunk
            while True:
                packet, buf = _split_mqtt(buf)
                if packet is None:
                    break
                if packet[0] >> 4 == 3:
                    self._on_publish(packet)

    def _on_publish(self, packet: bytes) -> None:
        qos = (packet[0] >> 1) & 0x03
        idx = 1
        multiplier = 1
        length = 0
        while True:
            byte = packet[idx]
            idx += 1
            length += (byte & 127) * multiplier
            if not (byte & 128):
                break
            multiplier *= 128
        body = packet[idx:idx + length]
        tlen = struct.unpack("!H", body[:2])[0]
        topic = body[2:2 + tlen].decode("utf-8", "replace")
        pos = 2 + tlen
        if qos:
            pos += 2
        payload = body[pos:]
        self.state.ingest_shadow(topic, payload)


def _split_mqtt(buf: bytes):
    if len(buf) < 2:
        return None, buf
    multiplier = 1
    length = 0
    idx = 1
    while True:
        if idx >= len(buf):
            return None, buf
        byte = buf[idx]
        idx += 1
        length += (byte & 127) * multiplier
        if not (byte & 128):
            break
        multiplier *= 128
        if multiplier > 128 ** 3:
            return None, b""
    end = idx + length
    if len(buf) < end:
        return None, buf
    return buf[:end], buf[end:]


class HaCommandListener(threading.Thread):
    """Subscribes to the Home Assistant bridge command topics and applies commands.

    Listens on <prefix>/<camera>/command and <prefix>/<camera>/set/#.
    It only changes Roost's stored desired settings, like the HTTP command API.
    """

    def __init__(self, state: "State"):
        super().__init__(daemon=True, name="roost-ha-commands")
        self.state = state
        self.stop_flag = threading.Event()
        self.sock = None

    def reconnect(self) -> None:
        """Drop the current broker connection so the loop reconnects with the latest config."""
        sock = self.sock
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except Exception:
                pass
            try:
                sock.close()
            except Exception:
                pass

    def run(self) -> None:
        while not self.stop_flag.is_set():
            if self.state.cfg.get("mqtt_host"):
                try:
                    self._session()
                except Exception:
                    pass
            self.stop_flag.wait(5)

    def _session(self) -> None:
        cfg = self.state.cfg
        sock = socket.create_connection((cfg["mqtt_host"], int(cfg["mqtt_port"])), timeout=10)
        self.sock = sock
        try:
            sock.settimeout(30)
            flags = 0x02
            payload = mqtt_str("roost-ha-commands")
            user = cfg.get("mqtt_user") or ""
            password = cfg.get("mqtt_password") or ""
            if user:
                flags |= 0x80
                payload += mqtt_str(user)
            if password:
                flags |= 0x40
                payload += mqtt_str(password)
            body = mqtt_str("MQTT") + bytes([4, flags]) + struct.pack("!H", 60) + payload
            sock.sendall(bytes([0x10]) + mqtt_remaining_length(len(body)) + body)
            ack = sock.recv(4)
            if len(ack) < 4 or ack[0] != 0x20 or ack[3] != 0:
                raise RuntimeError("HA command MQTT CONNACK failed")
            topics = self.state.ha.command_topics()
            sub_body = struct.pack("!H", 1) + b"".join(mqtt_str(t) + bytes([0]) for t in topics)
            sock.sendall(bytes([0x82]) + mqtt_remaining_length(len(sub_body)) + sub_body)
            buf = b""
            while not self.stop_flag.is_set():
                try:
                    chunk = sock.recv(65536)
                except socket.timeout:
                    sock.sendall(bytes([0xC0, 0x00]))
                    continue
                if not chunk:
                    break
                buf += chunk
                while True:
                    packet, buf = _split_mqtt(buf)
                    if packet is None:
                        break
                    if packet[0] >> 4 == 3:
                        self._on_publish(packet)
        finally:
            self.sock = None
            try:
                sock.close()
            except Exception:
                pass

    def _on_publish(self, packet: bytes) -> None:
        qos = (packet[0] >> 1) & 0x03
        idx = 1
        multiplier = 1
        length = 0
        while True:
            byte = packet[idx]
            idx += 1
            length += (byte & 127) * multiplier
            if not (byte & 128):
                break
            multiplier *= 128
        body = packet[idx:idx + length]
        tlen = struct.unpack("!H", body[:2])[0]
        topic = body[2:2 + tlen].decode("utf-8", "replace")
        pos = 2 + tlen
        if qos:
            pos += 2
        payload = body[pos:]
        try:
            result = self.state.ha.handle_mqtt_command(topic, payload)
        except Exception:
            result = None
        if result is not None:
            self.state.ha_notify("state")


STATE: State | None = None


def _save_alerts(state: State, query: dict, data: dict) -> dict:
    state.alerts.save(data, write_json)
    return state.alerts.describe()


def _make_recap(state: State, query: dict, data: dict) -> dict:
    day = parse_day(data.get("date"))
    if not state.movies.pick(day, 1):
        raise ValueError("there are no recordings of birds from that day")
    state.movies.start(f"recap {day}", lambda: state.movies.make_recap(day))
    return state.movies.describe_recap(day)


def _import_card(state: State, query: dict, data: dict) -> dict:
    days = data.get("days")
    if days is not None and (type(days) is not int or not 1 <= days <= 3650):
        raise ValueError("days must be a number from 1 to 3650")
    return state.importer.start_card(state.unit, days, data.get("check", True) is True)


# (method, path) -> (who may, what answers it). See Handler._extras.
EXTRAS = {
    ("GET", "/api/alerts"): ("admin", lambda state, query, data: state.alerts.describe()),
    ("POST", "/api/alerts"): ("admin", _save_alerts),
    ("GET", "/api/recap"): ("viewer", lambda state, query, data: state.movies.describe_recap(parse_day(query.get("date")))),
    ("POST", "/api/recap"): ("operator", _make_recap),
    ("GET", "/api/timelapse"): ("viewer", lambda state, query, data: state.movies.describe_lapses()),
    ("POST", "/api/timelapse"): ("operator", lambda state, query, data: state.movies.lapse(str(data.get("id") or ""))),
    ("GET", "/api/power/raw"): ("admin", lambda state, query, data: state.camera.ask_about_power()),
    ("GET", "/api/updates"): ("admin", lambda state, query, data: state.updates.describe()),
    ("POST", "/api/updates"): ("admin", lambda state, query, data: state.updates.save(data)),
    ("POST", "/api/updates/check"): ("admin", lambda state, query, data: state.updates.ask()),
    ("POST", "/api/updates/install"): ("admin", lambda state, query, data: state.updates.install()),
    ("GET", "/api/animals"): ("viewer", lambda state, query, data: state.animals.describe()),
    ("POST", "/api/animals"): ("admin", lambda state, query, data: state.animals.save(data, write_json)),
    ("GET", "/api/known"): ("viewer", lambda state, query, data: state.known.describe(query.get("visit"))),
    ("GET", "/api/known/bird"): ("viewer", lambda state, query, data: state.known.describe_bird(query.get("id"))),
    ("POST", "/api/known"): ("operator", lambda state, query, data: state.known.create(data)),
    ("POST", "/api/known/spot"): ("operator", lambda state, query, data: state.known.spot(data)),
    ("POST", "/api/known/answer"): ("operator", lambda state, query, data: state.known.answer(data)),
    ("POST", "/api/known/change"): ("operator", lambda state, query, data: state.known.change(data)),
    ("POST", "/api/known/forget"): ("operator", lambda state, query, data: state.known.forget(data)),
    ("GET", "/api/garden"): ("viewer", lambda state, query, data: state.garden.describe()),
    ("GET", "/api/garden/places"): ("admin", lambda state, query, data: state.garden.find(query.get("q", ""))),
    ("POST", "/api/garden"): ("admin", lambda state, query, data: state.garden.save(data, write_json)),
    ("POST", "/api/garden/log"): ("operator", lambda state, query, data: state.garden.log(data, state.unit.key)),
    ("POST", "/api/garden/unlog"): ("operator", lambda state, query, data: state.garden.unlog(int(data.get("id") or 0))),
    ("GET", "/api/public-page"): ("admin", lambda state, query, data: state.public.describe()),
    ("POST", "/api/public-page"): ("admin", lambda state, query, data: state.public.save(data, write_json)),
    ("GET", "/api/power"): ("viewer", lambda state, query, data: state.power.describe(state.unit)),
    ("GET", "/api/import"): ("viewer", lambda state, query, data: state.importer.describe()),
    ("POST", "/api/import/card"): ("operator", _import_card),
    ("POST", "/api/import/stop"): ("operator", lambda state, query, data: state.importer.stop()),
    ("POST", "/api/alerts/test"): ("admin", lambda state, query, data: state.alerts.test(str(data.get("id") or ""))),
}


PARTIAL_SUFFIX = ".part"
MOTION_SHOWN = 60  # seconds "motion" stays on after the sensor saw something


def _digest_eq(a: str, b: str) -> bool:
    return hmac.compare_digest(str(a).encode("utf-8"), str(b).encode("utf-8"))


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _keyed_hash(key: str, text: str) -> str:
    return hmac.new(key.encode("utf-8"), text.encode("utf-8"), hashlib.sha256).hexdigest()


def _hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2 ** 14, r=8, p=1)
    return "scrypt$%s$%s" % (salt.hex(), digest.hex())


def _check_password(password: str, stored: str) -> bool:
    try:
        _, salt, digest = stored.split("$")
        found = hashlib.scrypt(password.encode("utf-8"), salt=bytes.fromhex(salt), n=2 ** 14, r=8, p=1)
        return hmac.compare_digest(found, bytes.fromhex(digest))
    except ValueError:
        return False


def _remote_url(value) -> str:
    """An https origin such as https://roost.example.com, or "" to clear it."""
    if not isinstance(value, str) or len(value) > 253:
        raise ValueError("the address is not valid")
    value = value.strip().rstrip("/")
    if not value:
        return ""
    if "://" not in value:
        value = "https://" + value
    parts = urlparse(value)
    if parts.scheme != "https":
        raise ValueError("the address must start with https://")
    if parts.path or parts.query or parts.fragment or not re.fullmatch(r"[A-Za-z0-9.-]+(:[0-9]{1,5})?", parts.netloc):
        raise ValueError("enter only the address, like https://roost.example.com")
    return "https://" + parts.netloc.lower()


def _share_active(share: dict) -> bool:
    if share.get("revoked"):
        return False
    return not share.get("expires") or int(share["expires"]) >= int(time.time())


def _scan_files(folder: Path) -> list[tuple[str, os.stat_result]]:
    """(name, stat) for each finished file in a folder, with one stat call per file."""
    found = []
    try:
        with os.scandir(folder) as entries:
            for entry in entries:
                try:
                    if entry.is_file() and not entry.name.endswith(PARTIAL_SUFFIX):
                        found.append((entry.name, entry.stat()))
                except OSError:
                    continue  # deleted while scanning
    except OSError:
        pass
    return found


def _parse_range(value: str, size: int) -> tuple[int, int] | str | None:
    """Parse a single byte range into inclusive (start, end).

    Returns None when the header should be ignored (malformed or multi-range) and
    "unsatisfiable" when the client needs a 416.
    """
    m = re.fullmatch(r"bytes=([0-9]{0,18})-([0-9]{0,18})", value.strip())
    if not m or not (m.group(1) or m.group(2)):
        return None
    if m.group(1):
        start = int(m.group(1))
        end = int(m.group(2)) if m.group(2) else size - 1
        if m.group(2) and end < start:
            return None
        end = min(end, size - 1)
    else:
        start = max(0, size - int(m.group(2)))
        end = size - 1
    return (start, end) if start < size else "unsatisfiable"


# name -> (mtime_ns, body, gzipped body, digest)
_ASSETS: dict[str, tuple[int, bytes, bytes, str]] = {}


def load_asset(name: str) -> tuple[bytes, bytes, str] | None:
    """Return (body, gzipped body, digest) for a UI file, re-reading it only when it changes."""
    path = STATIC_DIR / name
    try:
        if not path.is_file():
            return None
        stamp = path.stat().st_mtime_ns
        cached = _ASSETS.get(name)
        if cached is None or cached[0] != stamp:
            body = path.read_bytes()
            cached = (stamp, body, gzip.compress(body, 9, mtime=0), hashlib.sha256(body).hexdigest()[:16])
            _ASSETS[name] = cached
    except OSError:
        return None
    return cached[1:]


def index_page() -> bytes | None:
    """The app shell, with versioned asset URLs so CSS and JS can be cached for good."""
    page = load_asset("index.html")
    if page is None:
        return None
    body = page[0]
    for name in ("app.css", "app.js"):
        asset = load_asset(name)
        if asset:
            body = body.replace(f"/static/{name}\"".encode(), f"/static/{name}?v={asset[2]}\"".encode())
    return body


def _viewer_name(value) -> str:
    return value if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{4,40}", value) else "somebody"


class Handler(BaseHTTPRequestHandler):
    server_version = "Roost/1.0"

    def log_message(self, fmt, *args):
        return

    def _start(self, code: int, headers: dict) -> None:
        """Send the status line and headers. A list value repeats the header."""
        self.send_response(code)
        self.send_header("X-Content-Type-Options", "nosniff")
        # Share links carry their token in the URL; keep it out of Referer headers.
        self.send_header("Referrer-Policy", "same-origin")
        for key, value in headers.items():
            for item in value if isinstance(value, list) else [value]:
                self.send_header(key, item)
        self.end_headers()

    def _accepts_gzip(self) -> bool:
        for part in (self.headers.get("Accept-Encoding") or "").lower().split(","):
            name, _, params = part.partition(";")
            if name.strip() == "gzip":
                return not re.fullmatch(r"\s*q=0(\.0*)?\s*", params)
        return False

    def _etag_matches(self, etag: str) -> bool:
        sent = self.headers.get("If-None-Match")
        if not sent:
            return False
        if sent.strip() == "*":
            return True
        # Weak comparison, as required for If-None-Match.
        return etag.replace("W/", "", 1) in [t.strip().replace("W/", "", 1) for t in sent.split(",")]

    def _send(self, code: int, body: bytes, content_type: str, headers: dict | None = None,
              gzipped: bytes | None = None) -> None:
        out = {"Content-Type": content_type, "Cache-Control": CACHE_NEVER}
        out.update(headers or {})
        if "ETag" in out and code == 200 and self._etag_matches(out["ETag"]):
            code, body, gzipped = 304, b"", None
        kind = content_type.split(";", 1)[0]
        if kind.startswith("text/") or kind in GZIP_TYPES:
            out["Vary"] = "Accept-Encoding"
            if len(body) >= GZIP_MIN_BYTES and self._accepts_gzip():
                body = gzipped if gzipped is not None else gzip.compress(body, 5, mtime=0)
                out["Content-Encoding"] = "gzip"
        if code != 304:
            out["Content-Length"] = str(len(body))
        try:
            self._start(code, out)
            if self.command != "HEAD":
                self.wfile.write(body)
        except ConnectionError:
            self.close_connection = True  # the client left before the response finished

    def _send_file(self, path: Path, cache: str) -> None:
        """Stream a file from disk with ETag and single byte-range support."""
        try:
            fh = path.open("rb")
        except OSError:
            self._json(404, {"error": "not found"})
            return
        with fh:
            st = os.fstat(fh.fileno())
            size = st.st_size
            etag = f'"{st.st_mtime_ns:x}-{size:x}"'
            headers = {
                "Content-Type": CONTENT_TYPES.get(path.suffix.lower(), "application/octet-stream"),
                "Cache-Control": cache,
                "ETag": etag,
                "Accept-Ranges": "bytes",
            }
            code, start, end = 200, 0, size - 1
            if self._etag_matches(etag):
                code = 304
            elif self.headers.get("Range") and self.headers.get("If-Range", etag) == etag:
                wanted = _parse_range(self.headers["Range"], size)
                if wanted == "unsatisfiable":
                    self._send(416, b"", headers["Content-Type"], {"Content-Range": f"bytes */{size}"})
                    return
                if wanted is not None:
                    code = 206
                    start, end = wanted
                    headers["Content-Range"] = f"bytes {start}-{end}/{size}"
            length = end - start + 1
            if code != 304:
                headers["Content-Length"] = str(length)
            try:
                self._start(code, headers)
                if self.command != "HEAD" and code != 304 and length > 0:
                    self.connection.sendfile(fh, start, length)
            except ConnectionError:
                self.close_connection = True  # normal when a player seeks or the tab closes

    def _send_media(self, folder: str, name: str, cache: str = CACHE_MEDIA) -> None:
        """Serve one file that sits directly inside a data folder."""
        assert STATE is not None
        root = (STATE.data / folder).resolve()
        target = (root / name).resolve()
        if not name or target.parent != root or name.endswith(PARTIAL_SUFFIX) or not target.is_file():
            self._json(404, {"error": "not found"})
            return
        self._send_file(target, cache)

    def _json(self, code: int, obj, headers: dict | None = None) -> None:
        self._send(code, json.dumps(obj).encode("utf-8"), "application/json", headers)

    def _read_body(self, limit: int = 32 * 1024 * 1024) -> bytes:
        n = int(self.headers.get("Content-Length") or 0)
        if n < 0:
            raise ValueError("bad content length")
        if n > limit:
            raise ValueError("body too large")
        return self.rfile.read(n) if n else b""

    def _explicit_token(self) -> str | None:
        """A token the caller sent on purpose, as opposed to a cookie the browser attached."""
        auth = self.headers.get("Authorization") or ""
        if auth.lower().startswith("bearer "):
            return auth.split(" ", 1)[1].strip()
        query = parse_qs(urlparse(self.path).query)
        return query["token"][0] if query.get("token") else None

    def _cookie(self, name: str) -> str | None:
        for part in (self.headers.get("Cookie") or "").split(";"):
            key, sep, value = part.partition("=")
            if sep and key.strip() == name:
                return value.strip()
        return None

    def _token(self) -> str | None:
        return self._explicit_token() or self._cookie(SHARE_COOKIE)

    def _tunnelled(self) -> bool:
        """Whether this request came in through the tunnel. Cloudflare always adds Cf-* headers
        and a visitor cannot remove them; other tunnels are recognised by the address used."""
        assert STATE is not None
        if self.headers.get("Cf-Ray") or self.headers.get("Cf-Connecting-Ip"):
            return True
        host = urlparse(str(STATE.remote.get("url") or "")).netloc
        return bool(host) and (self.headers.get("Host") or "").lower() == host

    def _client(self) -> str:
        return (self._tunnelled() and self.headers.get("Cf-Connecting-Ip")) or self.client_address[0]

    def _remote_blocked(self) -> bool:
        """Refuse tunnel traffic when remote access is off or nothing would ask for a password."""
        assert STATE is not None
        if not self._tunnelled() or (STATE.auth_enabled() and STATE.remote.get("enabled") is not False):
            return False
        self._json(403, {"error": "Remote access to this Roost is off. Turn it on under User > Remote Access from your home network."})
        return True

    def _same_origin(self) -> bool:
        """Whether a cookie may authorize this request.

        SameSite ignores ports, so another web app on the same host still counts as
        same-site. Browsers send Origin with every write, which settles it.
        """
        assert STATE is not None
        origin = self.headers.get("Origin")
        if not origin:
            return True
        ours = {self.headers.get("Host"), self.headers.get("X-Forwarded-Host"),
                urlparse(str(STATE.remote.get("url") or "")).netloc if STATE.remote.get("enabled") else "",
                urlparse(str(STATE.cfg.get("public_base_url") or "")).netloc,
                urlparse(str(STATE.ha.ha_config().get("public_base_url") or "")).netloc}
        return urlparse(origin).netloc.lower() in {host.lower() for host in ours if host}

    def _cookie_role(self) -> str | None:
        assert STATE is not None
        return (STATE.role_for_session(self._cookie(SESSION_COOKIE))
                or STATE.role_for_token(self._cookie(SHARE_COOKIE)))

    def _role(self) -> str | None:
        assert STATE is not None
        if not STATE.auth_enabled():
            # Everyone on the LAN is an admin here, so another web site open in a LAN
            # browser would be too. Checked before the token, which means nothing yet.
            return "admin" if self.command in ("GET", "HEAD") or self._same_origin() else None
        token = self._explicit_token()
        if token:
            if not self._tunnelled():
                return STATE.role_for_token(token)
            if STATE.too_many_failures(self._client()):
                return None
            role = STATE.role_for_token(token)
            if role is None:
                STATE.note_failure(self._client())
            return role
        if self.command not in ("GET", "HEAD") and not self._same_origin():
            return None
        return self._cookie_role()

    def _session_info(self) -> dict:
        assert STATE is not None
        role = self._role()
        return {
            "auth_enabled": STATE.auth_enabled(),
            "authenticated": role is not None,
            "role": role,
            # True only when the cookie itself came back, so the UI knows it can drop the token.
            "session": STATE.role_for_session(self._cookie(SESSION_COOKIE)) is not None,
        }

    def _login(self, body: bytes) -> None:
        assert STATE is not None
        try:
            data = json.loads(body.decode("utf-8") or "{}")
        except ValueError:
            self._json(400, {"error": "invalid json"})
            return
        token = data.get("token") if isinstance(data, dict) else None
        token = token.strip() if isinstance(token, str) else self._explicit_token()
        if not STATE.auth_enabled():
            self._json(200, {"ok": True, **self._session_info()})
            return
        if STATE.too_many_failures(self._client()):
            self._json(429, {"error": "Too many wrong passwords. Wait 10 minutes and try again."},
                       {"Retry-After": str(FAILURE_WINDOW)})
            return
        sid = STATE.create_session(token or "")
        if sid is None:
            STATE.note_failure(self._client())
            self._json(401, {"error": "invalid token"})
            return
        STATE.end_session(self._cookie(SESSION_COOKIE))
        self._json(200, {
            "ok": True, "auth_enabled": True, "authenticated": True, "role": STATE.role_for_session(sid),
            "expires_in": SESSION_SECONDS,
        }, {"Set-Cookie": self._set_cookie(SESSION_COOKIE, sid, SESSION_SECONDS)})

    def _logout(self) -> None:
        assert STATE is not None
        STATE.end_session(self._cookie(SESSION_COOKIE))
        # Clear the share-link cookie too, or the browser would stay signed in as a viewer.
        self._json(200, {"ok": True}, {"Set-Cookie": [
            self._set_cookie(SESSION_COOKIE, "", 0),
            self._set_cookie(SHARE_COOKIE, "", 0),
        ]})

    def _set_cookie(self, name: str, value: str, max_age: int) -> str:
        secure = "; Secure" if (self.headers.get("X-Forwarded-Proto") or "").lower() == "https" else ""
        return f"{name}={value}; Path=/; Max-Age={max_age}; HttpOnly; SameSite=Strict{secure}"

    def _require(self, minimum: str) -> str | None:
        role = self._role()
        order = {"viewer": 1, "operator": 2, "admin": 3}
        if role is None:
            if not self._same_origin() and (
                not STATE.auth_enabled() or (self._cookie_role() and not self._explicit_token())
            ):
                self._cross_origin()
            else:
                self._json(401, {"error": "authentication required"})
            return None
        if order.get(role, 0) < order[minimum]:
            self._json(403, {"error": "insufficient role", "role": role})
            return None
        return role

    def _cross_origin(self) -> None:
        self._json(403, {"error": "cross-origin request blocked; set public_base_url if Roost is behind a proxy"})

    def _device_ok(self) -> bool:
        assert STATE is not None
        expected = str(STATE.cfg.get("device_token") or "")
        if not expected:
            if self._tunnelled() and self._role() not in ("operator", "admin"):
                self._json(401, {"error": "uploads through the tunnel need device_token or a signed-in operator"})
                return False
            # Cameras and scripts send no Origin, so only browsers on other sites are refused.
            if self._same_origin():
                return True
            self._cross_origin()
            return False
        candidates = [self._token() or "", self.headers.get("X-Device-Token") or ""]
        for token in candidates:
            if token and _digest_eq(token, expected):
                return True
        if STATE.auth_enabled() and (
            self._role() == "admin" or any(STATE.role_for_token(t) == "admin" for t in candidates if t)
        ):
            return True
        self._json(401, {"error": "device token required"})
        return False

    def _camera_call(self, path: str) -> None:
        """A request from the camera itself. See camera.py for the signatures."""
        assert STATE is not None
        cam = STATE.camera  # with several cameras, the key it signs with says which one it is
        for unit in list(STATE.units.all.values()):
            if unit.link.signed_by(path, self.headers):
                STATE.here.unit, cam = unit, unit.link

        def answer(code: int, body: bytes, nonce: str) -> None:
            self._send(code, body, "application/octet-stream", {"X-Roost-Sign": cam.answer_sign(nonce, code, body)})
        try:
            nonce = cam.check(path, self.headers)
        except WrongClock as exc:
            answer(409, f"time={int(time.time())}\n".encode(), exc.args[0])
            return
        except BadSignature:
            self._json(401, {"error": "this is not the camera Roost is paired with"})
            return
        try:
            body = self._read_body()
        except ValueError:
            answer(413, b"too large\n", nonce)
            return
        if not hmac.compare_digest(hashlib.sha256(body).hexdigest(), self.headers.get("X-Roost-Body") or ""):
            self._json(401, {"error": "the request was changed on the way"})
            return
        cam.touch()  # recordings and video are signs of life too
        what = path[len("/api/camera/"):]
        if what == "poll":
            try:
                info = json.loads(body.decode("utf-8"))
            except ValueError:
                info = None
            if not isinstance(info, dict):
                answer(400, b"bad report\n", nonce)
                return
            STATE.camera_called(cam.called(info, self._tunnelled(), bool(self.headers.get("Cf-Ray"))))
            answer(200, cam.orders(STATE.live.asked()), nonce)
        elif what == "part":
            part = cam.part(body)
            answer(404 if part is None else 200, part or b"", nonce)
        elif re.fullmatch(r"clip(/[A-Za-z0-9+._-]{1,80})?", what):
            if body[4:8] != b"ftyp":
                answer(400, b"not a recording\n", nonce)
                return
            STATE.card_recording(STATE.unit, body, what[5:])
            answer(200, b"ok\n", nonce)
        elif re.fullmatch(r"card/[0-9a-f]{8}/(\d{1,6}|no)", what):
            _, uid, page = what.split("/")
            answer(200 if STATE.unit.card.answer(uid, page, body) else 404, b"ok\n", nonce)
        elif re.fullmatch(r"live/[0-9a-f]{8}/\d{1,9}", what):
            _, session, number = what.split("/")
            ok = STATE.live.relay.feed(session, int(number), body)
            speech = STATE.live.spoken() if ok else b""
            answer(200 if ok else 404, (f"live={int(ok and STATE.live.asked())}\n" + "poll=1\n" * cam.urgent()
                                        + (f"talk={base64.b64encode(speech).decode()}\n" if speech else "")).encode(), nonce)
        else:
            answer(404, b"", nonce)

    def _live_pieces(self) -> None:
        """MP4 pieces for the page's player: everything after the ones it has, waiting a little for new ones."""
        assert STATE is not None
        if self._require("viewer") is None:
            return
        query = parse_qs(urlparse(self.path).query)
        live = STATE.live
        name = _viewer_name(query.get("id", [""])[0])
        if live.url() != CAMERA or live.watched():  # it takes Connect to start the camera
            live.connect(name)
        try:
            number = int(query.get("after", ["-1"])[0])
        except ValueError:
            number = -1
        body, following = live.pieces.after(query.get("stream", [""])[0], number, 4)
        self._send(200 if body else 204, body, "video/mp4",
                   {"X-Live-Stream": live.pieces.stream, "X-Live-Next": str(following), "X-Live-Codecs": live.pieces.codecs})

    def _live_post(self, what: str, body: bytes) -> None:
        assert STATE is not None
        live = STATE.live
        if what == "talk":
            if self._require("operator") is None:
                return
            if len(body) > 16000 or not live.say(body):
                self._json(409, {"error": "connect to the live video first"})
                return
            self._json(200, {"ok": True})
            return
        if self._require("viewer") is None:
            return
        try:
            name = _viewer_name(json.loads(body.decode("utf-8") or "{}").get("id"))
        except (ValueError, AttributeError):
            self._json(400, {"error": "invalid json"})
            return
        if what == "connect":
            if not live.enabled():
                self._json(409, {"error": "live video is switched off in Camera Settings"})
                return
            live.connect(name)
        else:
            for viewer in (name, "hls:" + self._client(), "still:" + self._client()):
                live.disconnect(viewer)
        self._json(200, {"ok": True, "live": live.state, "error": live.error, "sleep": STATE.camera.sleep_state()})

    def _public(self, token: str, what: str | None) -> None:
        """The page with the day's birds. The only thing here that asks for no password."""
        assert STATE is not None
        page = STATE.public
        if not page.allowed(token):
            self._json(404, {"error": "not found"})
            return
        if what is None:
            self._send(200, page.page(), "text/html; charset=utf-8", {"Cache-Control": "public, max-age=60", "X-Robots-Tag": "noindex, nofollow", "Referrer-Policy": "no-referrer",
                                                                      "Content-Security-Policy": "default-src 'none'; img-src 'self'; media-src 'self'; style-src 'unsafe-inline'"})
            return
        path = page.film() if what == "recap.mp4" else page.picture(int(what[:-4]))
        if path is None:
            self._json(404, {"error": "not found"})
            return
        self._send_file(path, CACHE_REVALIDATE if what == "recap.mp4" else CACHE_MEDIA)

    def _import_file(self) -> None:
        """A recording or picture from somebody's computer. It is written to disk as it comes in."""
        assert STATE is not None
        self.close_connection = True  # when it is refused halfway, the rest of it must not be taken for a request
        if self._require("operator") is None:
            return
        q = {k: v[-1] for k, v in parse_qs(urlparse(self.path).query).items()}
        try:
            length = int(self.headers.get("Content-Length") or 0)
            self._json(200, STATE.importer.upload(STATE.unit, q.get("name") or "", when(q.get("modified")), self.rfile, length, q.get("check") != "0"))
        except ValueError as exc:
            self._json(400, {"error": str(exc)})

    def _extras(self, method: str, path: str, body: bytes) -> bool:
        """Smaller parts of Roost with an address of their own. Returns whether it was one of them."""
        assert STATE is not None
        entry = EXTRAS.get((method, path))
        if entry is None:
            return False
        role, answer = entry
        if self._require(role) is None:
            return True
        try:
            data = json.loads(body.decode("utf-8") or "{}") if body else {}
            if not isinstance(data, dict):
                raise ValueError("an object is expected")
            query = {k: v[-1] for k, v in parse_qs(urlparse(self.path).query).items()}
            self._json(200, answer(STATE, query, data))
        except LookupError as exc:
            self._json(404, {"error": str(exc.args[0]) if exc.args else "not found"})
        except ValueError as exc:
            self._json(400, {"error": "invalid json" if isinstance(exc, json.JSONDecodeError) else str(exc)})
        return True

    def _camera_admin(self, method: str, path: str) -> None:
        """The camera page in Roost: connection, SD card files, restart and updates."""
        assert STATE is not None
        cam = STATE.camera
        if self._require("admin") is None:
            return
        what = path[len("/api/camera"):].strip("/")
        try:
            if method == "GET" and what == "":
                pass
            elif method == "GET" and what == "wake-log":
                self._json(200, {"now": round(time.time(), 1), "log": list(wake.LOG)})
                return
            elif method == "GET" and what == "card.zip":
                self._send(200, cam.card_zip(STATE.unit.key), "application/zip",
                           {"Content-Disposition": f'attachment; filename="roost-sd-card{"" if STATE.unit.main else "-" + STATE.unit.id}.zip"'})
                return
            elif method != "POST":
                self._json(404, {"error": "not found"})
                return
            else:
                data = json.loads(self._read_body().decode("utf-8") or "{}")
                if what == "card.zip":  # with a Wi-Fi for the camera, which is not kept here
                    self._send(200, cam.card_zip(STATE.unit.key, cam.clean_wifi(data.get("wifi_name"), data.get("wifi_password"))), "application/zip")
                    return
                if what == "setup":
                    cam.setup(data)
                    if not STATE.live.url():
                        STATE.live.update({"url": CAMERA, "enabled": True})
                elif what == "restart":
                    cam.restart()
                elif what == "update":
                    cam.update_agent()
                elif what == "cancel":
                    cam.cancel_update()
                elif what == "probe":
                    cam.probing = time.time() + 120
                elif what == "retry-sleep":
                    cam.retry_sleep()
                else:
                    self._json(404, {"error": "not found"})
                    return
        except (ValueError, zipfile.BadZipFile) as exc:
            self._json(400, {"error": "invalid json" if isinstance(exc, json.JSONDecodeError) else str(exc)})
            return
        self._json(200, {"ok": True, **cam.describe()})

    def _begin(self) -> bool:
        """Before every request: which camera it is about (?cam=), and whether it may come in at all."""
        assert STATE is not None
        STATE.here.unit = None  # connections are kept open, and with them this thread
        if self._remote_blocked():
            return False
        url = urlparse(self.path)
        cam = parse_qs(url.query).get("cam", [""])[0]
        if url.path.startswith("/hls/~"):  # a playlist's pieces are found next to it
            cam, _, rest = url.path[len("/hls/~"):].partition("/")
            self.path = f"/hls/{rest}?cam={cam}"
        if cam and cam != MAIN:
            unit = STATE.units.all.get(cam)
            if unit is None:
                self._json(404, {"error": "no such camera"})
                return False
            STATE.here.unit = unit
        return True

    def _cameras(self, method: str, path: str, body: bytes) -> None:
        """The list of cameras: look, add, rename, remove."""
        assert STATE is not None
        if self._require("viewer" if method == "GET" else "admin") is None:
            return
        uid = path[len("/api/cameras"):].strip("/")
        new = None
        try:
            if method != "GET":
                data = json.loads(body.decode("utf-8") or "{}") if body else {}
                if not isinstance(data, dict):
                    raise ValueError("send an object")
                if uid and uid not in STATE.units.all:
                    raise LookupError("no such camera")
                if method == "POST" and not uid:
                    new = STATE.units.add(data.get("name"))
                    first = STATE.units.all[MAIN].link.saved  # it will find Roost where the first one does
                    if first.get("home") or first.get("url"):
                        new.link.setup({"home": first.get("home") or "", "url": first.get("url") or "", "install": first.get("install") or "yes"})
                elif method in ("POST", "PATCH", "PUT") and uid:
                    emblem = STATE.units.clean_emblem(data["emblem"]) if "emblem" in data else None
                    if "name" in data or emblem is None:
                        STATE.units.rename(uid, data.get("name"))
                    if emblem:
                        STATE.units.set_emblem(uid, emblem)
                elif method == "DELETE" and uid:
                    STATE.units.remove(uid)
                else:
                    raise LookupError("not found")
        except LookupError as exc:
            self._json(404, {"error": str(exc.args[0])})
            return
        except ValueError as exc:
            self._json(400, {"error": "invalid json" if isinstance(exc, json.JSONDecodeError) else str(exc)})
            return
        self._json(200, {"ok": True, "cameras": STATE.units.list(), **({"id": new.id} if new else {})})

    def _card(self, method: str, path: str, body: bytes) -> None:
        """What is on the camera's SD card."""
        assert STATE is not None
        card, what = STATE.unit.card, path[len("/api/card"):].strip("/")
        if self._require("viewer" if method in ("GET", "HEAD") else "operator") is None:
            return
        try:
            if method in ("GET", "HEAD") and not what:
                self._json(200, card.describe())
            elif method in ("GET", "HEAD") and what == "file":
                name = parse_qs(urlparse(self.path).query).get("path", [""])[0]
                if name not in card.files or not card.cached(name).is_file():
                    raise LookupError("fetch it from the camera first")
                self._send_file(card.cached(name), CACHE_MEDIA)
            elif method == "POST" and what in ("refresh", "fetch", "save"):
                data = json.loads(body.decode("utf-8") or "{}")
                name = str(data.get("path") or "") if isinstance(data, dict) else ""
                if what != "save":
                    if not (STATE.camera.online() or STATE.camera.asleep()) and not (what == "fetch" and card.cached(name).is_file()):
                        raise ValueError("the camera is not connected right now")
                    if what == "refresh":
                        card.refresh()
                    self._json(200, {"ok": True, **(card.fetch(name, data.get("small") is True) if what == "fetch" else {"reading": True})})
                    return
                if name not in card.files or not card.cached(name).is_file():
                    raise LookupError("fetch it from the camera first")
                known = next((f for f in card.describe()["files"] if f["path"] == name and f.get("clip")), None)
                picture = name.lower().endswith(".jpg")
                self._json(200, {"ok": True, "file": known["clip"]} if known else
                           STATE.store_upload("snapshots" if picture else "clips", card.cached(name).read_bytes(), at=recorded_at(name.rsplit("/", 1)[-1])))
            else:
                self._json(404, {"error": "not found"})
        except LookupError as exc:
            self._json(404, {"error": str(exc.args[0])})
        except ValueError as exc:
            self._json(400, {"error": "invalid json" if isinstance(exc, json.JSONDecodeError) else str(exc)})

    def _route_modules(self, method: str) -> bool:
        """Dispatch /api/birds/* to BirdsRouter and /api/ha/* + /snapshot/latest.jpg to HomeAssistantBridge."""
        assert STATE is not None
        path = urlparse(self.path).path
        if path == "/api/birds" or path.startswith("/api/birds/"):
            if self._require(birds_required_role(method, path)) is None:
                return True
            body = b""
            if method in ("POST", "PUT", "PATCH"):
                try:
                    body = self._read_body()
                except ValueError as exc:
                    self._json(413, {"error": str(exc)})
                    return True
            resp = STATE.birds_api.handle(method, path, urlparse(self.path).query, body,
                                          self.headers.get("Content-Type") or "")
            self._send(resp.status, resp.body, resp.content_type, resp.headers)
            if method in ("POST", "PUT", "PATCH") and 200 <= resp[0] < 300 and path != "/api/birds/identify":
                visit = None
                try:
                    data = json.loads(resp[2].decode("utf-8"))
                    visit = data.get("visit") if isinstance(data, dict) else None
                except Exception:
                    visit = None
                if isinstance(visit, dict) and (visit.get("verified") or "/confirm" in path):
                    STATE.ha_notify("visit", visit)
                else:
                    STATE.ha_notify("state")
            return True
        norm = path.rstrip("/") if len(path) > 1 else path
        if norm.startswith("/api/ha") or norm == "/snapshot/latest.jpg":
            if method in ("GET", "HEAD"):
                needed = "viewer"
            elif norm in ("/api/ha/config", "/api/ha/test-webhook"):
                needed = "admin"  # webhook/MQTT targets and secrets
            else:
                needed = "operator"
            if self._require(needed) is None:
                return True
            body = b""
            if method in ("POST", "PUT", "PATCH"):
                try:
                    body = self._read_body()
                except ValueError as exc:
                    self._json(413, {"error": str(exc)})
                    return True
            code, ctype, payload = STATE.ha.handle(method, path, body, self.headers)
            self._send(code, payload, ctype)
            if method in ("POST", "PUT", "PATCH") and code < 400 and norm == "/api/ha/command":
                STATE.ha_notify("state")
            return True
        return False

    def do_HEAD(self):
        if not self._begin():
            return
        if self._route_modules("HEAD"):
            return
        self.do_GET()

    def do_GET(self):
        assert STATE is not None
        if not self._begin():
            return
        path = urlparse(self.path).path
        if self._route_modules("GET"):
            return
        if path == "/api/version":
            if self._require("viewer") is None:
                return
            self._json(200, {"name": "Roost", "version": SERVER_VERSION})
            return
        if path == "/healthz":
            self._json(200, {"ok": True, "name": "Roost"})
            return
        if path == "/api/auth/session":
            self._json(200, self._session_info())
            return
        if path.startswith("/share/"):
            token = path[len("/share/"):]
            share = STATE.share_for_token(token)
            if share:
                role = share.get("role") or "viewer"
            else:
                # The admin token also opens this page, but only when auth is on.
                role = STATE.role_for_token(token) if STATE.auth_enabled() else None
            if role is None:
                self._json(403, {"error": "invalid or expired share"})
                return
            self._send(200, share_html(STATE, token, role).encode("utf-8"), "text/html; charset=utf-8",
                       {"Set-Cookie": f"{SHARE_COOKIE}={token}; Path=/; HttpOnly; SameSite=Lax"})
            return
        m = re.fullmatch(r"/p/([A-Za-z0-9_-]{10,64})(?:/(\d{1,12}\.jpg|recap\.mp4))?", path)
        if m:
            self._public(m[1], m[2])
            return
        if path in ("/", "/dashboard"):
            body = index_page()
            if body is not None:
                # The app shell holds no data; every API call it makes is still authorized.
                etag = f'W/"{hashlib.sha256(body).hexdigest()[:16]}"'
                self._send(200, body, "text/html; charset=utf-8",
                           {"Cache-Control": CACHE_REVALIDATE, "ETag": etag})
                return
            # The fallback dashboard shows camera status and events, so it needs auth.
            if self._require("viewer") is None:
                return
            self._send(200, dashboard_html(STATE).encode("utf-8"), "text/html; charset=utf-8")
            return
        if ota.ota_path(path):
            ota.handle(self, STATE.ota, "GET", path)
            return
        if path == "/api/camera" or path.startswith("/api/camera/"):
            self._camera_admin("GET", path)
            return
        if path == wake.PATH:
            links = [u.link.wake for u in list(STATE.units.all.values()) if u.link.paired()]
            if links:
                wake.serve(self, links)
            else:
                self._json(404, {"error": "not found"})
            return
        if self._extras("GET", path, b""):
            return
        if path == "/api/cameras":
            self._cameras("GET", path, b"")
            return
        if path == "/api/card" or path.startswith("/api/card/"):
            self._card("GET", path, b"")
            return
        if path == "/live/pieces":
            self._live_pieces()
            return
        if path == "/api/status":
            if self._require("viewer") is None:
                return
            with STATE.lock:
                status = dict(STATE.status)
                updated = status.get("updated")
                online = False
                if updated not in (None, ""):
                    try:
                        online = (time.time() - float(updated)) <= 15 * 60
                    except (TypeError, ValueError):
                        online = False
                live = STATE.live.state
                link = STATE.camera.describe()
                status["online"] = link["online"] or online or live == "live"
                status["sleep"] = link["sleep"]
                if link["info"].get("can_sleep") is not None:
                    status["dormancy"] = link["sleep"]["state"] in ("asleep", "waking")
                status["seed"] = STATE.garden.glance.get(STATE.unit.key)
                status["last_seen"] = updated
                status["light"], status["controls"] = STATE.camera.light(), STATE.camera.controls()
                status["control_error"] = STATE.camera.last_control
                status["link"] = {k: link[k] for k in ("paired", "online", "new_version")}
                payload = {
                    "camera": STATE.unit.key,
                    "id": STATE.unit.id,
                    "name": STATE.units.name(STATE.unit),
                    "cameras": [{"id": u.id, "key": u.key, "name": STATE.units.name(u)} for u in list(STATE.units.all.values())],
                    "recording": STATE.unit.recorder.running,
                    "status": status,
                    "events": [e for e in STATE.events if e.get("cam", MAIN) == STATE.unit.id][-20:],
                    "rtsp": {
                        "source": mask_url(STATE.live.url()) or None,
                        "main": STATE.cfg.get("rtsp_main_path"),
                        "sub": STATE.cfg.get("rtsp_sub_path"),
                    },
                    "mqtt_enabled": STATE.mqtt.enabled,
                    "live": live,
                }
            self._json(200, payload)
            return
        if path in ("/api/events", "/api/event"):
            if self._require("viewer") is None:
                return
            with STATE.lock:
                events = list(STATE.events)
            self._json(200, {"events": events})
            return
        if path == "/snapshot.jpg":
            if self._require("viewer") is None:
                return
            snap = STATE.latest_snapshot()
            try:  # the last picture of live video, if that is newer
                if not snap or STATE.live.last_still.stat().st_mtime > snap.stat().st_mtime:
                    snap = STATE.live.last_still if STATE.live.last_still.is_file() else snap
            except OSError:
                pass
            if not snap:
                self._json(404, {"error": "no snapshot"})
                return
            # The URL is fixed but the image changes, so clients revalidate with the ETag.
            self._send_file(snap, CACHE_REVALIDATE)
            return
        if path == "/live.jpg":
            if self._require("viewer") is None:
                return
            if STATE.live.wanted():
                STATE.live.connect("still:" + self._client())
            if STATE.live.state != "live":
                self._json(404, {"error": "no live video"})
                return
            self._send_file(STATE.live.still, CACHE_NEVER)
            return
        if path == "/api/live":
            if self._require("admin") is None:
                return
            self._json(200, STATE.live.info())
            return
        if path.startswith("/hls/"):
            if self._require("viewer") is None:
                return
            STATE.live.connect("hls:" + self._client())  # opening it in a player is asking for live video
            rel = path[len("/hls/"):]
            if ".." in rel or rel.startswith("/"):
                self._json(400, {"error": "bad path"})
                return
            # ffmpeg reuses segment names after a restart, so they are not immutable.
            self._send_media("hls", rel, CACHE_REVALIDATE)
            return
        if path.startswith("/media/small/"):
            if self._require("viewer") is None:
                return
            to = STATE.small(path[len("/media/small/"):])
            if to is None:
                self._json(404, {"error": "not found"})
            else:
                self._send_file(to, CACHE_MEDIA)
            return
        if path.startswith("/media/"):
            if self._require("viewer") is None:
                return
            rel = path[len("/media/"):]
            if ".." in rel or rel.startswith("/") or not rel:
                self._json(400, {"error": "bad path"})
                return
            parts = rel.split("/")
            # Only camera media is public through /media. Never expose the database,
            # settings, shares, or Home Assistant config (which holds secrets).
            if len(parts) != 2 or parts[0] not in ("snapshots", "clips", "recaps", "timelapses", "known") or parts[1].endswith(".frame") or parts[1].startswith(".") or not parts[1]:
                self._json(404, {"error": "not found"})
                return
            self._send_media(parts[0], parts[1])
            return
        if path.startswith("/static/"):
            name = path[len("/static/"):]
            if not name or "/" in name or ".." in name:
                self._json(400, {"error": "bad path"})
                return
            asset = load_asset(name)
            if asset is None:
                self._json(404, {"error": "not found"})
                return
            body, gzipped, digest = asset
            # Only a URL carrying the current digest may be cached without revalidation.
            versioned = parse_qs(urlparse(self.path).query).get("v") == [digest]
            self._send(200, body, CONTENT_TYPES.get(Path(name).suffix, "application/octet-stream"), {
                "Cache-Control": CACHE_ASSET if versioned else CACHE_REVALIDATE,
                "ETag": f'W/"{digest}"',
            }, gzipped=gzipped)
            return

        if path == "/api/unsubscribird/status":
            if self._require("viewer") is None:
                return
            self._json(200, STATE.unsub.status())
            return
        if path == "/api/unsubscribird/visits":
            if self._require("viewer") is None:
                return
            self._json(200, STATE.unsub.visits())
            return
        if path == "/api/unsubscribird/config":
            if self._require("viewer") is None:
                return
            self._json(200, STATE.unsub.public_config())
            return
        if path == "/api/features":
            if self._require("viewer") is None:
                return
            self._json(200, FEATURE_CATALOG)
            return
        if path == "/api/settings":
            if self._require("viewer") is None:
                return
            with STATE.lock:
                settings = STATE.all_settings()
            settings["image"]["whiteLight"] = int(STATE.camera.light())  # a button, not a setting: show what it does
            self._json(200, {"settings": settings, "applied_to_camera": STATE.camera.controls()})
            return
        if path == "/api/clips":
            if self._require("viewer") is None:
                return
            self._json(200, {"clips": STATE.list_clips(), "storage": STATE.storage()})
            return
        if path.startswith("/clips/"):
            if self._require("viewer") is None:
                return
            name = path[len("/clips/"):]
            if not name or "/" in name or ".." in name:
                self._json(400, {"error": "bad path"})
                return
            self._send_media("clips", name)
            return
        if path == "/api/shares":
            if self._require("admin") is None:
                return
            remote = STATE.remote_info()
            self._json(200, {"shares": STATE.list_shares(), "auth_enabled": STATE.auth_enabled(),
                             "remote_url": remote["url"] if remote["enabled"] else ""})
            return
        if path == "/api/remote":
            if self._require("admin") is None:
                return
            self._json(200, {**STATE.remote_info(), "via_tunnel": self._tunnelled()})
            return
        self._json(404, {"error": "not found"})


    def do_PUT(self):
        if not self._begin():
            return
        if self._route_modules("PUT"):
            return
        self.do_POST()

    def do_PATCH(self):
        if not self._begin():
            return
        if self._route_modules("PATCH"):
            return
        self._json(404, {"error": "not found"})

    def do_DELETE(self):
        assert STATE is not None
        if not self._begin():
            return
        path = urlparse(self.path).path
        if ota.ota_path(path):
            ota.handle(self, STATE.ota, "DELETE", path)
            return
        if path == "/api/auth/session":
            self._logout()
            return
        if path.startswith("/api/cameras/"):
            self._cameras("DELETE", path, b"")
            return
        if path.startswith("/api/shares/"):
            if self._require("admin") is None:
                return
            share_id = path[len("/api/shares/"):]
            if STATE.revoke_share(share_id):
                self._json(200, {"ok": True})
            else:
                self._json(404, {"error": "share not found"})
            return
        self._json(404, {"error": "not found"})

    def do_POST(self):
        assert STATE is not None
        if not self._begin():
            return
        path = urlparse(self.path).path
        if self._route_modules("POST"):
            return
        if ota.ota_path(path):
            ota.handle(self, STATE.ota, "POST", path)
            return
        if path == "/api/import/file":
            self._import_file()
            return
        if path.startswith("/api/camera/"):
            if self.headers.get("X-Roost-Sign"):
                self._camera_call(path)
            else:
                self._camera_admin("POST", path)
            return
        try:
            body = self._read_body()
        except ValueError as exc:
            self._json(413, {"error": str(exc)})
            return
        if path == "/api/auth/session":
            self._login(body)
            return
        if self._extras("POST", path, body):
            return
        if path == "/api/cameras" or re.fullmatch(r"/api/cameras/[a-z0-9]+", path):
            self._cameras("POST", path, body)
            return
        if path.startswith("/api/card/"):
            self._card("POST", path, body)
            return
        if path == "/api/live/record":
            if self._require("operator") is None:
                return
            if not STATE.unit.recorder.start("button", 15):
                self._json(409, {"error": "live video is switched off in Camera Settings"})
                return
            self._json(200, {"ok": True})
            return
        if path in ("/api/live/connect", "/api/live/disconnect", "/api/live/talk"):
            self._live_post(path.rsplit("/", 1)[1], body)
            return
        if path in ("/api/events", "/api/event"):
            if not self._device_ok():
                return
            try:
                event = json.loads(body.decode("utf-8") or "{}")
            except json.JSONDecodeError:
                self._json(400, {"error": "invalid json"})
                return
            if not isinstance(event, dict):
                self._json(400, {"error": "event must be an object"})
                return
            status = STATE.record_event(event)
            forward = None
            visit = None
            kind = str(event.get("event") or event.get("type") or "")
            if kind in ("pir", "motion", "pir_wake", "bird", "visit"):
                forward = STATE.unsub.forward(event)
                visit = STATE.note_visit(source="event", camera=str(event.get("camera") or STATE.cfg.get("camera_name")))
            self._json(200, {"ok": True, "status": status, "unsubscribird": forward, "visit": visit})
            return
        if path in ("/api/snapshot", "/api/clip"):
            if not self._device_ok():
                return
            if not body:
                self._json(400, {"error": "empty body"})
                return
            folder = "snapshots" if path.endswith("snapshot") else "clips"
            self._json(200, STATE.store_upload(folder, body))
            return
        if path == "/api/discovery":
            if self._require("admin") is None:
                return
            n = STATE.publish_discovery()
            self._json(200, {"ok": True, "published": n, "mqtt_enabled": STATE.mqtt.enabled})
            return

        if path == "/api/settings":
            if self._require("operator") is None:
                return
            try:
                update = json.loads(body.decode("utf-8") or "{}")
                saved = STATE.update_settings(update)
            except json.JSONDecodeError:
                self._json(400, {"error": "invalid json"})
                return
            except (ValueError, TypeError) as exc:
                self._json(400, {"error": str(exc)})
                return
            self._json(200, {"ok": True, "settings": saved, "applied_to_camera": STATE.camera.controls()})
            return
        if path == "/api/live":
            if self._require("admin") is None:
                return
            try:
                STATE.live.update(json.loads(body.decode("utf-8") or "{}"))
            except ValueError as exc:
                self._json(400, {"error": "invalid json" if isinstance(exc, json.JSONDecodeError) else str(exc)})
                return
            STATE.ha_notify("state")
            self._json(200, {"ok": True, **STATE.live.info()})
            return
        if path == "/api/remote":
            if self._require("admin") is None:
                return
            try:
                data = json.loads(body.decode("utf-8") or "{}")
                STATE.update_remote(data)
            except ValueError as exc:
                self._json(400, {"error": "invalid json" if isinstance(exc, json.JSONDecodeError) else str(exc)})
                return
            headers = None
            if data.get("password"):
                # A new password ends every admin session, so sign this browser straight back in.
                sid = STATE.create_session(data["password"])
                headers = {"Set-Cookie": self._set_cookie(SESSION_COOKIE, sid, SESSION_SECONDS)}
            self._json(200, {"ok": True, **STATE.remote_info(), "via_tunnel": self._tunnelled()}, headers)
            return
        if path == "/api/shares":
            if self._require("admin") is None:
                return
            try:
                req = json.loads(body.decode("utf-8") or "{}")
                created = STATE.create_share(
                    str(req.get("name") or ""),
                    str(req.get("role") or "viewer"),
                    int(req["expires_in"]) if req.get("expires_in") else None,
                )
            except json.JSONDecodeError:
                self._json(400, {"error": "invalid json"})
                return
            except (ValueError, TypeError) as exc:
                self._json(400, {"error": str(exc)})
                return
            self._json(200, {"ok": True, "share": created})
            return
        if path.startswith("/api/shares/") and path.endswith("/revoke"):
            if self._require("admin") is None:
                return
            share_id = path[len("/api/shares/"):-len("/revoke")]
            if STATE.revoke_share(share_id):
                self._json(200, {"ok": True})
            else:
                self._json(404, {"error": "share not found"})
            return
        self._json(404, {"error": "not found"})



def share_html(state: State, token: str, role: str) -> str:
    safe_token = html.escape(token, quote=True)
    safe_role = html.escape(role)
    clips = "".join(
        f'<li><a href="/clips/{html.escape(c["file"])}?token={safe_token}">{html.escape(c["file"])}</a></li>'
        for c in state.list_clips()[:20]
    ) or "<li>No clips uploaded yet</li>"
    return f"""<!doctype html>
<html><head><meta charset="utf-8"><title>Shared camera</title>
<style>
body {{ font-family: sans-serif; margin: 2rem; background: #111; color: #eee; }}
a {{ color: #8cf; }}
img, video {{ max-width: 720px; width: 100%; background: #000; }}
</style></head>
<body>
<h1>Shared camera view</h1>
<p>Role: {safe_role}. This link can view the live snapshot, HLS stream, and uploaded clips.</p>
<p><img src="/snapshot.jpg?token={safe_token}" alt="latest snapshot"></p>
<p><a href="/hls/index.m3u8?token={safe_token}">HLS playlist</a> · <a href="/api/status?token={safe_token}">status</a></p>
<video controls src="/hls/index.m3u8?token={safe_token}"></video>
<h2>Clips</h2>
<ul>{clips}</ul>
</body></html>"""


def dashboard_html(state: State) -> str:
    with state.lock:
        st = dict(state.status)
        events = list(state.events[-10:])
    try:
        bird = state.unsub.status()
    except Exception as exc:
        bird = {"reachable": False, "health": {"error": str(exc)}, "visits": [], "counts": {}, "config": {}}
    visit_rows = "".join(
        f"<tr><td>{html.escape(str(v.get('species') or ''))}</td><td>{html.escape(str(v.get('trace_id') or ''))}</td></tr>"
        for v in (bird.get("visits") or [])[:10]
    ) or "<tr><td colspan=2>No visits returned</td></tr>"
    counts = ", ".join(f"{html.escape(str(k))}: {html.escape(str(v))}" for k, v in (bird.get("counts") or {}).items()) or "none"
    cfg_bird = bird.get("config") or {}
    unsub_html = (
        f"<p>Reachable: {html.escape(str(bird.get('reachable')))} | Forwarding: {html.escape(str(cfg_bird.get('forward')))} | "
        f"<a href=\"{html.escape(str(bird.get('link') or '#'))}\">{html.escape(str(bird.get('link') or 'un-subscribird'))}</a></p>"
        f"<p>Today: {html.escape(counts)}</p>"
        f"<table><tr><th>Species</th><th>Visit</th></tr>{visit_rows}</table>"
    )
    rows = "".join(
        f"<tr><td>{html.escape(str(e.get('received', '')))}</td><td>{html.escape(str(e.get('event', e.get('type', ''))))}</td><td><code>{html.escape(json.dumps(e))}</code></td></tr>"
        for e in reversed(events)
    )
    return f"""<!doctype html>
<html><head><meta charset="utf-8"><title>VicoHome local</title>
<style>
body {{ font-family: sans-serif; margin: 2rem; background: #111; color: #eee; }}
a {{ color: #8cf; }}
table {{ border-collapse: collapse; width: 100%; }}
td, th {{ border-bottom: 1px solid #333; padding: 0.4rem; text-align: left; vertical-align: top; }}
.card {{ background: #1c1c1c; padding: 1rem; border-radius: 8px; margin-bottom: 1rem; }}
</style></head>
<body>
<h1>VicoHome local server</h1>
<div class="card">
<p>Camera: {html.escape(str(state.cfg['camera_name']))}</p>
<p>Motion: {html.escape(str(st.get('motion')))} | Battery: {html.escape(str(st.get('battery')))} | Charging: {html.escape(str(st.get('charging')))} | RSSI: {html.escape(str(st.get('rssi')))} | Wake: {html.escape(str(st.get('wakeup')))}</p>
<p>Dormancy: {html.escape(str(st.get('dormancy')))} | Charging mode: {html.escape(str(st.get('charging_mode')))} | Solar: {html.escape(str(st.get('solar')))} | Solar state: {html.escape(str(st.get('solar_state')))} | SD free: {html.escape(str(st.get('sd_free')))}</p>
<p><a href="/api/features">/api/features</a> · <a href="/api/settings">/api/settings</a> · <a href="/api/clips">/api/clips</a> · <a href="/api/shares">/api/shares</a> · <a href="/api/unsubscribird/status">/api/unsubscribird/status</a> · <a href="{html.escape(str((bird.get('config') or {}).get('public_url') or '/api/unsubscribird/status'))}">un-subscribird</a></p>
<p>Last event: {html.escape(str(st.get('last_event')))}</p>
<p><a href="/api/status">/api/status</a> · <a href="/snapshot.jpg">/snapshot.jpg</a> · <a href="/hls/index.m3u8">/hls/index.m3u8</a></p>
<p><img src="/snapshot.jpg" alt="latest snapshot" style="max-width: 640px;"></p>
</div>
<div class="card">
<h2>un-subscribird</h2>
{unsub_html}
</div>
<div class="card">
<h2>Recent events</h2>
<table><tr><th>Time</th><th>Event</th><th>Payload</th></tr>{rows}</table>
</div>
</body></html>"""


class Server(ThreadingHTTPServer):
    """Also takes encrypted connections on the same port, for the camera's Wi-Fi chip. See wake.py."""
    sniffer: wake.Sniffer

    def finish_request(self, request, client_address):
        try:
            secure = self.sniffer.wrap(request)
        except OSError as exc:
            wake.note(f"an encrypted connection did not work out: {str(exc)[:80]}")
            return
        try:
            self.RequestHandlerClass(secure, client_address, self)
        finally:
            if secure is not request:
                try:
                    secure.close()  # wrapping took the socket over, so shutdown_request cannot
                except OSError:
                    pass

    def shutdown_request(self, request):
        try:
            super().shutdown_request(request)
        except OSError:
            pass


class ChipHandler(Handler):
    """The next port, for the camera's Wi-Fi chip only: it cannot share one with the camera's own program,
    because the chip keeps all traffic from its address and port for itself."""

    def do_GET(self) -> None:
        if urlparse(self.path).path == wake.PATH:
            super().do_GET()
        else:
            self.send_error(404)

    def _nothing(self) -> None:
        self.send_error(404)

    do_POST = do_PUT = do_DELETE = do_PATCH = do_HEAD = do_OPTIONS = _nothing


def _listen_for_chips(cfg: dict, sniffer) -> Server | None:
    port = int(cfg["http_port"]) + 1
    try:
        chips = Server((cfg["http_host"], port), ChipHandler)
    except (OSError, OverflowError) as exc:
        print(f"Port {port} is not available, so a sleeping camera at home can only be reached through the web address: {exc}", flush=True)
        return None
    chips.sniffer = sniffer
    threading.Thread(target=chips.serve_forever, daemon=True, name="roost-chips").start()
    return chips


def make_server(cfg: dict) -> tuple[ThreadingHTTPServer, State]:
    global STATE
    STATE = State(cfg)
    STATE.apply_ha_mqtt_config()
    STATE.publish_discovery()
    try:
        STATE.ha.publish_discovery()
    except Exception:
        pass
    STATE.units.start()
    STATE.start_shadow()
    STATE.start_ha_commands()
    httpd = Server((cfg["http_host"], int(cfg["http_port"])), Handler)
    httpd.sniffer = wake.Sniffer(STATE.data)
    if int(cfg["http_port"]):
        _listen_for_chips(cfg, httpd.sniffer)
    return httpd, STATE


def main() -> None:
    cfg = load_config()
    httpd, _state = make_server(cfg)
    STATE.empties.start()
    STATE.watch()
    STATE.importer.run()  # what was left when Roost was stopped
    print(f"Roost on {cfg['http_host']}:{cfg['http_port']}", flush=True)
    httpd.serve_forever()


if __name__ == "__main__":
    main()
