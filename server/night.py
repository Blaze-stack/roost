"""The hours in which a camera sleeps through: nothing wakes it, not even motion.

Fixed times, or from dusk to dawn where the feeder is. Birds do not come in the dark, but wind, moths and cats do, and
each of them costs as much battery as a bird.
"""
from __future__ import annotations

import math
import re
from datetime import datetime, timedelta, timezone

DEFAULT = {"on": False, "mode": "times", "from": "20:00", "to": "06:30", "connect": False}
EARLY = 20 * 60  # with the sun: up this long before sunrise, and to bed this long after sunset. The first birds are early
MOMENT = 60  # a rest shorter than this is not worth it


def clean(data: dict, was: dict | None = None) -> dict:
    new = {**DEFAULT, **(was or {})}
    if not isinstance(data, dict) or set(data) - set(DEFAULT):
        raise ValueError("night has on, mode, from, to and connect")
    for k in ("on", "connect"):
        if k in data:
            if not isinstance(data[k], bool):
                raise ValueError(f"{k} must be true or false")
            new[k] = data[k]
    if "mode" in data:
        if data["mode"] not in ("times", "sun"):
            raise ValueError("mode must be times or sun")
        new["mode"] = data["mode"]
    for k in ("from", "to"):
        if k in data:
            if not isinstance(data[k], str) or not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", data[k]):
                raise ValueError(f"{k} must be a time like 20:00")
            new[k] = data[k]
    if new["mode"] == "times" and new["from"] == new["to"]:
        raise ValueError("the two times must be different")
    return new


def sun(day: datetime, lat: float, lon: float) -> tuple[float, float] | None:
    """Sunrise and sunset of a day, or None where the sun does not rise or set. Good to a minute or two."""
    n = (datetime(day.year, day.month, day.day, 12, tzinfo=timezone.utc) - datetime(2000, 1, 1, 12, tzinfo=timezone.utc)).days
    noon = n - lon / 360 + 0.0008
    m = math.radians((357.5291 + 0.98560028 * noon) % 360)
    c = 1.9148 * math.sin(m) + 0.02 * math.sin(2 * m) + 0.0003 * math.sin(3 * m)
    where = math.radians((math.degrees(m) + c + 282.9372) % 360)
    transit = noon + 0.0053 * math.sin(m) - 0.0069 * math.sin(2 * where)
    tilt = math.asin(math.sin(where) * math.sin(math.radians(23.44)))
    x = (math.sin(math.radians(-0.833)) - math.sin(math.radians(lat)) * math.sin(tilt)) / (math.cos(math.radians(lat)) * math.cos(tilt))
    if not -1 < x < 1:
        return None
    half = math.degrees(math.acos(x)) / 360
    stamp = lambda j: j * 86400 + 946728000  # days since noon of the first of January 2000
    return stamp(transit - half), stamp(transit + half)


def ends(plan: dict | None, now: float, tz, place: dict | None = None) -> float:
    """When the night that is going on ends, or 0 when there is none."""
    if not plan or not plan.get("on"):
        return 0.0
    here = datetime.fromtimestamp(now, tz)
    if plan["mode"] == "sun" and place:
        for add in (0, 1):
            day = here + timedelta(days=add)
            times, before = sun(day, place["lat"], place["lon"]), sun(day - timedelta(days=1), place["lat"], place["lon"])
            if times and before and before[1] + EARLY <= now < times[0] - EARLY:
                return times[0] - EARLY
        return 0.0
    at = lambda text, day: day.replace(hour=int(text[:2]), minute=int(text[3:]), second=0, microsecond=0)
    for back in (1, 0):
        start = at(plan["from"], here - timedelta(days=back))
        end = at(plan["to"], start if plan["to"] > plan["from"] else start + timedelta(days=1))
        if start.timestamp() <= now < end.timestamp():
            return end.timestamp()
    return 0.0
