"""What goes on around the feeder: the weather, and what is in it.

Weather comes from Open-Meteo (https://open-meteo.com, free, no account), and only when a place has been chosen,
because it means telling that service roughly where the feeder is. The coordinates are rounded to about a kilometer.

Seed is counted in birds: every refill that is noted says how much was left, and the birds since the one before tell
how many a full feeder feeds. From then on Roost knows about how full each feeder is, and says so before it is empty.
"""
from __future__ import annotations

import json
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

from animals import ANIMALS

SCHEMA = """
CREATE TABLE IF NOT EXISTS weather (hour INTEGER PRIMARY KEY, temp REAL, rain REAL, snow REAL, wind REAL, cloud REAL);
CREATE TABLE IF NOT EXISTS feeder_log (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, camera TEXT NOT NULL DEFAULT '', what TEXT NOT NULL, seed TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS feeder_log_ts ON feeder_log(ts);
"""
KINDS = {"refill": "Refilled", "empty": "Ran empty", "clean": "Cleaned", "note": "Note"}
SEEDS = ["Black oil sunflower", "Safflower", "Mixed seed", "Nyjer", "Peanuts", "Suet", "Mealworms", "Cracked corn", "Nectar"]
EVERY = 3600
FILLS = 6  # so many of the latest fills say how long one lasts
FEW = 10  # birds a fill has to have fed to say anything
LOW = (10, 15, 20, 25, 30, 40, 50)  # percent left at which somebody may want to know
QUIET_SHARE = 0.35  # visits below this share of what is usual after a refill: it may be empty
DAY = 86400


def _get(url: str) -> dict:
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Roost"}), timeout=20) as r:
        return json.loads(r.read(4 * 1024 * 1024))


