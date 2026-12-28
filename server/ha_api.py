"""Home Assistant bridge for Roost.

Pure standard library. Provides the REST surface a Home Assistant integration
(or any automation) polls and commands:

* ``GET  /api/ha/state``        consolidated coordinator payload
* ``GET  /api/ha/config``       integration settings (secrets masked)
* ``PUT  /api/ha/config``       update integration settings
* ``POST /api/ha/command``      buttons / switches / selects
* ``POST /api/ha/test-webhook`` send a test event to the configured webhook
* ``GET  /snapshot/latest.jpg`` latest snapshot (alias for the HA camera entity)

It also builds enhanced MQTT discovery payloads (telemetry, bird feeder
sensors, and command entities) and parses inbound MQTT command messages so
Home Assistant can control Roost over MQTT as well as HTTP.

Commands update Roost's stored desired settings only. They are not pushed to
the camera until a local control path exists, so responses report
``applied_to_camera: false``.

Wiring into ``server.py`` is described in ``docs/HOME_ASSISTANT.md``.
"""
from __future__ import annotations

import copy
import json
import os
import tempfile
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

SERVER_VERSION = "0.5.1"

# Camera is considered online when it reported within this many seconds.
ONLINE_WINDOW_SECONDS = 15 * 60

WEBHOOK_TIMEOUT_SECONDS = 5

WEBHOOK_EVENTS = ("bird_visit", "motion", "low_battery", "camera_offline", "test")

HA_CONFIG_DEFAULTS = {
    "webhook_url": "",
    "webhook_enabled": False,
    "webhook_events": ["bird_visit", "motion", "low_battery"],
    "webhook_token": "",
    "low_battery_threshold": 20,
    "mqtt_host": "",
    "mqtt_port": 1883,
    "mqtt_user": "",
    "mqtt_password": "",
    "mqtt_prefix": "roost",
    "discovery_prefix": "homeassistant",
    "public_base_url": "",
}

SECRET_KEYS = {"mqtt_password": "has_mqtt_password", "webhook_token": "has_webhook_token"}

COMMANDS = (
    "audible_alarm",
    "magic_pix",
    "white_light",
    "dormancy_enabled",
    "pir_sensitivity",
    "charge_auto_power_on",
    "record_snapshot",
    "publish_discovery",
    "sleep_now",
    "two_way_audio",
)

# Aliases accepted from the web UI, MQTT, and Home Assistant.
COMMAND_ALIASES = {
    "sleep": "sleep_now",
    "talk_start": "two_way_audio",
    "talk_stop": "two_way_audio",
    "talk": "two_way_audio",
}

CONTROL_LINK_MESSAGE = "Recorded by Roost. The camera's local control link is not connected yet."
TALK_REQUEST_TTL_SECONDS = 30

PIR_OPTIONS = ("low", "medium", "high")
# Native VicoHome firmware names the middle level "mid".
_PIR_TO_NATIVE = {"low": "low", "medium": "mid", "mid": "mid", "high": "high"}
_PIR_FROM_NATIVE = {"low": "low", "mid": "medium", "medium": "medium", "high": "high"}

JSON_TYPE = "application/json"


