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

import hashlib
import hmac
import html
import json
import os
import secrets
import socket
import struct
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from native_features import FEATURE_CATALOG, default_settings, merge_settings
from db import VisitDB
from bird_id import BirdIdentifier
from unsubscribird import DEFAULTS as UNSUB_DEFAULTS, Unsubscribird
from birds_api import BirdsRouter, required_role as birds_required_role, send_response as send_birds_response
from ha_api import SERVER_VERSION, HomeAssistantBridge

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


class MqttPublisher:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.lock = threading.Lock()
        self.sock = None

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
        vh = mqtt_str("MQTT") + bytes([4, flags]) + struct.pack("!H", 30)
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
            try:
                self._connect()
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
        self.status = {
            "motion": False,
            "battery": None,
            "charging": None,
            "charging_mode": None,
            "solar": None,
            "solar_state": None,
            "solar_voltage": None,
            "dormancy": None,
            "sd_total": None,
            "sd_used": None,
            "sd_free": None,
            "rssi": None,
            "wakeup": None,
            "last_event": None,
            "updated": None,
        }
        self.data = Path(cfg["data_dir"])
        self.data.mkdir(parents=True, exist_ok=True)
        (self.data / "snapshots").mkdir(exist_ok=True)
        (self.data / "clips").mkdir(exist_ok=True)
        (self.data / "hls").mkdir(exist_ok=True)
        self.mqtt = MqttPublisher(cfg)
        self.unsub = Unsubscribird(cfg, self.mqtt, self.data)
        self.db = VisitDB(self.data / "roost.sqlite3", str(cfg.get("timezone") or "UTC"))
        self.birds = BirdIdentifier(cfg)
        self.birds_api = BirdsRouter(self.db, self.birds, cfg, data_dir=self.data)
        self.ha = HomeAssistantBridge(self, self.db, cfg, self.data)
        self.shadow = None
        self.ha_commands = None
        self.hls_proc = None
        self.settings_path = self.data / "settings.json"
        self.shares_path = self.data / "shares.json"
        self.settings = default_settings()
        if self.settings_path.is_file():
            try:
                saved = json.loads(self.settings_path.read_text(encoding="utf-8"))
            except (ValueError, UnicodeDecodeError):
                saved = None
                self._quarantine_settings()
            except OSError as exc:
                saved = None
                print(f"roost: could not read settings.json: {exc}", flush=True)
            if isinstance(saved, dict):
                # Load group by group so one bad or unknown key cannot discard everything.
                for group, values in saved.items():
                    try:
                        self.settings = merge_settings(self.settings, {group: values})
                    except Exception as exc:
                        print(f"roost: ignoring invalid saved setting group {group!r}: {exc}", flush=True)
            elif saved is not None:
                self._quarantine_settings()
        self.shares = []
        if self.shares_path.is_file():
            try:
                loaded = json.loads(self.shares_path.read_text(encoding="utf-8"))
                if isinstance(loaded, list):
                    self.shares = loaded
            except Exception:
                pass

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

    def record_event(self, event: dict) -> dict:
        event = dict(event)
        event.setdefault("received", int(time.time()))
        kind = str(event.get("event") or event.get("type") or "status")
        event["alert"] = _alert_category(kind)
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
        self.publish_state()
        self.ha_notify("event", event)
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

    def _frame_from_clip(self, rel: str | None) -> bytes | None:
        if not rel:
            return None
        src = self.data / str(rel)
        if not src.is_file():
            return None
        out = self.data / "snapshots" / (src.stem + "_frame.jpg")
        try:
            subprocess.run(
                ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
                 "-i", str(src), "-frames:v", "1", str(out)],
                check=False, timeout=20,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        except Exception:
            return None
        if out.is_file() and out.stat().st_size:
            return out.read_bytes()
        return None

    def classify_visit(self, visit_id: int) -> dict | None:
        visit = self.db.get(visit_id)
        if not visit:
            return None
        image = self._read_media(visit.get("snapshot_path"))
        if image is None:
            image = self._frame_from_clip(visit.get("clip_path"))
        result = self.birds.identify(image)
        updated = self.db.set_identification(
            visit_id,
            species=result.get("species"),
            confidence=result.get("confidence"),
            detections=result.get("detections") or [],
            status=result.get("status") or "pending",
            backend=result.get("backend") or "pending",
        )
        if updated and updated.get("species"):
            self.ha_notify("visit", updated)
        else:
            self.ha_notify("state")
        return updated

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
    ) -> dict:
        camera = camera or str(self.cfg.get("camera_name") or "birdfeeder")
        window = float(self.cfg.get("bird_visit_window") or 120)
        snap_rel = self._media_rel("snapshots", snapshot_name) if snapshot_name else None
        clip_rel = self._media_rel("clips", clip_name) if clip_name else None
        recent = self.db.recent_open(camera, window)
        created = False
        if recent and (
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
            )
            created = True
        if classify and visit and (visit.get("snapshot_path") or visit.get("clip_path")) and not visit.get("verified"):
            if created or snap_rel or clip_rel:
                self.queue_classify(visit["id"])
        if created and visit:
            self.ha_notify("visit", visit)
            self.record_event({"event": "bird_visit", "visit_id": visit.get("id"),
                               "species": visit.get("species"), "source": source})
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
            name = f"shadow_{int(time.time() * 1000)}{suffix}"
            (self.data / "snapshots" / name).write_bytes(payload)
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

    def latest_snapshot(self) -> Path | None:
        snap_dir = self.data / "snapshots"
        files = sorted(snap_dir.glob("*"), key=lambda p: p.stat().st_mtime, reverse=True)
        return files[0] if files else None

    def start_hls(self) -> None:
        url = self.cfg.get("camera_rtsp_url") or ""
        if not self.cfg.get("enable_hls") or not url:
            return
        out = self.data / "hls" / "index.m3u8"
        cmd = [
            "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error",
            "-rtsp_transport", "tcp", "-i", url,
            "-an", "-c:v", "copy",
            "-f", "hls", "-hls_time", "2", "-hls_list_size", "6",
            "-hls_flags", "delete_segments+append_list",
            str(out),
        ]
        self.hls_proc = subprocess.Popen(cmd)


    def _quarantine_settings(self) -> None:
        try:
            bad = self.settings_path.with_name("settings.json.bad")
            self.settings_path.replace(bad)
            print(f"roost: settings.json was unreadable; moved to {bad.name}", flush=True)
        except Exception:
            pass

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
            self.settings = merge_settings(self.settings, update)
            self.save_settings()
            saved = json.loads(json.dumps(self.settings))
        self.publish_settings()
        self.ha_notify("state")
        return saved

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
        folder = self.data / "clips"
        items = []
        for path in sorted(folder.glob("*"), key=lambda p: p.stat().st_mtime, reverse=True):
            if path.is_file():
                items.append({
                    "file": path.name,
                    "bytes": path.stat().st_size,
                    "mtime": int(path.stat().st_mtime),
                    "url": f"/clips/{path.name}",
                })
        return items

    def auth_enabled(self) -> bool:
        return bool(self.cfg.get("admin_token"))

    def role_for_token(self, token: str | None) -> str | None:
        if not self.auth_enabled():
            return "admin"
        if not token:
            return None
        admin = str(self.cfg.get("admin_token") or "")
        if admin and _digest_eq(token, admin):
            return "admin"
        digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
        now = int(time.time())
        with self.lock:
            for share in self.shares:
                if share.get("revoked"):
                    continue
                if share.get("expires") and int(share["expires"]) < now:
                    continue
                if hmac.compare_digest(str(share.get("token_hash", "")), digest):
                    return share.get("role") or "viewer"
        return None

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


