"""One Unit per camera: its connection, live video, settings and what it last reported.

The first camera keeps its files where they have always been, directly in the data folder. Each
other one has a folder of its own, cameras/<id>/, and a key of its own, so Roost can tell from a
signature which camera is calling. Pictures and recordings of all cameras share the same library;
those of the other cameras carry the camera's id in front of the file name.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

from camera import CameraLink
from card import Card
from live import CAMERA, LiveStream
import night
from native_features import default_settings, may_sleep, merge_settings
from recorder import Recorder

MAIN = "main"
EMBLEMS = ("feeder", "house", "bath", "hummingbird")  # drawn by static/app.js
COLORS = ("slate", "teal", "red", "blue", "gold")
MAX_CAMERAS = 12
STATUS = ("motion", "battery", "charging", "charging_mode", "solar", "solar_state", "solar_voltage", "dormancy", "sd_total", "sd_used",
          "sd_free", "rssi", "wakeup", "last_event", "updated")


class Unit:
    def __init__(self, state, uid: str, data: Path, cfg: dict):
        self.state, self.id, self.data = state, uid, Path(data)
        for folder in ("", "hls"):
            (self.data / folder).mkdir(parents=True, exist_ok=True)
        self.status = {**dict.fromkeys(STATUS), "motion": False}
        self.live = LiveStream(cfg, self.data)
        self.link = CameraLink(self.data)
        self.card = Card(self)
        self.recorder = Recorder(self)
        self.moves = 0  # what the motion sensor's counter said last
        self.moved = 0.0
        self.expecting = 0.0  # since when a recording from the card should be on its way
        self.no_clip = 0  # how often motion has woken it since its card last gave a good recording
        self.settings_path = self.data / "settings.json"
        self.settings = default_settings()
        self._load_settings()
        link, live, zone = self.link, self.live, str(state.cfg.get("timezone") or "")
        link.saver = lambda: may_sleep(self.settings, time.time(), zone)
        link.night_ends = lambda now: night.ends(link.saved.get("night"), now, state.db.tz, getattr(getattr(state, "garden", None), "place", None))
        link.rests_until = lambda: self.moved + state.power.pause(self) if self.moved else 0.0
        link.watched = live.wanted
        link.people = live.seen_by_people
        link.card = self.card
        live.direct = lambda: f"rtsp://{link.info['ip']}/MainStream" if link.info.get("ip") and link.online() else ""
        link.big_picture = lambda: self.settings["image"].get("videoResolution") != "mid" and (
            link.via != "tunnel" or link.saved.get("live_quality") == "high")
        link.motion = lambda: self.settings["pir"].get("pirSensor", True) is not False
        link.lan_needed = lambda: live.url() != "camera"
        live.sound = lambda: self.settings["audio"].get("liveAudioToggleOn", True) is not False

    @property
    def main(self) -> bool:
        return self.id == MAIN

    @property
    def key(self) -> str:
        """What visits and events call this camera."""
        return str(self.state.cfg.get("camera_name") or "birdfeeder") if self.main else self.id

    @property
    def prefix(self) -> str:
        """In front of the names of its pictures and recordings."""
        return "" if self.main else self.id + "-"

    def owns(self, name: str) -> bool:
        return name.startswith(self.prefix) if self.prefix else not re.match(r"cam\d+-", name)

    def start(self) -> None:
        self.live.start()
        self.link.start()

    def stop(self) -> None:
        self.recorder.cancel()
        self.link.stop()
        self.live.stop()

    # ---- settings --------------------------------------------------------------

    def _load_settings(self) -> None:
        if not self.settings_path.is_file():
            return
        try:
            saved = json.loads(self.settings_path.read_text(encoding="utf-8"))
        except (ValueError, UnicodeDecodeError):
            saved = None
            self._quarantine()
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
            self._quarantine()

    def _quarantine(self) -> None:
        """Keep an unreadable settings file for inspection instead of overwriting it."""
        try:
            bad = self.settings_path.with_name("settings.json.bad")
            self.settings_path.replace(bad)
            print(f"roost: settings.json was unreadable, kept as {bad.name}", flush=True)
        except OSError as exc:
            print(f"roost: could not set the unreadable settings.json aside: {exc}", flush=True)

    # ---- what the camera saw --------------------------------------------------------

    def seconds(self, group: str, name: str, default: int) -> int:
        try:
            return int(str(self.settings[group][name]).rstrip("s"))
        except (KeyError, ValueError):
            return default

    def take_over_live(self, report: dict) -> None:
        """Live video that Roost fetched from the camera's address now comes through the camera's own
        connection, so that it can sleep in between."""
        m = re.match(r"rtsps?://(?:[^@/]*@)?([^:/]+)", self.live.url())
        if m and report.get("ip") == m[1] and "can_sleep" in report:
            self.live.update({"url": CAMERA, "enabled": self.live.enabled()})


class Units:
    """All cameras. The list is in cameras.json."""

    def __init__(self, state):
        self.state, self.path = state, state.data / "cameras.json"
        self.names: dict[str, str] = {}
        self.emblems: dict[str, dict] = {}
        ids: list[str] = []
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8"))
            for item in saved["cameras"]:
                uid, name = str(item["id"]), self.clean_name(item["name"])
                if uid == MAIN or re.fullmatch(r"cam\d{1,4}", uid):
                    self.names[uid] = name
                    if item.get("emblem"):
                        self.emblems[uid] = self.clean_emblem(item["emblem"])
                    ids += [uid] if uid != MAIN else []
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError) as exc:
            print(f"roost: ignoring unreadable cameras.json: {exc}", flush=True)
        self.all = {MAIN: Unit(state, MAIN, state.data, state.cfg)}
        for uid in ids:
            self.all[uid] = self._make(uid)
        self.running = False

    def _make(self, uid: str) -> Unit:
        return Unit(self.state, uid, self.state.data / "cameras" / uid, {"camera_rtsp_url": CAMERA, "enable_hls": True})

    @staticmethod
    def clean_name(value) -> str:
        name = re.sub(r"[\x00-\x1f\x7f]", "", str(value or "")).strip()[:40]
        if not name:
            raise ValueError("give the camera a name")
        return name

    def _save(self) -> None:
        tmp = self.path.with_name("cameras.json.tmp")
        tmp.write_text(json.dumps({"cameras": [{"id": k, "name": v, **({"emblem": self.emblems[k]} if k in self.emblems else {})} for k, v in self.names.items()]}, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)

    def name(self, unit: Unit) -> str:
        return self.names.get(unit.id) or ("Bird Feeder" if unit.main else unit.id)

    def start(self) -> None:
        self.running = True
        for unit in self.all.values():
            unit.start()

    def stop(self) -> None:
        for unit in self.all.values():
            unit.stop()

    def add(self, name) -> Unit:
        name = self.clean_name(name)
        if len(self.all) >= MAX_CAMERAS:
            raise ValueError(f"Roost can look after {MAX_CAMERAS} cameras")
        # An id is never used twice: old recordings keep the one they were made with.
        folder = self.state.data / "cameras"
        taken = [int(p.name[3:]) for p in folder.glob("cam*") if p.name[3:].isdigit()] if folder.is_dir() else []
        uid = f"cam{max([1, *taken, *(int(u[3:]) for u in self.all if u != MAIN)]) + 1}"
        unit = self._make(uid)
        self.all[uid], self.names[uid] = unit, name
        self._save()
        if self.running:
            unit.start()
        return unit

    @staticmethod
    def clean_emblem(value) -> dict:
        value = value if isinstance(value, dict) else {}
        if value.get("kind") not in EMBLEMS or value.get("color") not in COLORS:
            raise ValueError(f"an emblem has a kind ({', '.join(EMBLEMS)}) and a color ({', '.join(COLORS)})")
        return {"kind": value["kind"], "color": value["color"]}

    def set_emblem(self, uid: str, value) -> None:
        unit = self.all[uid]
        self.emblems[uid] = self.clean_emblem(value)
        self.names.setdefault(uid, self.name(unit))
        self._save()

    def rename(self, uid: str, name) -> None:
        self.names[self.all[uid].id] = self.clean_name(name)
        self._save()

    def remove(self, uid: str) -> None:
        """Forget a camera and its key. Its recordings stay in the library."""
        if uid == MAIN:
            raise ValueError("the first camera cannot be removed")
        unit = self.all.pop(uid)
        self.names.pop(uid, None)
        self.emblems.pop(uid, None)
        self._save()
        unit.stop()
        (unit.data / "camera.json").unlink(missing_ok=True)

    def find(self, check) -> Unit | None:
        return next((u for u in list(self.all.values()) if check(u)), None)

    def by_key(self, key) -> Unit | None:
        return self.find(lambda u: key in (u.key, u.id))

    def list(self) -> list[dict]:
        out = []
        for u in list(self.all.values()):
            d = u.link.describe()
            out.append({"id": u.id, "key": u.key, "name": self.name(u), "emblem": self.emblems.get(u.id) or {"kind": EMBLEMS[0], "color": COLORS[0]}, "paired": d["paired"], "online": d["online"],
                        "sleep": d["sleep"]["state"], "live": u.live.state, "battery": u.status["battery"], "charging": u.status["charging"]})
        return out
