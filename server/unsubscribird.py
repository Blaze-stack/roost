"""un-subscribird integration for the local camera server.

Live un-subscribird 0.31.0 collects visits from the Vicohome MQTT bridge:

  <bridge_topic>/<serial>/image  newest snapshot JPEG, published just before last
  <bridge_topic>/<serial>/last   newest visit JSON, retained by the bridge
  <bridge_topic>/<serial>/today  today's summary

bridge_topic on the live add-on is vicohome_mqtt.

A visit record needs trace_id ([A-Za-z0-9_-]{1,64}) and timestamp.
Clips are not uploaded over HTTP. un-subscribird downloads clip_url only when it
matches /local(/[A-Za-z0-9_-]+)+.mp4, and it fetches that path from Home Assistant.
This module therefore does not claim a clip was delivered unless a matching
Home Assistant /local path is configured. Forwarding is off by default so the
stock vicohome_mqtt bridge is not duplicated.

Read-only status uses /healthz and /api/public/day.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

TRACE_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")
CLIP_URL_RE = re.compile(r"/local(/[A-Za-z0-9_-]+)+\.mp4")
TZ_NAME = os.environ.get("VICO_TIMEZONE", "UTC")
try:
    TZ = ZoneInfo(TZ_NAME)
except Exception:
    TZ = ZoneInfo("UTC")

DEFAULTS = {
    "unsubscribird_url": "",
    "unsubscribird_public_url": "",
    "unsubscribird_bridge_topic": "vicohome_mqtt",
    "unsubscribird_serial": "",
    "unsubscribird_forward": False,
    "unsubscribird_clip_url": "",
}


def _truthy(value) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ("1", "true", "yes", "on")


class Unsubscribird:
    def __init__(self, cfg: dict, mqtt, data_dir: Path):
        self.cfg = cfg
        self.mqtt = mqtt
        self.data_dir = Path(data_dir)
        self.lock = threading.Lock()
        self.forwarded: list[dict] = []
        self._cache = None
        self._cache_at = 0.0
        self.state_path = self.data_dir / "unsubscribird_forwarded.json"
        if self.state_path.is_file():
            try:
                loaded = json.loads(self.state_path.read_text(encoding="utf-8"))
                if isinstance(loaded, list):
                    self.forwarded = loaded[-200:]
            except Exception:
                self.forwarded = []

    @property
    def forward_enabled(self) -> bool:
        return _truthy(self.cfg.get("unsubscribird_forward", False))

    def public_config(self) -> dict:
        return {
            "url": self.cfg.get("unsubscribird_url"),
            "public_url": self.cfg.get("unsubscribird_public_url"),
            "bridge_topic": self.cfg.get("unsubscribird_bridge_topic"),
            "serial": self.cfg.get("unsubscribird_serial"),
            "forward": self.forward_enabled,
            "clip_url": self.cfg.get("unsubscribird_clip_url") or "",
            "mqtt_configured": bool(self.cfg.get("mqtt_host")),
            "forward_default": False,
            "clip_delivery": (
                "un-subscribird downloads clips only from Home Assistant paths matching "
                "/local/<folder>/<name>.mp4. A clip stored on this server is not fetched "
                "unless unsubscribird_clip_url is set to such a Home Assistant path."
            ),
        }

    def _get_json(self, path: str, timeout: float = 1.5) -> tuple[int, object]:
        base = str(self.cfg.get("unsubscribird_url") or "").rstrip("/")
        if not base:
            return 0, {"error": "unsubscribird_url is not configured"}
        req = urllib.request.Request(base + path, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
                try:
                    return resp.status, json.loads(raw.decode("utf-8"))
                except Exception:
                    return resp.status, raw.decode("utf-8", "replace")[:300]
        except urllib.error.HTTPError as exc:
            return exc.code, {"error": exc.reason}
        except Exception as exc:
            return 0, {"error": str(exc)}

    def status(self) -> dict:
        if self._cache and time.time() - self._cache_at < 20:
            return self._cache
        code, health = self._get_json("/healthz")
        day_code, day = self._get_json("/api/public/day")
        visits = []
        counts = {}
        if isinstance(day, dict):
            counts = day.get("counts") or {}
            for item in day.get("visits") or []:
                if isinstance(item, dict):
                    visits.append({
                        "trace_id": item.get("trace_id"),
                        "ts": item.get("ts"),
                        "species": item.get("species"),
                        "also": item.get("also") or [],
                        "clip": item.get("clip"),
                    })
        with self.lock:
            forwarded = list(self.forwarded[-20:])
        result = {
            "reachable": code == 200,
            "health_status": code,
            "health": health,
            "visits_status": day_code,
            "day": day.get("day") if isinstance(day, dict) else None,
            "counts": counts,
            "visits": visits[:30],
            "config": self.public_config(),
            "forwarded": forwarded,
            "link": self.cfg.get("unsubscribird_public_url"),
        }
        self._cache = result
        self._cache_at = time.time()
        return result

    def visits(self) -> dict:
        status = self.status()
        return {
            "day": status["day"],
            "counts": status["counts"],
            "visits": status["visits"],
            "link": status["link"],
            "reachable": status["reachable"],
        }

    def _trace(self, event: dict, fallback: str) -> str:
        raw = str(event.get("trace_id") or event.get("traceId") or fallback)
        cleaned = re.sub(r"[^A-Za-z0-9_-]", "", raw)[:64]
        if not cleaned or not TRACE_RE.fullmatch(cleaned):
            cleaned = "local" + str(int(time.time()))
        return cleaned

    def build_visit(self, event: dict, clip_name: str | None = None) -> dict:
        now = time.time()
        ts = event.get("timestamp")
        try:
            ts = float(ts) if ts is not None else now
        except (TypeError, ValueError):
            ts = now
        trace = self._trace(event, clip_name or f"local{int(now * 1000)}")
        if clip_name:
            trace = self._trace({"trace_id": event.get("trace_id") or Path(clip_name).stem}, trace)
        when = datetime.fromtimestamp(ts, TZ).isoformat(timespec="seconds")
        rec = {
            "trace_id": trace,
            "timestamp": ts,
            "time": event.get("time") or when,
            "bird": event.get("bird") or "Unidentified",
            "serial": self.cfg.get("unsubscribird_serial"),
        }
        clip_url = str(event.get("clip_url") or self.cfg.get("unsubscribird_clip_url") or "")
        if clip_url and CLIP_URL_RE.fullmatch(clip_url):
            rec["clip_url"] = clip_url
        return rec

    def forward(self, event: dict, snapshot: bytes | None = None, clip_name: str | None = None) -> dict:
        rec = self.build_visit(event, clip_name)
        result = {
            "trace_id": rec["trace_id"],
            "forwarded": False,
            "reason": "",
            "topics": [],
            "clip_url_included": "clip_url" in rec,
            "clip_fetched_by_unsubscribird": False,
        }
        if not self.forward_enabled:
            result["reason"] = "forwarding disabled while stock vicohome_mqtt is active"
            return result
        if not self.mqtt.enabled:
            result["reason"] = "mqtt is not configured"
            return result
        if not self.cfg.get("unsubscribird_serial"):
            result["reason"] = "unsubscribird_serial is not configured"
            return result
        with self.lock:
            if any(item.get("trace_id") == rec["trace_id"] and item.get("forwarded") for item in self.forwarded):
                result["reason"] = "already forwarded"
                return result
        serial = self.cfg.get("unsubscribird_serial")
        base = str(self.cfg.get("unsubscribird_bridge_topic") or "vicohome_mqtt").rstrip("/")
        topics = []
        ok = True
        if snapshot:
            topic = f"{base}/{serial}/image"
            if self.mqtt.publish(topic, snapshot, retain=False):
                topics.append(topic)
            else:
                ok = False
        topic = f"{base}/{serial}/last"
        # Not retained: a retained publish would replace the bridge's retained last visit.
        if self.mqtt.publish(topic, json.dumps(rec), retain=False):
            topics.append(topic)
        else:
            ok = False
        result["topics"] = topics
        result["forwarded"] = ok and bool(topics)
        result["reason"] = "published" if result["forwarded"] else "mqtt publish failed"
        if result["forwarded"] and "clip_url" in rec:
            result["clip_fetched_by_unsubscribird"] = None
            result["note"] = "clip_url points at Home Assistant /local; fetch happens inside un-subscribird"
        elif clip_name:
            result["note"] = "clip stayed on the local server; un-subscribird cannot download it from here"
        record = {
            "trace_id": rec["trace_id"],
            "time": rec["time"],
            "forwarded": result["forwarded"],
            "reason": result["reason"],
            "clip": clip_name,
            "at": int(time.time()),
        }
        with self.lock:
            self.forwarded.append(record)
            self.forwarded = self.forwarded[-200:]
            self.state_path.write_text(json.dumps(self.forwarded, indent=2), encoding="utf-8")
        return result