def _digest_eq(a: str, b: str) -> bool:
    return hmac.compare_digest(str(a).encode("utf-8"), str(b).encode("utf-8"))


class Handler(BaseHTTPRequestHandler):
    server_version = "Roost/1.0"

    def log_message(self, fmt, *args):
        return

    def _send(self, code: int, body: bytes, content_type: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, obj) -> None:
        self._send(code, json.dumps(obj).encode("utf-8"), "application/json")

    def _read_body(self) -> bytes:
        n = int(self.headers.get("Content-Length") or 0)
        if n > 32 * 1024 * 1024:
            raise ValueError("body too large")
        return self.rfile.read(n) if n else b""


    def _token(self) -> str | None:
        auth = self.headers.get("Authorization") or ""
        if auth.lower().startswith("bearer "):
            return auth.split(" ", 1)[1].strip()
        query = parse_qs(urlparse(self.path).query)
        if query.get("token"):
            return query["token"][0]
        cookie = self.headers.get("Cookie") or ""
        for part in cookie.split(";"):
            if "=" in part:
                k, v = part.split("=", 1)
                if k.strip() == "vico_token":
                    return v.strip()
        return None

    def _role(self) -> str | None:
        assert STATE is not None
        return STATE.role_for_token(self._token())

    def _require(self, minimum: str) -> str | None:
        role = self._role()
        order = {"viewer": 1, "operator": 2, "admin": 3}
        if role is None:
            self._json(401, {"error": "authentication required"})
            return None
        if order.get(role, 0) < order[minimum]:
            self._json(403, {"error": "insufficient role", "role": role})
            return None
        return role

    def _device_ok(self) -> bool:
        assert STATE is not None
        expected = str(STATE.cfg.get("device_token") or "")
        if not expected:
            return True
        candidates = [self._token() or "", self.headers.get("X-Device-Token") or ""]
        for token in candidates:
            if token and _digest_eq(token, expected):
                return True
        if STATE.auth_enabled() and any(STATE.role_for_token(t) == "admin" for t in candidates if t):
            return True
        self._json(401, {"error": "device token required"})
        return False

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
            send_birds_response(self, resp)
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
        if self._route_modules("HEAD"):
            return
        self.do_GET()

    def do_GET(self):
        assert STATE is not None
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
        if path.startswith("/share/"):
            token = path[len("/share/"):]
            role = STATE.role_for_token(token)
            if STATE.auth_enabled() and role is None:
                # role_for_token returns admin when auth is disabled, so None means invalid
                self._json(403, {"error": "invalid or expired share"})
                return
            if not STATE.auth_enabled():
                # still validate share token when auth is off
                digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
                ok = False
                now = int(time.time())
                with STATE.lock:
                    for share in STATE.shares:
                        if share.get("revoked"):
                            continue
                        if share.get("expires") and int(share["expires"]) < now:
                            continue
                        if hmac.compare_digest(str(share.get("token_hash", "")), digest):
                            ok = True
                            role = share.get("role") or "viewer"
                if not ok:
                    self._json(403, {"error": "invalid or expired share"})
                    return
            page = share_html(STATE, token, role or "viewer")
            body = page.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Set-Cookie", f"vico_token={token}; Path=/; HttpOnly; SameSite=Lax")
            self.end_headers()
            self.wfile.write(body)
            return
        if path in ("/", "/dashboard"):
            index = Path(__file__).resolve().parent / "static" / "index.html"
            if index.is_file():
                # The app shell holds no data; every API call it makes is still authorized.
                self._send(200, index.read_bytes(), "text/html; charset=utf-8")
                return
            # The fallback dashboard shows camera status and events, so it needs auth.
            if self._require("viewer") is None:
                return
            self._send(200, dashboard_html(STATE).encode("utf-8"), "text/html; charset=utf-8")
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
                status["online"] = online
                status["last_seen"] = updated
                payload = {
                    "camera": STATE.cfg["camera_name"],
                    "status": status,
                    "events": list(STATE.events[-20:]),
                    "rtsp": {
                        "source": STATE.cfg.get("camera_rtsp_url") or None,
                        "main": STATE.cfg.get("rtsp_main_path"),
                        "sub": STATE.cfg.get("rtsp_sub_path"),
                    },
                    "mqtt_enabled": STATE.mqtt.enabled,
                }
            self._json(200, payload)
            return
        if path in ("/api/events", "/api/event"):
            if self._require("viewer") is None:
                return
            with STATE.lock:
                self._json(200, {"events": list(STATE.events)})
            return
        if path == "/snapshot.jpg":
            if self._require("viewer") is None:
                return
            snap = STATE.latest_snapshot()
            if not snap:
                self._json(404, {"error": "no snapshot"})
                return
            data = snap.read_bytes()
            ctype = "image/jpeg" if snap.suffix.lower() in (".jpg", ".jpeg") else "application/octet-stream"
            self._send(200, data, ctype)
            return
        if path.startswith("/hls/"):
            if self._require("viewer") is None:
                return
            rel = path[len("/hls/"):]
            if ".." in rel or rel.startswith("/"):
                self._json(400, {"error": "bad path"})
                return
            target = STATE.data / "hls" / rel
            if not target.is_file():
                self._json(404, {"error": "not found"})
                return
            ctype = "application/vnd.apple.mpegurl" if target.suffix == ".m3u8" else "video/mp2t"
            self._send(200, target.read_bytes(), ctype)
            return



        if path == "/api/birds/summary":
            if self._require("viewer") is None:
                return
            summary = STATE.db.summary()
            summary["classifier"] = STATE.birds.status()
            self._json(200, summary)
            return
        if path == "/api/birds/visits":
            if self._require("viewer") is None:
                return
            query = parse_qs(urlparse(self.path).query)
            visits = STATE.db.list_visits(
                limit=int(query.get("limit", ["50"])[0]),
                offset=int(query.get("offset", ["0"])[0]),
                species=(query.get("species") or [None])[0],
                status=(query.get("status") or [None])[0],
                camera=(query.get("camera") or [None])[0],
            )
            self._json(200, {"visits": visits})
            return
        if path.startswith("/api/birds/visits/"):
            if self._require("viewer") is None:
                return
            raw_id = path[len("/api/birds/visits/"):]
            if not raw_id.isdigit():
                self._json(400, {"error": "bad visit id"})
                return
            visit = STATE.db.get(int(raw_id))
            if not visit:
                self._json(404, {"error": "visit not found"})
                return
            self._json(200, {"visit": visit})
            return
        if path == "/api/birds/species":
            if self._require("viewer") is None:
                return
            self._json(200, STATE.db.species_list())
            return
        if path == "/api/birds/classifier":
            if self._require("viewer") is None:
                return
            self._json(200, STATE.birds.status())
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
            if len(parts) != 2 or parts[0] not in ("snapshots", "clips") or not parts[1]:
                self._json(404, {"error": "not found"})
                return
            root = (STATE.data / parts[0]).resolve()
            target = (root / parts[1]).resolve()
            if not target.is_relative_to(root) or not target.is_file():
                self._json(404, {"error": "not found"})
                return
            suffix = target.suffix.lower()
            ctype = {
                ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
                ".webp": "image/webp", ".mp4": "video/mp4",
            }.get(suffix, "application/octet-stream")
            self._send(200, target.read_bytes(), ctype)
            return
        if path.startswith("/static/"):
            name = path[len("/static/"):]
            if not name or "/" in name or ".." in name:
                self._json(400, {"error": "bad path"})
                return
            target = Path(__file__).resolve().parent / "static" / name
            if not target.is_file():
                self._json(404, {"error": "not found"})
                return
            ctype = {".css": "text/css", ".js": "application/javascript", ".svg": "image/svg+xml"}.get(target.suffix, "application/octet-stream")
            self._send(200, target.read_bytes(), ctype)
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
                settings = json.loads(json.dumps(STATE.settings))
            self._json(200, {"settings": settings, "applied_to_camera": False})
            return
        if path == "/api/clips":
            if self._require("viewer") is None:
                return
            self._json(200, {"clips": STATE.list_clips()})
            return
        if path.startswith("/clips/"):
            if self._require("viewer") is None:
                return
            name = path[len("/clips/"):]
            if not name or "/" in name or ".." in name:
                self._json(400, {"error": "bad path"})
                return
            target = STATE.data / "clips" / name
            if not target.is_file():
                self._json(404, {"error": "not found"})
                return
            self._send(200, target.read_bytes(), "video/mp4")
            return
        if path == "/api/shares":
            if self._require("admin") is None:
                return
            self._json(200, {"shares": STATE.list_shares(), "auth_enabled": STATE.auth_enabled()})
            return
        if path == "/healthz":
            self._json(200, {"ok": True})
            return
        self._json(404, {"error": "not found"})


    def do_PUT(self):
        if self._route_modules("PUT"):
            return
        self.do_POST()

    def do_PATCH(self):
        assert STATE is not None
        path = urlparse(self.path).path
        if self._route_modules("PATCH"):
            return
        try:
            body = self._read_body()
        except ValueError as exc:
            self._json(413, {"error": str(exc)})
            return
        if path.startswith("/api/birds/visits/"):
            if self._require("operator") is None:
                return
            raw_id = path[len("/api/birds/visits/"):]
            if not raw_id.isdigit():
                self._json(400, {"error": "bad visit id"})
                return
            try:
                patch = json.loads(body.decode("utf-8") or "{}")
            except json.JSONDecodeError:
                self._json(400, {"error": "invalid json"})
                return
            if not isinstance(patch, dict):
                self._json(400, {"error": "patch must be an object"})
                return
            visit = STATE.db.update_visit(int(raw_id), patch)
            if not visit:
                self._json(404, {"error": "visit not found"})
                return
            self._json(200, {"ok": True, "visit": visit})
            return
        self._json(404, {"error": "not found"})

    def do_DELETE(self):
        assert STATE is not None
        path = urlparse(self.path).path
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
        path = urlparse(self.path).path
        if self._route_modules("POST"):
            return
        try:
            body = self._read_body()
        except ValueError as exc:
            self._json(413, {"error": str(exc)})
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
        if path == "/api/birds/identify":
            if self._require("operator") is None:
                return
            image = _extract_image(self.headers.get("Content-Type") or "", body)
            if not image:
                self._json(400, {"error": "image required"})
                return
            result = STATE.birds.identify(image)
            self._json(200, {"ok": True, "result": result, "classifier": STATE.birds.status()})
            return
        if path in ("/api/snapshot", "/api/clip"):
            if not self._device_ok():
                return
            if not body:
                self._json(400, {"error": "empty body"})
                return
            folder = "snapshots" if path.endswith("snapshot") else "clips"
            suffix = ".jpg" if folder == "snapshots" else ".mp4"
            name = f"{int(time.time() * 1000)}{suffix}"
            dest = STATE.data / folder / name
            dest.write_bytes(body)
            kind = "snapshot" if folder == "snapshots" else "clip"
            STATE.record_event({"event": kind, "file": name})
            forward = None
            if kind == "clip":
                forward = STATE.unsub.forward({"event": "clip", "file": name}, clip_name=name)
                visit = STATE.note_visit(source="clip", clip_name=name)
            else:
                forward = STATE.unsub.forward({"event": "snapshot", "file": name}, snapshot=body)
                visit = STATE.note_visit(source="snapshot", snapshot_name=name)
            self._json(200, {"ok": True, "file": name, "unsubscribird": forward, "visit": visit})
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
            self._json(200, {"ok": True, "settings": saved, "applied_to_camera": False})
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