class HAError(ValueError):
    """Invalid request. ``status`` is the HTTP status to return."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _as_bool(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        v = value.strip().lower()
        if v in ("true", "1", "yes", "on", "trigger", "press"):
            return True
        if v in ("false", "0", "no", "off", "stop"):
            return False
    raise HAError("expected boolean")


def _truthy(value):
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        v = value.strip().lower()
        if v in ("true", "1", "yes", "on", "charging"):
            return True
        if v in ("false", "0", "no", "off", ""):
            return False
    return None


def _number(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return int(num) if num.is_integer() else num


def _iso(ts) -> str | None:
    if ts in (None, ""):
        return None
    try:
        return datetime.fromtimestamp(float(ts), timezone.utc).isoformat(timespec="seconds")
    except (TypeError, ValueError, OSError, OverflowError):
        return str(ts)


def _atomic_write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, sort_keys=True)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _json_response(status: int, obj) -> tuple[int, str, bytes]:
    return status, JSON_TYPE, json.dumps(obj).encode("utf-8")


class HomeAssistantBridge:
    """Router and helpers for Roost's Home Assistant API."""

    ROUTES = {
        ("GET", "/api/ha/state"),
        ("GET", "/api/ha/config"),
        ("PUT", "/api/ha/config"),
        ("POST", "/api/ha/config"),
        ("POST", "/api/ha/command"),
        ("POST", "/api/ha/test-webhook"),
        ("GET", "/api/ha/discovery"),
        ("GET", "/snapshot/latest.jpg"),
    }

    def __init__(self, state, db=None, config: dict | None = None, data_dir=None):
        self.state = state
        self.db = db if db is not None else getattr(state, "db", None)
        self.config = config if config is not None else (getattr(state, "cfg", None) or {})
        if data_dir is None:
            data_dir = getattr(state, "data", None) or self.config.get("data_dir") or "."
        self.data_dir = Path(data_dir)
        self.config_path = self.data_dir / "ha_config.json"
        self.controls_path = self.data_dir / "ha_controls.json"
        self.lock = threading.RLock()
        self._ha_config = self._load_ha_config()
        self._controls = self._load_controls()
        self._low_battery_latched = False

    # ------------------------------------------------------------------ routing
    @classmethod
    def handles(cls, method: str, path: str) -> bool:
        path = urlparse(path).path.rstrip("/") or "/"
        return (method.upper(), path) in cls.ROUTES

    def handle(self, method: str, path: str, body: bytes | str | None = None, headers=None) -> tuple[int, str, bytes]:
        """Dispatch a request. Always returns (status, content_type, body_bytes)."""
        method = (method or "GET").upper()
        path = urlparse(path or "/").path
        if len(path) > 1:
            path = path.rstrip("/")
        try:
            if (method, path) not in self.ROUTES:
                known = {p for _, p in self.ROUTES}
                if path in known:
                    return _json_response(405, {"error": "method not allowed"})
                return _json_response(404, {"error": "not found"})
            if path == "/api/ha/state":
                return _json_response(200, self.build_state())
            if path == "/api/ha/config" and method == "GET":
                return _json_response(200, self.public_config())
            if path == "/api/ha/config":
                saved = self.update_config(self._parse_json(body))
                return _json_response(200, {"ok": True, "config": saved})
            if path == "/api/ha/command":
                req = self._parse_json(body)
                if not isinstance(req, dict):
                    raise HAError("command body must be an object")
                result = self.execute_command(req.get("command"), req.get("value"))
                return _json_response(200, result)
            if path == "/api/ha/test-webhook":
                req = self._parse_json(body) if body else {}
                event = "test"
                payload = {"message": "Roost webhook test"}
                if isinstance(req, dict):
                    payload.update({k: v for k, v in req.items() if k != "event_type"})
                result = self.emit_webhook(event, payload, force=True)
                return _json_response(200 if result.get("ok") else 502, result)
            if path == "/api/ha/discovery":
                return _json_response(200, {"messages": self.discovery_payloads()})
            if path == "/snapshot/latest.jpg":
                return self._latest_snapshot()
        except HAError as exc:
            return _json_response(exc.status, {"ok": False, "error": str(exc)})
        except Exception as exc:  # never take the server down
            return _json_response(500, {"ok": False, "error": f"internal error: {type(exc).__name__}"})
        return _json_response(404, {"error": "not found"})

    # Alias used by some callers.
    dispatch = handle

    @staticmethod
    def _parse_json(body):
        if body is None or body == b"" or body == "":
            return {}
        if isinstance(body, (dict, list)):
            return body
        if isinstance(body, bytes):
            try:
                body = body.decode("utf-8")
            except UnicodeDecodeError:
                raise HAError("body must be UTF-8 JSON")
        try:
            return json.loads(body)
        except json.JSONDecodeError:
            raise HAError("invalid json")

    def _latest_snapshot(self) -> tuple[int, str, bytes]:
        snap = None
        getter = getattr(self.state, "latest_snapshot", None)
        if callable(getter):
            try:
                snap = getter()
            except Exception:
                snap = None
        if snap is None:
            folder = self.data_dir / "snapshots"
            if folder.is_dir():
                files = [p for p in folder.glob("*") if p.is_file()]
                if files:
                    snap = max(files, key=lambda p: p.stat().st_mtime)
        if not snap or not Path(snap).is_file():
            return _json_response(404, {"error": "no snapshot"})
        snap = Path(snap)
        ctype = "image/png" if snap.suffix.lower() == ".png" else "image/jpeg"
        return 200, ctype, snap.read_bytes()

    # ------------------------------------------------------------------- config
    def _defaults_from_server(self) -> dict:
        cfg = copy.deepcopy(HA_CONFIG_DEFAULTS)
        for key in ("mqtt_host", "mqtt_port", "mqtt_user", "mqtt_password", "mqtt_prefix", "discovery_prefix"):
            if self.config.get(key) not in (None, ""):
                cfg[key] = self.config[key]
        try:
            cfg["mqtt_port"] = int(cfg["mqtt_port"])
        except (TypeError, ValueError):
            cfg["mqtt_port"] = 1883
        return cfg

    def _load_ha_config(self) -> dict:
        cfg = self._defaults_from_server()
        if self.config_path.is_file():
            try:
                saved = json.loads(self.config_path.read_text(encoding="utf-8"))
                if isinstance(saved, dict):
                    for key in HA_CONFIG_DEFAULTS:
                        if key in saved:
                            cfg[key] = saved[key]
            except Exception:
                pass
        return cfg

    def explicit_config_keys(self) -> list[str]:
        """Keys that were saved through the API (not inherited from server config)."""
        if not self.config_path.is_file():
            return []
        try:
            saved = json.loads(self.config_path.read_text(encoding="utf-8"))
        except Exception:
            return []
        if not isinstance(saved, dict):
            return []
        keys = saved.get("_explicit_keys")
        if isinstance(keys, list):
            return [str(k) for k in keys]
        # Files saved before explicit tracking: honor a saved MQTT host.
        if saved.get("mqtt_host"):
            return [k for k in ("mqtt_host", "mqtt_port", "mqtt_user", "mqtt_password") if k in saved]
        return []

    def ha_config(self) -> dict:
        with self.lock:
            return copy.deepcopy(self._ha_config)

    def public_config(self) -> dict:
        cfg = self.ha_config()
        out = {}
        for key, value in cfg.items():
            if key in SECRET_KEYS:
                out[SECRET_KEYS[key]] = bool(value)
            else:
                out[key] = value
        out["mqtt_configured"] = bool(cfg.get("mqtt_host") or self.config.get("mqtt_host"))
        return out

    def update_config(self, update) -> dict:
        if not isinstance(update, dict):
            raise HAError("config must be an object")
        clean: dict = {}
        for key, value in update.items():
            if key in SECRET_KEYS.values() or key in ("mqtt_configured",):
                continue
            if key not in HA_CONFIG_DEFAULTS:
                raise HAError(f"unknown config key: {key}")
            if key in ("webhook_enabled",):
                clean[key] = _as_bool(value)
            elif key == "webhook_events":
                if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
                    raise HAError("webhook_events must be a list of strings")
                events = []
                for v in value:
                    v = v.strip()
                    if v not in WEBHOOK_EVENTS:
                        raise HAError(f"webhook_events entries must be one of {list(WEBHOOK_EVENTS)}")
                    if v not in events:
                        events.append(v)
                clean[key] = events
            elif key == "low_battery_threshold":
                try:
                    num = int(value)
                except (TypeError, ValueError):
                    raise HAError("low_battery_threshold must be an integer 0-100")
                if not 0 <= num <= 100:
                    raise HAError("low_battery_threshold must be 0-100")
                clean[key] = num
            elif key == "mqtt_port":
                try:
                    num = int(value)
                except (TypeError, ValueError):
                    raise HAError("mqtt_port must be an integer 1-65535")
                if not 1 <= num <= 65535:
                    raise HAError("mqtt_port must be 1-65535")
                clean[key] = num
            elif key == "public_base_url":
                value = "" if value is None else str(value).strip().rstrip("/")
                if value:
                    parsed = urlparse(value)
                    if parsed.scheme not in ("http", "https") or not parsed.netloc:
                        raise HAError("public_base_url must be an http(s) URL")
                clean[key] = value
            elif key == "webhook_url":
                value = "" if value is None else str(value).strip()
                if value:
                    parsed = urlparse(value)
                    if parsed.scheme not in ("http", "https") or not parsed.netloc:
                        raise HAError("webhook_url must be an http(s) URL")
                clean[key] = value
            elif key in SECRET_KEYS:
                if value is None:
                    clean[key] = ""
                elif not isinstance(value, str):
                    raise HAError(f"{key} must be a string")
                else:
                    clean[key] = value
            else:
                if value is None:
                    value = ""
                if not isinstance(value, (str, int)):
                    raise HAError(f"{key} must be a string")
                value = str(value).strip()
                if key in ("mqtt_prefix", "discovery_prefix"):
                    value = value.strip("/")
                    if not value or any(c in value for c in "+# "):
                        raise HAError(f"{key} must be a non-empty topic prefix without +, # or spaces")
                clean[key] = value
        with self.lock:
            self._ha_config.update(clean)
            explicit = set(self.explicit_config_keys()) | set(clean)
            stored = dict(self._ha_config)
            stored["_explicit_keys"] = sorted(explicit)
            _atomic_write_json(self.config_path, stored)
        if any(k.startswith("mqtt_") for k in clean):
            apply = getattr(self.state, "apply_ha_mqtt_config", None)
            if callable(apply):
                try:
                    apply()
                except Exception:
                    pass
        return self.public_config()

    # ----------------------------------------------------------------- controls
    def _load_controls(self) -> dict:
        controls = {
            "magic_pix": False,
            "audible_alarm": False,
            "audible_alarm_updated": None,
            "snapshot_requested": None,
            "sleep_requested_at": None,
            "talk_requested": False,
            "talk_requested_at": None,
            "talk_stopped_at": None,
        }
        if self.controls_path.is_file():
            try:
                saved = json.loads(self.controls_path.read_text(encoding="utf-8"))
                if isinstance(saved, dict):
                    controls.update({k: saved[k] for k in controls if k in saved})
            except Exception:
                pass
        return controls

    def _save_controls(self) -> None:
        _atomic_write_json(self.controls_path, self._controls)

    # -------------------------------------------------------------------- state
    def _status(self) -> dict:
        lock = getattr(self.state, "lock", None)
        status = getattr(self.state, "status", {}) or {}
        if lock is not None:
            with lock:
                return dict(status)
        return dict(status)

    def _settings(self) -> dict:
        lock = getattr(self.state, "lock", None)
        settings = getattr(self.state, "settings", {}) or {}
        if lock is not None:
            with lock:
                return copy.deepcopy(settings)
        return copy.deepcopy(settings)

    def _camera_name(self) -> str:
        return str(self.config.get("camera_name") or "birdfeeder")

    def _base_url(self) -> str:
        saved = ""
        try:
            with self.lock:
                saved = str(self._ha_config.get("public_base_url") or "")
        except Exception:
            saved = ""
        return (saved or str(self.config.get("public_base_url") or "")).rstrip("/")

    def _url(self, path: str) -> str:
        return self._base_url() + path

    def _rtsp_url(self) -> str | None:
        src = str(self.config.get("camera_rtsp_url") or "").strip()
        return src or None

    def build_state(self) -> dict:
        st = self._status()
        settings = self._settings()
        with self.lock:
            controls = dict(self._controls)
            ha_cfg = dict(self._ha_config)

        updated = st.get("updated")
        online = False
        if updated not in (None, ""):
            try:
                online = (time.time() - float(updated)) <= ONLINE_WINDOW_SECONDS
            except (TypeError, ValueError):
                online = False

        hls_enabled = bool(self.config.get("enable_hls")) and bool(self._rtsp_url())
        camera = {
            "name": self._camera_name(),
            "online": online,
            "battery_level": _number(st.get("battery")),
            "is_charging": _truthy(st.get("charging")),
            "charging_mode": st.get("charging_mode"),
            "is_solar": _truthy(st.get("solar")),
            "solar_state": st.get("solar_state"),
            "solar_voltage": _number(st.get("solar_voltage")),
            "wifi_rssi": _number(st.get("rssi")),
            "motion": bool(st.get("motion")),
            "dormancy_active": _truthy(st.get("dormancy")) or bool(getattr(self.state, "camera", None) and self.state.camera.asleep()),
            "sd_used_mb": _number(st.get("sd_used")),
            "sd_free_mb": _number(st.get("sd_free")),
            "sd_total_mb": _number(st.get("sd_total")),
            "wakeup": st.get("wakeup"),
            "last_event": st.get("last_event"),
            "last_seen": _iso(updated),
            "last_seen_ts": _number(updated),
            "rtsp_url": self._rtsp_url(),
            "hls_url": self._url("/hls/index.m3u8") if hls_enabled else None,
            "snapshot_url": self._url("/snapshot/latest.jpg"),
        }

        sleep = settings.get("sleep", {})
        power = settings.get("power", {})
        pir = settings.get("pir", {})
        image = settings.get("image", {})
        settings_out = {
            "sleep": sleep,
            "power": power,
            "pir": pir,
            "sd": settings.get("sd", {}),
            "audio": settings.get("audio", {}),
            "image": image,
            "sleep_plan_enabled": bool(sleep.get("dormancyPlanSwitch")),
            "charge_auto_power_on": bool(power.get("chargeAutoPowerOnSwitch")),
            "charge_auto_power_on_capacity": power.get("chargeAutoPowerOnCapacity"),
            "pir_sensitivity": _PIR_FROM_NATIVE.get(str(pir.get("pirSensitivity", "mid")), "medium"),
            "white_light": self.state.camera.light() if self._camera_ready() else bool(_number(image.get("whiteLight")) or 0),
            "magic_pix": str(image.get("nightVisionMode", 0)) == "1",
            "audible_alarm": bool(controls.get("audible_alarm")),
            "snapshot_requested": controls.get("snapshot_requested"),
            "applied_to_camera": self._camera_ready(),
            "notifications": settings.get("notifications", {"motion": True, "birds": True, "battery": True, "updatedAt": None}),
        }

        now = time.time()
        talk_at = controls.get("talk_requested_at")
        talk_requested = bool(controls.get("talk_requested"))
        if talk_requested:
            try:
                talk_requested = (now - float(talk_at)) <= TALK_REQUEST_TTL_SECONDS
            except (TypeError, ValueError):
                talk_requested = False
        controls_out = {
            "control_link": "connected" if self._camera_ready() else "not_connected",
            "sleep": {
                "last_requested_at": _iso(controls.get("sleep_requested_at")),
                "applied_to_camera": False,
            },
            "talk": {
                "requested": talk_requested,
                "active": False,
                "last_requested_at": _iso(talk_at),
                "last_stopped_at": _iso(controls.get("talk_stopped_at")),
                "applied_to_camera": False,
            },
            "audible_alarm": {"requested": bool(controls.get("audible_alarm")), "applied_to_camera": self._camera_ready()},
        }

        mqtt = getattr(self.state, "mqtt", None)
        mqtt_configured = bool(getattr(mqtt, "enabled", False)) or bool(ha_cfg.get("mqtt_host"))
        return {
            "camera": camera,
            "settings": settings_out,
            "controls": controls_out,
            "birds": self._birds(),
            "integrations": {
                "mqtt_configured": mqtt_configured,
                "webhook_enabled": bool(ha_cfg.get("webhook_enabled")),
                "webhook_configured": bool(ha_cfg.get("webhook_url")),
                "low_battery_threshold": ha_cfg.get("low_battery_threshold"),
                "server_version": SERVER_VERSION,
            },
            "generated": _iso(time.time()),
        }

    def _birds(self) -> dict:
        empty = {
            "today_visits": 0,
            "today_species_count": 0,
            "pending_review_count": 0,
            "last_visit": None,
            "last_bird_species": None,
            "top_species_today": [],
        }
        if self.db is None:
            return empty
        try:
            summary = self.db.summary()
            recent = self.db.list_visits(limit=1)
        except Exception:
            return empty
        today = summary.get("today") or {}
        species = [s for s in (today.get("species") or []) if s.get("species")]
        last = None
        if recent:
            v = recent[0]
            snap = v.get("snapshot_url")
            last = {
                "id": v.get("id"),
                "timestamp": v.get("time") or _iso(v.get("ts")),
                "ts": v.get("ts"),
                "species": v.get("species"),
                "confidence": v.get("confidence"),
                "verified": bool(v.get("verified")),
                "status": v.get("status"),
                "snapshot_url": self._url(snap) if snap else None,
                "clip_url": self._url(v["clip_url"]) if v.get("clip_url") else None,
            }
        return {
            "today_visits": int(today.get("visits") or 0),
            "today_species_count": len(species),
            "pending_review_count": int(summary.get("pending_review") or 0),
            "last_visit": last,
            "last_bird_species": (last or {}).get("species"),
            "top_species_today": species[:5],
        }

    # ----------------------------------------------------------------- commands
    def _camera_ready(self) -> bool:
        """The camera's own connection is up and can work the light, siren and settings."""
        link = getattr(self.state, "camera", None)
        return link is not None and link.controls()

    def _apply_settings(self, update: dict) -> None:
        updater = getattr(self.state, "update_settings", None)
        if callable(updater):
            updater(update)
            return
        from native_features import merge_settings

        lock = getattr(self.state, "lock", None)
        if lock is not None:
            with lock:
                self.state.settings = merge_settings(self.state.settings, update)
        else:
            self.state.settings = merge_settings(self.state.settings, update)

    def execute_command(self, command, value=None) -> dict:
        if not isinstance(command, str) or not command.strip():
            raise HAError("command is required")
        requested_command = command.strip().lower()
        command = COMMAND_ALIASES.get(requested_command, requested_command)
        if requested_command == "talk_start":
            value = "start"
        elif requested_command == "talk_stop":
            value = "stop"
        if command not in COMMANDS:
            raise HAError(f"unknown command: {command}; expected one of {list(COMMANDS)}")

        detail: dict = {}
        applied = command in ("magic_pix", "white_light", "charge_auto_power_on", "pir_sensitivity") and self._camera_ready()
        if command == "audible_alarm":
            if value is None:
                action = "trigger"
            elif isinstance(value, str) and value.strip().lower() in ("trigger", "start", "on", "true", "1", "press", "pressed"):
                action = "trigger"
            elif isinstance(value, str) and value.strip().lower() in ("stop", "off", "false", "0"):
                action = "stop"
            elif isinstance(value, bool):
                action = "trigger" if value else "stop"
            else:
                raise HAError("audible_alarm value must be trigger or stop")
            with self.lock:
                self._controls["audible_alarm"] = action == "trigger"
                self._controls["audible_alarm_updated"] = int(time.time())
                self._save_controls()
            # The siren plays a few seconds by itself; the camera has no way to stop it early.
            applied = action == "trigger" and self._camera_ready() and self.state.camera.press("siren")
            detail = {"action": action}
        elif command == "magic_pix":
            flag = True if value is None else _as_bool(value)
            # Keep one source of truth with the web UI, which toggles nightVisionMode.
            self._apply_settings({"image": {"nightVisionMode": 1 if flag else 0}})
            detail = {"value": flag}
        elif command == "white_light":
            flag = True if value is None else _as_bool(value)
            self._apply_settings({"image": {"whiteLight": 1 if flag else 0}})
            detail = {"value": flag}
        elif command == "dormancy_enabled":
            flag = True if value is None else _as_bool(value)
            self._apply_settings({"sleep": {"dormancyPlanSwitch": flag}})
            detail = {"value": flag}
        elif command == "charge_auto_power_on":
            flag = True if value is None else _as_bool(value)
            self._apply_settings({"power": {"chargeAutoPowerOnSwitch": flag}})
            detail = {"value": flag}
        elif command == "pir_sensitivity":
            level = str(value or "").strip().lower()
            if level not in _PIR_TO_NATIVE:
                raise HAError("pir_sensitivity must be low, medium, or high")
            native = _PIR_TO_NATIVE[level]
            self._apply_settings({"pir": {"pirSensitivity": native}})
            detail = {"value": _PIR_FROM_NATIVE[native]}
        elif command == "record_snapshot":
            with self.lock:
                self._controls["snapshot_requested"] = int(time.time())
                self._save_controls()
            detail = {"snapshot_url": self._url("/snapshot/latest.jpg"), "requested": True}
        elif command == "publish_discovery":
            detail = self.publish_discovery()
        elif command == "sleep_now":
            if value is not None and not (isinstance(value, str) and value.strip().upper() in ("PRESS", "ON", "TRUE", "1", "")) and value is not True:
                raise HAError("sleep_now does not take a value")
            with self.lock:
                self._controls["sleep_requested_at"] = int(time.time())
                self._save_controls()
            link = getattr(self.state, "camera", None)
            applied = link is not None and link.sleep_now()
            # Requesting sleep never changes dormancy_active; only camera telemetry does.
            detail = {"requested_at": _iso(self._controls.get("sleep_requested_at"))}
        elif command == "two_way_audio":
            if value is None:
                action = "start"
            elif isinstance(value, bool):
                action = "start" if value else "stop"
            elif isinstance(value, str) and value.strip().lower() in ("start", "on", "true", "1", "press"):
                action = "start"
            elif isinstance(value, str) and value.strip().lower() in ("stop", "off", "false", "0", "release"):
                action = "stop"
            else:
                raise HAError("two_way_audio value must be start or stop")
            with self.lock:
                if action == "start":
                    self._controls["talk_requested"] = True
                    self._controls["talk_requested_at"] = int(time.time())
                else:
                    self._controls["talk_requested"] = False
                    self._controls["talk_stopped_at"] = int(time.time())
                self._save_controls()
            detail = {"action": action, "active": False}

        result = {
            "ok": True,
            "command": command,
            "applied_to_camera": applied,
            "detail": detail,
            "state": self.build_state(),
        }
        if command in ("sleep_now", "two_way_audio", "audible_alarm") and not applied:
            result["delivery"] = "recorded_only"
            result["message"] = CONTROL_LINK_MESSAGE
        if requested_command != command:
            result["requested_command"] = requested_command
        return result

    # ------------------------------------------------------------------ webhook
    def emit_webhook(self, event_type: str, payload: dict | None = None, *, force: bool = False) -> dict:
        """POST an event to the configured Home Assistant webhook.

        Never raises on network errors. Returns a small result dict.
        """
        cfg = self.ha_config()
        url = str(cfg.get("webhook_url") or "")
        if not url:
            return {"ok": False, "sent": False, "event_type": event_type, "error": "webhook_url not configured"}
        if not force:
            if not cfg.get("webhook_enabled"):
                return {"ok": False, "sent": False, "event_type": event_type, "skipped": "webhook disabled"}
            if event_type not in (cfg.get("webhook_events") or []):
                return {"ok": False, "sent": False, "event_type": event_type, "skipped": "event not enabled"}
        body = {
            "event_type": event_type,
            "source": "roost",
            "camera": self._camera_name(),
            "timestamp": _iso(time.time()),
            "data": payload or {},
        }
        data = json.dumps(body).encode("utf-8")
        req = urllib.request.Request(url, data=data, method="POST")
        req.add_header("Content-Type", "application/json")
        req.add_header("User-Agent", f"Roost/{SERVER_VERSION}")
        token = str(cfg.get("webhook_token") or "")
        if token:
            req.add_header("Authorization", f"Bearer {token}")
        try:
            with urllib.request.urlopen(req, timeout=WEBHOOK_TIMEOUT_SECONDS) as resp:
                status = getattr(resp, "status", None) or resp.getcode()
            return {"ok": 200 <= int(status) < 300, "sent": True, "event_type": event_type, "status": int(status)}
        except urllib.error.HTTPError as exc:
            return {"ok": False, "sent": True, "event_type": event_type, "status": exc.code, "error": f"HTTP {exc.code}"}
        except Exception as exc:
            return {"ok": False, "sent": False, "event_type": event_type, "error": type(exc).__name__}

    def notify_event(self, event: dict) -> list[dict]:
        """Forward a camera event dict (as passed to State.record_event) to webhooks."""
        results = []
        if not isinstance(event, dict):
            return results
        kind = str(event.get("event") or event.get("type") or "").lower()
        if kind in ("pir", "motion", "pir_wake", "bird", "visit"):
            results.append(self.emit_webhook("motion", {"event": kind}))
        battery = event.get("battery", event.get("batteryLevel"))
        level = _number(battery)
        if level is not None:
            threshold = self.ha_config().get("low_battery_threshold", 20)
            if level <= float(threshold):
                if not self._low_battery_latched:
                    self._low_battery_latched = True
                    results.append(self.emit_webhook("low_battery", {"battery_level": level, "threshold": threshold}))
            else:
                self._low_battery_latched = False
        return results

    def notify_visit(self, visit: dict | None) -> dict | None:
        """Forward a bird visit dict (as returned by VisitDB) to the webhook."""
        if not visit:
            return None
        snap = visit.get("snapshot_url")
        return self.emit_webhook("bird_visit", {
            "id": visit.get("id"),
            "timestamp": visit.get("time") or _iso(visit.get("ts")),
            "species": visit.get("species"),
            "confidence": visit.get("confidence"),
            "verified": bool(visit.get("verified")),
            "snapshot_url": self._url(snap) if snap else None,
        })

    # --------------------------------------------------------------------- mqtt
    def _topics(self) -> tuple[str, str, str]:
        cfg = self.ha_config()
        prefix = str(cfg.get("mqtt_prefix") or self.config.get("mqtt_prefix") or "roost").strip("/")
        discovery = str(cfg.get("discovery_prefix") or self.config.get("discovery_prefix") or "homeassistant").strip("/")
        return prefix, discovery, f"{prefix}/{self._camera_name()}"

    def command_topics(self) -> list[str]:
        _, _, base = self._topics()
        return [f"{base}/command", f"{base}/set/#"]

    def discovery_payloads(self) -> list[dict]:
        prefix, discovery, _ = self._topics()
        return build_ha_discovery_payloads(
            self._camera_name(),
            mqtt_prefix=prefix,
            discovery_prefix=discovery,
            snapshot_url=self._url("/snapshot/latest.jpg"),
        )

    def publish_discovery(self) -> dict:
        mqtt = getattr(self.state, "mqtt", None)
        if mqtt is None or not getattr(mqtt, "enabled", False):
            return {"published": 0, "mqtt_configured": False}
        count = 0
        for msg in self.discovery_payloads():
            try:
                if mqtt.publish(msg["topic"], json.dumps(msg["payload"]), retain=True):
                    count += 1
            except Exception:
                pass
        self.publish_mqtt_state()
        return {"published": count, "mqtt_configured": True}

    def mqtt_state_messages(self) -> list[tuple[str, str]]:
        """Retained state messages matching the enhanced discovery topics."""
        _, _, base = self._topics()
        s = self.build_state()
        cam, st, birds = s["camera"], s["settings"], s["birds"]

        def onoff(v):
            return None if v is None else ("ON" if v else "OFF")

        values = {
            "motion": onoff(cam["motion"]),
            "battery": cam["battery_level"],
            "charging": onoff(cam["is_charging"]),
            "rssi": cam["wifi_rssi"],
            "dormancy": onoff(cam["dormancy_active"]),
            "solar": onoff(cam["is_solar"]),
            "solar_voltage": cam["solar_voltage"],
            "charging_mode": cam["charging_mode"],
            "sd_free": cam["sd_free_mb"],
            "sd_used": cam["sd_used_mb"],
            "online": onoff(cam["online"]),
            "last_bird_species": birds.get("last_bird_species") or "none",
            "today_bird_visits": birds.get("today_visits"),
            "pending_bird_reviews": birds.get("pending_review_count"),
            "today_bird_species": birds.get("today_species_count"),
            "white_light": onoff(st["white_light"]),
            "magic_pix": onoff(st["magic_pix"]),
            "dormancy_plan": onoff(st["sleep_plan_enabled"]),
            "charge_auto_power_on": onoff(st["charge_auto_power_on"]),
            "pir_sensitivity": st["pir_sensitivity"],
        }
        return [(f"{base}/{k}", str(v)) for k, v in values.items() if v is not None]

    def publish_mqtt_state(self) -> int:
        mqtt = getattr(self.state, "mqtt", None)
        if mqtt is None or not getattr(mqtt, "enabled", False):
            return 0
        count = 0
        for topic, payload in self.mqtt_state_messages():
            try:
                if mqtt.publish(topic, payload, retain=True):
                    count += 1
            except Exception:
                pass
        snap_getter = getattr(self.state, "latest_snapshot", None)
        if callable(snap_getter):
            try:
                snap = snap_getter()
                if snap and Path(snap).is_file():
                    _, _, base = self._topics()
                    mqtt.publish(f"{base}/snapshot", Path(snap).read_bytes(), retain=True)
            except Exception:
                pass
        return count

    def handle_mqtt_command(self, topic: str, payload: bytes | str) -> dict | None:
        """Apply an inbound MQTT command.

        Accepts ``<base>/command`` with JSON ``{"command": ..., "value": ...}``
        or a bare command name, and ``<base>/set/<command>`` with a plain value
        (ON/OFF, low/medium/high, PRESS, trigger/stop) as published by Home
        Assistant MQTT switch/select/button entities.

        Returns the command result, or None if the topic is not a command topic.
        """
        _, _, base = self._topics()
        topic = str(topic or "")
        if isinstance(payload, bytes):
            text = payload.decode("utf-8", errors="replace")
        else:
            text = str(payload or "")
        text = text.strip()
        command = None
        value = None
        if topic == f"{base}/command":
            if text.startswith("{"):
                try:
                    obj = json.loads(text)
                except json.JSONDecodeError:
                    obj = None
                if isinstance(obj, dict):
                    command = obj.get("command")
                    value = obj.get("value")
            else:
                command = text
        elif topic.startswith(f"{base}/set/"):
            command = topic[len(f"{base}/set/"):]
            if text.startswith("{"):
                try:
                    obj = json.loads(text)
                    value = obj.get("value") if isinstance(obj, dict) else obj
                except json.JSONDecodeError:
                    value = text
            else:
                value = text if text != "" else None
        else:
            return None
        try:
            result = self.execute_command(command, value)
        except HAError as exc:
            result = {"ok": False, "command": command, "error": str(exc)}
        mqtt = getattr(self.state, "mqtt", None)
        if mqtt is not None and getattr(mqtt, "enabled", False):
            try:
                mqtt.publish(f"{base}/command/result", json.dumps({
                    k: result.get(k) for k in ("ok", "command", "error", "applied_to_camera") if k in result
                }), retain=False)
            except Exception:
                pass
            if result.get("ok"):
                self.publish_mqtt_state()
        return result