class Garden:
    def __init__(self, state, get=_get):
        self.state, self.db, self.get = state, state.db, get
        self.path = Path(state.data) / "garden.json"
        self.lock = threading.Lock()
        self.place: dict = {}
        self.fahrenheit = True
        self.last, self.error = 0.0, ""
        self.told_empty = 0.0
        self.feeds = list(SEEDS)  # what there is to choose from
        self.low = 20
        self.lasts: dict[str, int] = {}  # camera -> how many birds a fill lasts, for somebody who knows
        self.glance: dict[str, dict] = {}  # camera -> what is in its feeder, as of the last few minutes
        self.told: dict[str, int] = {}  # camera -> the refill it was last said about that it is nearly used up
        with self.db.lock, self.db._connect() as conn:
            conn.executescript(SCHEMA)
            if "remains" not in {r["name"] for r in conn.execute("PRAGMA table_info(feeder_log)")}:
                conn.execute("ALTER TABLE feeder_log ADD COLUMN remains REAL")  # percent that was left in it at a refill
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8"))
            self.place, self.fahrenheit = saved.get("place") or {}, saved.get("fahrenheit") is not False
            self.feeds = [str(x) for x in saved.get("feeds") or SEEDS]
            self.low = saved.get("low") if saved.get("low") in LOW else 20
            self.lasts, self.told = dict(saved.get("lasts") or {}), dict(saved.get("told") or {})
        except FileNotFoundError:
            pass
        except (OSError, ValueError, AttributeError) as exc:
            print(f"roost: ignoring unreadable garden.json: {exc}", flush=True)

    # ---- weather -------------------------------------------------------------

    def find(self, text: str) -> dict:
        """Places with a name like this."""
        text = str(text or "").strip()[:80]
        if len(text) < 2:
            raise ValueError("type the name of your town")
        try:
            got = self.get("https://geocoding-api.open-meteo.com/v1/search?" + urllib.parse.urlencode({"name": text, "count": 8}))
        except (OSError, ValueError) as exc:
            raise ValueError("the weather service could not be reached") from exc
        return {"places": [{"name": ", ".join(x for x in (p.get("name"), p.get("admin1"), p.get("country_code")) if x), "lat": round(float(p["latitude"]), 2), "lon": round(float(p["longitude"]), 2)}
                           for p in got.get("results") or []]}

    def save(self, data: dict, write) -> dict:
        with self.lock:
            place, fahrenheit = self.place, self.fahrenheit
            if "place" in data:
                p = data["place"]
                if p:
                    lat, lon = float(p["lat"]), float(p["lon"])
                    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                        raise ValueError("that is not a place on earth")
                    place = {"name": str(p.get("name") or "")[:80], "lat": round(lat, 2), "lon": round(lon, 2)}
                else:
                    place = {}
            if isinstance(data.get("fahrenheit"), bool):
                fahrenheit = data["fahrenheit"]
            feeds, low, lasts = self.feeds, self.low, dict(self.lasts)
            if "feeds" in data:
                if not isinstance(data["feeds"], list) or len(data["feeds"]) > 60:
                    raise ValueError("feeds must be a list")
                feeds, once = [], set()
                for name in (" ".join(str(x).split())[:60] for x in data["feeds"]):
                    if name and name.lower() not in once:
                        once.add(name.lower())
                        feeds.append(name)
                if not feeds:
                    raise ValueError("keep at least one kind of feed")
            if "low" in data:
                if data["low"] not in LOW:
                    raise ValueError("low must be one of " + ", ".join(map(str, LOW)))
                low = data["low"]
            for camera, birds in (data.get("lasts") or {}).items():
                if birds is None:
                    lasts.pop(str(camera), None)
                elif isinstance(birds, bool) or not isinstance(birds, int) or not FEW <= birds <= 100_000:
                    raise ValueError(f"a fill lasts {FEW} birds or more")
                else:
                    lasts[str(camera)[:40]] = birds
            self.feeds, self.low, self.lasts = feeds, low, lasts
            write(self.path, {"place": place, "fahrenheit": fahrenheit, "feeds": feeds, "low": low, "lasts": lasts, "told": self.told})
            if place != self.place:
                self.last = 0.0
                with self.db.lock, self.db._connect() as conn:
                    conn.execute("DELETE FROM weather")  # it was somewhere else
            self.place, self.fahrenheit = place, fahrenheit
        if place and not self.last:
            threading.Thread(target=self.tick, daemon=True, name="roost-weather").start()
        return self.describe()

    def fetch(self, now: float) -> int:
        with self.db.lock, self.db._connect() as conn:
            newest = conn.execute("SELECT MAX(hour) AS h FROM weather").fetchone()["h"]
        back = 92 if newest is None else min(92, int((now - newest) / DAY) + 2)
        got = self.get("https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode({
            "latitude": self.place["lat"], "longitude": self.place["lon"], "past_days": back, "forecast_days": 1, "timeformat": "unixtime",
            "hourly": "temperature_2m,rain,snowfall,wind_speed_10m,cloud_cover"}))["hourly"]
        rows = [(int(t), *v) for t, *v in zip(got["time"], got["temperature_2m"], got["rain"], got["snowfall"], got["wind_speed_10m"], got["cloud_cover"]) if t <= now and v[0] is not None]
        with self.db.lock, self.db._connect() as conn:
            conn.executemany("INSERT OR REPLACE INTO weather VALUES (?, ?, ?, ?, ?, ?)", rows)
        return len(rows)

    def tick(self, now: float | None = None) -> None:
        now = now or time.time()
        if self.place and now - self.last >= EVERY:
            try:
                self.fetch(now)
                self.last, self.error = now, ""
            except Exception as exc:
                self.last, self.error = now - EVERY + 600, "the weather service could not be reached"  # again in ten minutes
                print(f"roost: weather: {exc!r}", flush=True)
        self.watch_feeder(now)

    def against_visits(self, days: int, now: float) -> dict:
        """How many visits an hour there are in which weather, counting only hours in which birds are about."""
        with self.db.lock, self.db._connect() as conn:
            hours = {r["hour"]: dict(r) for r in conn.execute("SELECT * FROM weather WHERE hour >= ?", (now - days * DAY,))}
            visits: dict[int, int] = {}
            for r in conn.execute("SELECT ts FROM visits WHERE empty = 0 AND ts >= ?", (now - days * DAY,)):
                h = int(r["ts"] // 3600 * 3600)
                visits[h] = visits.get(h, 0) + 1
        first = min(visits, default=None)
        out = {"temps": [], "kinds": [], "hours": 0}
        if first is None:
            return out
        clock = lambda h: datetime.fromtimestamp(h, self.db.tz).hour
        by_clock = [0] * 24
        for h, n in visits.items():
            by_clock[clock(h)] += n
        active = {c for c in range(24) if by_clock[c] >= 0.02 * sum(by_clock)}
        temps: dict[int, list] = {}
        kinds: dict[str, list] = {"Dry": [], "Rain": [], "Snow": [], "Windy": []}
        for h, w in hours.items():
            if h < first or h + 3600 > now or clock(h) not in active:  # the hour that is still running would count as a quiet one
                continue
            n = visits.get(h, 0)
            out["hours"] += 1
            t = w["temp"] * 9 / 5 + 32 if self.fahrenheit else w["temp"]
            step = 10 if self.fahrenheit else 5
            temps.setdefault(int(t // step * step), []).append(n)
            kinds["Snow" if (w["snow"] or 0) > 0 else "Rain" if (w["rain"] or 0) >= 0.1 else "Windy" if (w["wind"] or 0) >= 25 else "Dry"].append(n)
        out["temps"] = [{"from": k, "to": k + (10 if self.fahrenheit else 5), "per_hour": round(sum(v) / len(v), 2), "hours": len(v)} for k, v in sorted(temps.items())]
        out["kinds"] = [{"kind": k, "per_hour": round(sum(v) / len(v), 2), "hours": len(v)} for k, v in kinds.items() if v]
        return out

    # ---- the feeder ----------------------------------------------------------

    def log(self, data: dict, camera: str) -> dict:
        what = data.get("what")
        if what not in KINDS:
            raise ValueError("what must be one of " + ", ".join(KINDS))
        ts = float(data.get("ts") or time.time())
        if not 1_500_000_000 < ts < time.time() + 3600:
            raise ValueError("that time cannot be right")
        camera = str(data.get("camera") or camera)
        if camera not in {u.key for u in self.state.units.all.values()}:
            raise ValueError("no such camera")
        left = data.get("left")
        if left is not None and (isinstance(left, bool) or not isinstance(left, (int, float)) or not 0 <= left < 100):
            raise ValueError("left is how much was still in it, from 0 to 99 percent")
        seed = " ".join(str(data.get("seed") or "").split())[:60] if what == "refill" else ""
        seed = next((f for f in self.feeds if f.lower() == seed.lower()), seed)
        with self.db.lock, self.db._connect() as conn:
            conn.execute("INSERT INTO feeder_log (ts, camera, what, seed, note, remains) VALUES (?, ?, ?, ?, ?, ?)",
                         (ts, camera, what, seed, str(data.get("note") or "").strip()[:300], left if what == "refill" else None))
        if seed and seed not in self.feeds and len(self.feeds) < 60:
            self.save({"feeds": [seed, *self.feeds]}, self.state.write)
        if what == "refill":
            self.told_empty = 0.0
        return self.describe()

    def unlog(self, entry: int) -> dict:
        with self.db.lock, self.db._connect() as conn:
            if not conn.execute("DELETE FROM feeder_log WHERE id = ?", (entry,)).rowcount:
                raise LookupError("no such entry")
        return self.describe()

    def fills(self, now: float) -> dict[str, list[dict]]:
        """For every camera its refills, the latest last: from when until when, how much of it was eaten (None: nobody said), and by how many birds."""
        marks = ",".join("?" * len(ANIMALS))
        with self.db.lock, self.db._connect() as conn:
            out: dict[str, list[dict]] = {}
            for r in conn.execute("SELECT id, ts, camera, what, seed, remains FROM feeder_log WHERE what IN ('refill', 'empty') ORDER BY ts, id").fetchall():
                mine = out.setdefault(r["camera"] or self.state.units.all["main"].key, [])
                if mine and mine[-1]["end"] is None:
                    mine[-1]["end"] = r["ts"]
                    mine[-1]["eaten"] = 1.0 if r["what"] == "empty" else None if r["remains"] is None else 1 - r["remains"] / 100
                    mine[-1]["empty"] = r["what"] == "empty"
                if r["what"] == "refill":
                    mine.append({"id": r["id"], "ts": r["ts"], "seed": r["seed"], "end": None, "eaten": None, "empty": False})
            for camera, mine in out.items():
                for f in mine:
                    f["birds"] = conn.execute(f"SELECT COALESCE(SUM(count), 0) AS n FROM sightings WHERE camera = ? AND ts >= ? AND ts < ? AND species NOT IN ({marks})",
                                              (camera, f["ts"], f["end"] or now, *ANIMALS)).fetchone()["n"]
        return out

    def feeders(self, now: float) -> list[dict]:
        """How full the feeder at each camera is, by the birds it has fed."""
        fills, out = self.fills(now), []
        for unit in self.state.units.all.values():
            mine = fills.get(unit.key) or []
            one = {"camera": unit.key, "name": self.state.units.name(unit), "seed": None, "since": None, "birds": 0, "lasts": None, "from": None, "left": None, "days": None, "empty": False}
            out.append(one)
            if not mine:
                continue
            now_in = mine[-1]
            told = [f for f in mine[:-1] + ([now_in] if now_in["empty"] else []) if f["eaten"] and f["eaten"] >= 0.2 and f["birds"] >= FEW]
            same = [f for f in told if f["seed"] == now_in["seed"]]
            basis = (same or told)[-FILLS:]
            lasts = self.lasts.get(unit.key) or (round(sum(f["birds"] for f in basis) / sum(f["eaten"] for f in basis)) if basis else None)
            one.update(seed=now_in["seed"] or None, since=now_in["ts"], birds=now_in["birds"], id=now_in["id"], lasts=lasts, empty=now_in["empty"],
                       **{"from": None if not lasts else "you" if self.lasts.get(unit.key) else len(basis)})
            if now_in["empty"]:
                one["left"] = 0
            elif lasts:
                rest = max(0.0, lasts - now_in["birds"])
                one["left"] = round(100 * rest / lasts)
                with self.db.lock, self.db._connect() as conn:
                    since = max(now_in["ts"], now - 3 * DAY)
                    lately = conn.execute("SELECT COALESCE(SUM(count), 0) AS n FROM sightings WHERE camera = ? AND ts >= ?", (unit.key, since)).fetchone()["n"]
                a_day = lately / max((now - since) / DAY, 0.5)
                one["days"] = round(rest / a_day, 1) if a_day >= 1 else None
        self.glance = {f["camera"]: {"seed": f["seed"], "left": f["left"]} for f in out if f["since"]}
        return out

    def running_low(self, now: float) -> None:
        for f in self.feeders(now):
            if f["left"] is None or f["left"] > self.low or f["empty"] or self.told.get(f["camera"]) == f["id"]:
                continue
            self.told[f["camera"]] = f["id"]
            self.save({}, self.state.write)
            what = f"The {f['seed'].lower()}" if f["seed"] else "The seed"
            text = f"{what} at {f['name']} is nearly used up" if f["left"] < 5 else f"{what} at {f['name']} is about {f['left']}% full"
            text += f": {f['birds']} birds since the refill, and one lasts about {f['lasts']}."
            if f["days"] and f["days"] >= 0.5:
                text += f" At this pace it is empty in about {f['days']:.0f} day{'s' if round(f['days']) != 1 else ''}."
            self.state.record_event({"event": "feeder_low", "left": f["left"], "seed": f["seed"], "camera": f["camera"], "alert": "birds"})
            self.state.alerts.send("feeder", {"title": "Time to refill the feeder", "message": text, "left": f["left"], "seed": f["seed"], "camera": f["camera"]}, now)

    def seeds(self, now: float) -> list[dict]:
        """What came while which seed was in the feeder."""
        fills = [{**f, "camera": camera} for camera, mine in self.fills(now).items() for f in mine]
        with self.db.lock, self.db._connect() as conn:
            out: dict[str, dict] = {}
            for f in fills:
                end = f["end"] or now
                s = out.setdefault(f["seed"] or "Not noted", {"seed": f["seed"] or "Not noted", "days": 0.0, "visits": 0, "species": {}, "fills": 0})
                s["days"] += (end - f["ts"]) / DAY
                s["fills"] += 1
                s["visits"] += conn.execute("SELECT COUNT(*) AS n FROM visits WHERE empty = 0 AND camera = ? AND ts >= ? AND ts < ?", (f["camera"], f["ts"], end)).fetchone()["n"]
                for r in conn.execute("SELECT species, COUNT(*) AS n FROM sightings WHERE camera = ? AND ts >= ? AND ts < ? GROUP BY species", (f["camera"], f["ts"], end)):
                    s["species"][r["species"]] = s["species"].get(r["species"], 0) + r["n"]
        return [{**s, "days": round(s["days"], 1), "per_day": round(s["visits"] / max(s["days"], 0.5), 1),
                 "species": [{"species": k, "count": n} for k, n in sorted(s["species"].items(), key=lambda x: -x[1])[:3]]}
                for s in sorted(out.values(), key=lambda s: -s["visits"] / max(s["days"], 0.5))]

    def maybe_empty(self, now: float) -> bool:
        """Birds came as usual after the last refill, and have mostly stopped since."""
        with self.db.lock, self.db._connect() as conn:
            fill = conn.execute("SELECT MAX(ts) AS t FROM feeder_log WHERE what = 'refill'").fetchone()["t"]
            if fill is None or now - fill < 3 * DAY:
                return False
            count = lambda a, b: conn.execute("SELECT COUNT(*) AS n FROM visits WHERE empty = 0 AND ts >= ? AND ts < ?", (a, b)).fetchone()["n"]
            before = count(fill, now - DAY) / ((now - DAY - fill) / DAY)
            return before >= 8 and count(now - DAY, now) < QUIET_SHARE * before

    def watch_feeder(self, now: float) -> None:
        at = datetime.fromtimestamp(now, self.db.tz)
        if 7 <= at.hour < 21:
            self.running_low(now)
        elif not self.glance:
            self.feeders(now)
        if 9 <= at.hour < 18 and now - self.told_empty > 2 * DAY and self.maybe_empty(now) and self.state.camera_there(now):
            self.told_empty = now
            self.state.record_event({"event": "feeder_quiet", "alert": "birds"})
            self.state.alerts.send("feeder", {"message": "Far fewer birds than usual since yesterday. The feeder may be empty."}, now)

    def describe(self) -> dict:
        now = time.time()
        with self.db.lock, self.db._connect() as conn:
            latest = conn.execute("SELECT * FROM weather WHERE hour <= ? ORDER BY hour DESC LIMIT 1", (now,)).fetchone()
            log = [dict(r) for r in conn.execute("SELECT * FROM feeder_log ORDER BY ts DESC LIMIT 100")]
            used = [r["seed"] for r in conn.execute("SELECT seed, COUNT(*) AS n FROM feeder_log WHERE seed != '' GROUP BY seed ORDER BY n DESC")]
        return {"place": self.place or None, "fahrenheit": self.fahrenheit, "now": dict(latest) if latest and self.place and now - latest["hour"] < 2 * 3600 else None, "error": self.error,
                "weather": self.against_visits(92, now) if self.place else None, "log": log, "kinds": KINDS, "seeds": list(dict.fromkeys([u for u in used if u in self.feeds] + self.feeds)), "feeds": self.feeds, "feeders": self.feeders(now), "low": self.low,
                "low_choices": list(LOW), "few": FEW, "by_seed": self.seeds(now), "maybe_empty": self.maybe_empty(now)}
