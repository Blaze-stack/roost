"""The battery planner: how full the battery really is, how long it lasts, and recording less often when it gets low.

The percentage the camera reports is worked out slowly and starts over with every restart, so this goes by the
voltage. It is kept every few minutes. With the sun, what counts is one day against the next, not the last hour.
"""
from __future__ import annotations

import statistics
import time

EVERY = 300  # seconds between two notes
KEEP = 120 * 86400
DAY = 86400
# A lithium cell at rest: millivolts and how full it is.
CURVE = ((3000, 0), (3300, 3), (3450, 8), (3550, 15), (3600, 22), (3650, 32), (3700, 43), (3750, 52), (3800, 60), (3870, 70), (3950, 79), (4050, 89), (4150, 97), (4200, 100))
SAG = 45  # millivolts the camera itself takes off the voltage while it is awake, which is when it is measured
SCHEMA = """
CREATE TABLE IF NOT EXISTS power (ts REAL NOT NULL, camera TEXT NOT NULL, mv INTEGER NOT NULL, charging INTEGER, in_mv INTEGER, in_ma INTEGER);
CREATE INDEX IF NOT EXISTS power_camera_ts ON power(camera, ts);
"""


CHARGES = 4200  # millivolts the panel has to hold for the camera to charge from it. The charging chip lets it rest at 4500


def sun(mv: int, charging) -> str:
    """What the solar panel does. A cable in the same socket looks the same."""
    return "charging" if mv >= CHARGES and charging is not False else "ready" if mv >= CHARGES else "weak" if mv >= 1000 else "dark"


def level(mv: float) -> float:
    """How full the battery is, from the voltage that a camera at work reports."""
    mv += SAG
    if mv <= CURVE[0][0]:
        return 0.0
    for (a, x), (b, y) in zip(CURVE, CURVE[1:]):
        if mv <= b:
            return x + (y - x) * (mv - a) / (b - a)
    return 100.0


class Power:
    def __init__(self, state):
        self.state, self.db = state, state.db
        self.last: dict[str, float] = {}
        self.eco: dict[str, bool] = {}
        with self.db.lock, self.db._connect() as conn:
            conn.executescript(SCHEMA)

    def note(self, unit, report: dict, now: float | None = None) -> None:
        """Called with every report of a camera."""
        now, mv = now or time.time(), report.get("millivolts", 0)
        if not 2500 < mv < 4500 or now - self.last.get(unit.key, 0) < EVERY:
            return
        self.last[unit.key] = now
        with self.db.lock, self.db._connect() as conn:
            conn.execute("INSERT INTO power VALUES (?, ?, ?, ?, ?, ?)", (now, unit.key, mv, None if "charging" not in report else int(report["charging"]),
                                                                       report.get("charge_mv"), report.get("charge_ma")))
            conn.execute("DELETE FROM power WHERE ts < ?", (now - KEEP,))
        self.plan(unit, now)

    def samples(self, unit, since: float) -> list[dict]:
        with self.db.lock, self.db._connect() as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM power WHERE camera = ? AND ts >= ? ORDER BY ts", (unit.key, since))]

    # ---- looking ahead -------------------------------------------------------

    def outlook(self, unit, now: float | None = None) -> dict:
        now = now or time.time()
        rows = self.samples(unit, now - 7 * DAY)
        out = {"level": None, "per_day": None, "days_left": None, "early": True, "text": "Not enough measurements yet.", "points": []}
        if not rows:
            return out
        at = [(r["ts"], level(r["mv"])) for r in rows]
        latest = statistics.median(v for _, v in at[-3:])
        out["level"] = round(latest)
        step = max(1, len(at) // 200)
        out["points"] = [[round(t), round(statistics.fmean(v for _, v in at[i:i + step]), 1)] for i, (t, _) in list(enumerate(at))[::step]]
        span = now - at[0][0]
        if span < 3 * 3600:
            return out
        mean = lambda a, b: [v for t, v in at if now - a * DAY <= t < now - b * DAY]
        if span >= 1.9 * DAY and mean(1, 0) and mean(2, 1):  # the same hours of two days, so that the sun is in both
            days = min(6, int(span / DAY + 0.1) - 1)
            per_day = (statistics.fmean(mean(1, 0)) - statistics.fmean(mean(days + 1, days) or mean(2, 1))) / (days if mean(days + 1, days) else 1)
            out["early"] = False
        else:
            t0, v0 = statistics.fmean(t for t, _ in at), statistics.fmean(v for _, v in at)
            below = sum((t - t0) ** 2 for t, _ in at)
            per_day = DAY * sum((t - t0) * (v - v0) for t, v in at) / below if below else 0.0
        out["per_day"] = round(per_day, 1)
        if per_day > 1:
            out["text"] = f"Gaining about {per_day:.0f}% a day. The sun brings in more than the camera uses."
        elif per_day > -1:
            out["text"] = "Holding steady."
        else:
            left = latest / -per_day
            out["days_left"] = round(left, 1)
            out["text"] = f"Losing about {-per_day:.0f}% a day. At this pace it lasts " + ("less than a day." if left < 1 else f"about {left:.0f} more {'day' if round(left) == 1 else 'days'}.")
        if out["early"]:
            out["text"] += " This is a first guess from a few hours. It gets better after two days."
        return out

    # ---- saving power when it gets low -----------------------------------------

    def plan(self, unit, now: float | None = None) -> None:
        p = unit.settings["power"]
        rows = self.samples(unit, (now or time.time()) - 3600)[-3:]
        if not rows:
            return
        full, limit, on = statistics.median(level(r["mv"]) for r in rows), p.get("planBelow", 15), self.eco.get(unit.key, False)
        want = p.get("planOn", True) is not False and (full < limit or on and full < limit + 10)
        self.eco[unit.key] = want
        pause = self.pause(unit)
        if unit.link.saved.get("wanted", {}).get("coolDownSec") != pause and (want or on):
            unit.link.want({"pir": {"pirCooldown": f"{pause}s"}})
            if want != on:
                self.state.here.unit = unit
                self.state.record_event({"event": "battery_plan", "on": want, "level": round(full)})

    def pause(self, unit) -> int:
        """Seconds between two recordings, a longer time while the battery is low."""
        usual = unit.seconds("pir", "pirCooldown", 60)
        return max(usual, int(str(unit.settings["power"].get("planCooldown", "300s"))[:-1])) if self.eco.get(unit.key) else usual

    def describe(self, unit) -> dict:
        now = time.time()
        rows, day = self.samples(unit, now - 3600), self.samples(unit, now - DAY)
        # Half an hour is how long a measurement speaks for, when the camera sleeps in between.
        lit = sum(min(b["ts"] - a["ts"], 1800) for a, b in zip(day, day[1:]) if (a["in_mv"] or 0) >= CHARGES)
        return {**self.outlook(unit, now), "saving": self.eco.get(unit.key, False), "charging": bool(rows and rows[-1]["charging"]),
                "in_mv": rows[-1]["in_mv"] if rows else None,
                "sun": sun(rows[-1]["in_mv"], rows[-1]["charging"] != 0) if rows and rows[-1]["in_mv"] is not None else None,
                "sun_hours": round(lit / 3600, 1) if any(r["in_mv"] is not None for r in day) else None, "mv": rows[-1]["mv"] if rows else None}