def build_ha_discovery_payloads(
    camera_name: str,
    mqtt_prefix: str = "roost",
    discovery_prefix: str = "homeassistant",
    snapshot_url: str | None = None,
) -> list[dict]:
    """Enhanced Home Assistant MQTT discovery messages.

    Returns a list of ``{"topic", "payload", "retain"}`` dicts covering camera
    telemetry, bird feeder sensors, and command entities (switches, select,
    buttons). Unique IDs use a ``roost_`` prefix so they do not collide with
    the legacy discovery entities published by ``State.publish_discovery``.
    """
    camera_name = str(camera_name or "birdfeeder")
    prefix = str(mqtt_prefix or "roost").strip("/")
    discovery = str(discovery_prefix or "homeassistant").strip("/")
    base = f"{prefix}/{camera_name}"
    device = {
        "identifiers": [f"roost_{camera_name}"],
        "name": f"Roost {camera_name}",
        "manufacturer": "Roost",
        "model": "VicoHome CG625-BD2-W5K1",
    }
    availability = {"availability_topic": f"{base}/online", "payload_available": "ON", "payload_not_available": "OFF"}

    entities: list[tuple[str, str, dict]] = [
        ("binary_sensor", "motion", {"name": "Motion", "device_class": "motion"}),
        ("binary_sensor", "online", {"name": "Camera online", "device_class": "connectivity"}),
        ("sensor", "battery", {"name": "Battery", "device_class": "battery", "unit_of_measurement": "%", "state_class": "measurement"}),
        ("binary_sensor", "charging", {"name": "Charging", "device_class": "battery_charging"}),
        ("sensor", "charging_mode", {"name": "Charging mode", "entity_category": "diagnostic"}),
        ("binary_sensor", "solar", {"name": "Solar charging"}),
        ("sensor", "solar_voltage", {"name": "Solar voltage", "device_class": "voltage", "unit_of_measurement": "V", "state_class": "measurement"}),
        ("sensor", "rssi", {"name": "Wi-Fi RSSI", "device_class": "signal_strength", "unit_of_measurement": "dBm", "state_class": "measurement", "entity_category": "diagnostic"}),
        ("binary_sensor", "dormancy", {"name": "Sleep / dormancy active"}),
        ("sensor", "sd_free", {"name": "SD free", "unit_of_measurement": "MB", "state_class": "measurement", "entity_category": "diagnostic"}),
        ("sensor", "sd_used", {"name": "SD used", "unit_of_measurement": "MB", "state_class": "measurement", "entity_category": "diagnostic"}),
        # Bird feeder sensors
        ("sensor", "last_bird_species", {"name": "Last bird species", "icon": "mdi:bird"}),
        ("sensor", "today_bird_visits", {"name": "Today's bird visits", "icon": "mdi:bird", "state_class": "total"}),
        ("sensor", "today_bird_species", {"name": "Bird species today", "icon": "mdi:counter", "state_class": "measurement"}),
        ("sensor", "pending_bird_reviews", {"name": "Pending bird reviews", "icon": "mdi:clipboard-alert-outline", "state_class": "measurement"}),
        ("camera", "snapshot", {"name": "Snapshot"}),
        # Command entities (bidirectional)
        ("switch", "white_light", {"name": "White light", "icon": "mdi:light-flood-down",
                                  "command_topic": f"{base}/set/white_light", "payload_on": "ON", "payload_off": "OFF"}),
        ("switch", "magic_pix", {"name": "MagicPix color night vision", "icon": "mdi:weather-night",
                                "command_topic": f"{base}/set/magic_pix", "payload_on": "ON", "payload_off": "OFF"}),
        ("switch", "dormancy_plan", {"name": "Night sleep schedule", "icon": "mdi:sleep",
                                    "command_topic": f"{base}/set/dormancy_enabled", "payload_on": "ON", "payload_off": "OFF"}),
        ("switch", "charge_auto_power_on", {"name": "Auto power-on at full charge", "icon": "mdi:battery-charging-high",
                                           "command_topic": f"{base}/set/charge_auto_power_on", "payload_on": "ON", "payload_off": "OFF"}),
        ("select", "pir_sensitivity", {"name": "PIR sensitivity", "icon": "mdi:motion-sensor",
                                      "command_topic": f"{base}/set/pir_sensitivity", "options": list(PIR_OPTIONS)}),
        ("button", "audible_alarm", {"name": "Audible alarm", "icon": "mdi:alarm-bell",
                                    "command_topic": f"{base}/set/audible_alarm", "payload_press": "trigger"}),
        ("button", "sleep_now", {"name": "Sleep now", "icon": "mdi:sleep",
                                 "command_topic": f"{base}/set/sleep_now", "payload_press": "PRESS"}),
        ("button", "record_snapshot", {"name": "Record snapshot", "icon": "mdi:camera",
                                      "command_topic": f"{base}/set/record_snapshot", "payload_press": "PRESS"}),
        ("button", "publish_discovery", {"name": "Publish MQTT discovery", "icon": "mdi:broadcast",
                                        "command_topic": f"{base}/set/publish_discovery", "payload_press": "PRESS",
                                        "entity_category": "config"}),
    ]

    messages = []
    for component, object_id, extra in entities:
        payload = {
            "name": extra["name"],
            "unique_id": f"roost_{camera_name}_{object_id}",
            "object_id": f"roost_{camera_name}_{object_id}",
            "device": device,
        }
        if component == "camera":
            payload["topic"] = f"{base}/snapshot"
        elif component == "button":
            pass
        else:
            payload["state_topic"] = f"{base}/{object_id}"
        if component not in ("button",):
            payload.update(availability)
        for k, v in extra.items():
            if k != "name":
                payload[k] = v
        messages.append({
            "topic": f"{discovery}/{component}/{camera_name}/roost_{object_id}/config",
            "payload": payload,
            "retain": True,
        })
    return messages
