"""What goes on around the feeder: the weather, and what is in it.

Weather comes from Open-Meteo (https://open-meteo.com, free, no account), and only when a place has been chosen,
because it means telling that service roughly where the feeder is. The coordinates are rounded to about a kilometer.
"""
from __future__ import annotations

import json
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS weather (hour INTEGER PRIMARY KEY, temp REAL, rain REAL, snow REAL, wind REAL, cloud REAL);
CREATE TABLE IF NOT EXISTS feeder_log (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, camera TEXT NOT NULL DEFAULT '', what TEXT NOT NULL, seed TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS feeder_log_ts ON feeder_log(ts);
"""
KINDS = {"refill": "Refilled", "clean": "Cleaned", "note": "Note"}
SEEDS = ["Black oil sunflower", "Safflower", "Mixed seed", "Nyjer", "Peanuts", "Suet", "Mealworms", "Cracked corn", "Nectar"]
EVERY = 3600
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
        with self.db.lock, self.db._connect() as conn:
            conn.executescript(SCHEMA)
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8"))
            self.place, self.fahrenheit = saved.get("place") or {}, saved.get("fahrenheit") is not False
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
            write(self.path, {"place": place, "fahrenheit": fahrenheit})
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
        with self.db.lock, self.db._connect() as conn:
            conn.execute("INSERT INTO feeder_log (ts, camera, what, seed, note) VALUES (?, ?, ?, ?, ?)", (ts, camera, what, str(data.get("seed") or "").strip()[:60], str(data.get("note") or "").strip()[:300]))
        if what == "refill":
            self.told_empty = 0.0
        return self.describe()

    def unlog(self, entry: int) -> dict:
        with self.db.lock, self.db._connect() as conn:
            if not conn.execute("DELETE FROM feeder_log WHERE id = ?", (entry,)).rowcount:
                raise LookupError("no such entry")
        return self.describe()

    def seeds(self, now: float) -> list[dict]:
        """What came while which seed was in the feeder."""
        with self.db.lock, self.db._connect() as conn:
            fills = [dict(r) for r in conn.execute("SELECT ts, seed FROM feeder_log WHERE what = 'refill' ORDER BY ts")]
            out: dict[str, dict] = {}
            for i, f in enumerate(fills):
                end = fills[i + 1]["ts"] if i + 1 < len(fills) else now
                s = out.setdefault(f["seed"] or "Not noted", {"seed": f["seed"] or "Not noted", "days": 0.0, "visits": 0, "species": {}, "fills": 0})
                s["days"] += (end - f["ts"]) / DAY
                s["fills"] += 1
                s["visits"] += conn.execute("SELECT COUNT(*) AS n FROM visits WHERE empty = 0 AND ts >= ? AND ts < ?", (f["ts"], end)).fetchone()["n"]
                for r in conn.execute("SELECT species, COUNT(*) AS n FROM sightings WHERE ts >= ? AND ts < ? GROUP BY species", (f["ts"], end)):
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
                "weather": self.against_visits(92, now) if self.place else None, "log": log, "kinds": KINDS, "seeds": list(dict.fromkeys(used + SEEDS)), "by_seed": self.seeds(now), "maybe_empty": self.maybe_empty(now)}