def _extract_image(content_type: str, body: bytes) -> bytes:
    if not body:
        return b""
    if "multipart/form-data" in content_type and "boundary=" in content_type:
        boundary = content_type.split("boundary=", 1)[1].strip().strip('"').encode()
        parts = body.split(b"--" + boundary)
        for part in parts:
            if b"Content-Disposition" not in part:
                continue
            header, _, data = part.partition(b"\r\n\r\n")
            if not data:
                continue
            data = data.rstrip(b"\r\n")
            if b"filename=" in header or b"name=\"image\"" in header or b"name=\"file\"" in header:
                return data
        return b""
    return body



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


def make_server(cfg: dict) -> tuple[ThreadingHTTPServer, State]:
    global STATE
    STATE = State(cfg)
    STATE.apply_ha_mqtt_config()
    STATE.publish_discovery()
    try:
        STATE.ha.publish_discovery()
    except Exception:
        pass
    STATE.start_hls()
    STATE.start_shadow()
    STATE.start_ha_commands()
    httpd = ThreadingHTTPServer((cfg["http_host"], int(cfg["http_port"])), Handler)
    return httpd, STATE


def main() -> None:
    cfg = load_config()
    httpd, _state = make_server(cfg)
    print(f"Roost on {cfg['http_host']}:{cfg['http_port']}", flush=True)
    httpd.serve_forever()


if __name__ == "__main__":
    main()
