"""Short films from what is in the library: a recap of a day, and a timelapse of the garden.

The recap takes a few seconds from the best recordings of a day, one of every kind of bird first, in the order in
which they came. The timelapse takes one picture for every hour or day, without a bird in it where there is one.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path

W, H, FPS = 1280, 720, 25
PART = 4.0  # seconds from each recording
TITLE = 2.5
LEAST = 3  # visits a day needs for a recap by itself
MAX_FRAMES = 2000
FONTS = ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")


def _font() -> str:
    found = next((f for f in FONTS if Path(f).is_file()), "")
    if not found:
        found = next((str(p) for p in sorted(Path("/usr/share/fonts").rglob("*.ttf")) if "Bold" in p.name and "Italic" not in p.name), "")
    return found


def _text(folder: Path, name: str, text: str, size: int, x: str, y: str) -> str:
    """The filter that writes a line on the picture. The words are in a file, so nothing in them is taken for a command."""
    font = _font()
    if not font:
        return ""
    (folder / name).write_text(text, encoding="utf-8")
    return f"drawtext=fontfile='{font}':textfile='{folder / name}':expansion=none:fontsize={size}:fontcolor=white:shadowcolor=black@0.7:shadowx=2:shadowy=2:x={x}:y={y}"


def _run(args: list[str], limit: int = 600) -> None:
    done = subprocess.run(["nice", "-n", "15", "ffmpeg", "-nostdin", "-hide_banner", "-v", "error", "-y", *args], capture_output=True, timeout=limit, stdin=subprocess.DEVNULL)
    if done.returncode:
        raise RuntimeError((done.stderr or b"").decode("utf-8", "replace").strip().splitlines()[-1:] or "ffmpeg failed")


CODEC = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p", "-r", str(FPS), "-video_track_timescale", "12800"]
SOUND = ["-c:a", "aac", "-b:a", "96k", "-ar", "44100", "-ac", "1"]


class Movies:
    def __init__(self, state):
        self.state, self.db, self.data = state, state.db, Path(state.data)
        self.recaps, self.lapses = self.data / "recaps", self.data / "timelapses"
        self.lock = threading.Lock()
        self.jobs: dict[str, dict] = {}  # what is being made: name -> {"at", "error"}

    def settings(self) -> dict:
        return self.state.empties.values

    # ---- the recap of a day --------------------------------------------------

    def _span(self, day: date) -> tuple[float, float]:
        start = datetime(day.year, day.month, day.day, tzinfo=self.db.tz)
        after = day + timedelta(days=1)
        return start.timestamp(), datetime(after.year, after.month, after.day, tzinfo=self.db.tz).timestamp()

    def pick(self, day: date, most: int) -> list[dict]:
        start, end = self._span(day)
        with self.db.lock, self.db._connect() as conn:
            rows = [self.db._row(r) for r in conn.execute(
                """SELECT * FROM visits WHERE ts >= ? AND ts < ? AND empty = 0 AND COALESCE(species, '') != '' AND clip_path IS NOT NULL
                   ORDER BY COALESCE(favorite, 0) DESC, COALESCE(shot, 0) * COALESCE(confidence, 0) DESC, confidence DESC, ts""", (start, end))]
        rows = [r for r in rows if (self.data / r["clip_path"]).is_file()]
        chosen, seen = [], set()
        for r in rows:  # one of every kind
            names = {r["species"], *(b["species"] for b in r["also"])}
            if names - seen:
                chosen.append(r)
                seen |= names
        for r in rows:  # then the best of the rest, not from the same few minutes
            if len(chosen) >= most:
                break
            if r not in chosen and all(abs(r["ts"] - c["ts"]) > 300 for c in chosen):
                chosen.append(r)
        return sorted(chosen[:most], key=lambda r: r["ts"])

    def recap_file(self, day: date) -> Path:
        return self.recaps / f"{day.isoformat()}.mp4"

    def describe_recap(self, day: date) -> dict:
        path, job = self.recap_file(day), self.jobs.get(f"recap {day}")
        ready = path.is_file()
        return {"date": day.isoformat(), "ready": ready, "making": bool(job and not job["error"]), "error": (job or {}).get("error") or "",
                **({"url": f"/media/recaps/{path.name}?v={int(path.stat().st_mtime)}", "poster": f"/media/recaps/{path.stem}.jpg?v={int(path.stat().st_mtime)}"} if ready else {}),
                "possible": bool(self.pick(day, 1))}

    def start(self, name: str, make) -> None:
        with self.lock:
            job = self.jobs.get(name)
            if job and not job["error"]:
                return
            self.jobs[name] = {"at": time.time(), "error": ""}

        def work():
            try:
                make()
                self.jobs.pop(name, None)
            except Exception as exc:
                print(f"roost: {name} failed: {exc!r}", flush=True)
                self.jobs[name] = {"at": time.time(), "error": "it did not work: " + str(exc)[:160]}
        threading.Thread(target=work, daemon=True, name="roost-movie").start()

    def make_recap(self, day: date) -> Path:
        visits = self.pick(day, int(self.settings().get("recap_clips", 8)))
        if not visits:
            raise ValueError("there are no recordings of birds from that day")
        start, end = self._span(day)
        with self.db.lock, self.db._connect() as conn:
            counts = conn.execute("SELECT species, COUNT(*) AS n FROM sightings WHERE ts >= ? AND ts < ? GROUP BY species ORDER BY n DESC", (start, end)).fetchall()
        self.recaps.mkdir(exist_ok=True)
        tmp = self.recaps / f".{day.isoformat()}"
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir()
        try:
            parts = [self._title(tmp, day, visits, counts)]
            for i, v in enumerate(visits):
                parts.append(self._part(tmp, i, v))
            (tmp / "list.txt").write_text("".join(f"file '{p.name}'\n" for p in parts), encoding="utf-8")
            _run(["-f", "concat", "-safe", "0", "-i", str(tmp / "list.txt"), "-c", "copy", "-movflags", "+faststart", str(tmp / "all.mp4")])
            best = max(visits, key=lambda v: (v["favorite"], v.get("shot") or 0))
            _run(["-i", str(self.data / best["snapshot_path"]) if best.get("snapshot_path") and (self.data / best["snapshot_path"]).is_file() else str(tmp / "all.mp4"),
                  "-frames:v", "1", "-vf", f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}", "-q:v", "4", str(tmp / "all.jpg")])
            os.replace(tmp / "all.jpg", self.recaps / f"{day.isoformat()}.jpg")
            os.replace(tmp / "all.mp4", self.recap_file(day))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        return self.recap_file(day)

    def _title(self, tmp: Path, day: date, visits: list[dict], counts) -> Path:
        out = tmp / "title.mp4"
        kinds = len(counts)
        total = len({v["id"] for v in self._visits_of(day)})
        lines = [_text(tmp, "t1.txt", f"{day:%A, %B} {day.day}", 64, "(w-text_w)/2", "h/2-90"),
                 _text(tmp, "t2.txt", f"{total} {'visit' if total == 1 else 'visits'} from {kinds} {'kind' if kinds == 1 else 'kinds'} of birds", 34, "(w-text_w)/2", "h/2+10"),
                 _text(tmp, "t3.txt", ", ".join(f"{r['species']} {r['n']}" for r in counts[:3]), 26, "(w-text_w)/2", "h/2+70")]
        still = next((self.data / v["snapshot_path"] for v in visits if v.get("snapshot_path") and (self.data / v["snapshot_path"]).is_file()), None)
        source = ["-loop", "1", "-i", str(still)] if still else ["-f", "lavfi", "-i", f"color=c=0x0d5f56:s={W}x{H}"]
        look = ",".join(x for x in [f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},boxblur=18:2,eq=brightness=-0.18", *lines, f"fade=t=out:st={TITLE - 0.4}:d=0.4,setsar=1"] if x)
        _run([*source, "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", str(TITLE), "-vf", look, "-map", "0:v", "-map", "1:a", *CODEC, *SOUND, str(out)])
        return out

    def _visits_of(self, day: date) -> list:
        start, end = self._span(day)
        with self.db.lock, self.db._connect() as conn:
            return conn.execute("SELECT id FROM visits WHERE ts >= ? AND ts < ? AND empty = 0 AND COALESCE(species, '') != ''", (start, end)).fetchall()

    def _part(self, tmp: Path, i: int, v: dict) -> Path:
        clip, out = self.data / v["clip_path"], tmp / f"{i}.mp4"
        probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type", "-of", "json", str(clip)], capture_output=True, timeout=60).stdout
        info = json.loads(probe or b"{}")
        try:
            length = float(info["format"]["duration"])
        except (KeyError, ValueError):
            length = PART
        sound = any(s.get("codec_type") == "audio" for s in info.get("streams", []))
        start, part = max(0.0, min(length * 0.3, length - PART)), min(PART, max(1.0, length))
        names = " + ".join(b["species"] + (f" ×{b['count']}" if b["count"] > 1 else "") for b in [v] + v["also"])
        clock = datetime.fromtimestamp(v["ts"], self.db.tz).strftime("%I:%M %p").lstrip("0")
        look = ",".join(x for x in [f"scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2", _text(tmp, f"{i}a.txt", names, 38, "44", "h-104"),
                                    _text(tmp, f"{i}b.txt", clock, 24, "46", "h-54"), f"fade=t=in:d=0.25,fade=t=out:st={part - 0.25:.2f}:d=0.25,setsar=1"] if x)
        _run(["-ss", f"{start:.2f}", "-i", str(clip), "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", f"{part:.2f}", "-vf", look, "-map", "0:v:0", "-map", "0:a:0" if sound else "1:a", *CODEC, *SOUND, str(out)])
        return out

    # ---- the timelapse -------------------------------------------------------

    def frames(self, start: float, end: float, every: str, hour: int) -> list[tuple[float, Path]]:
        """The pictures for a timelapse: one for every hour, or one a day from around the same hour."""
        with self.db.lock, self.db._connect() as conn:
            rows = conn.execute("SELECT ts, snapshot_path, empty FROM visits WHERE ts >= ? AND ts < ? AND snapshot_path IS NOT NULL ORDER BY ts", (start, end)).fetchall()
        best: dict[tuple, tuple] = {}
        for r in rows:
            at = datetime.fromtimestamp(r["ts"], self.db.tz)
            if every == "day":
                key, off = (at.date(),), abs((at.hour - hour) * 60 + at.minute)
                if off > 180:
                    continue
            else:
                key, off = (at.date(), at.hour), at.minute
            rank = (not r["empty"], off)
            if key not in best or rank < best[key][0]:
                best[key] = (rank, r["ts"], r["snapshot_path"])
        return [(ts, self.data / path) for _, ts, path in (best[k] for k in sorted(best)) if (self.data / path).is_file()]

    def make_lapse(self, name: str, days: int, every: str, hour: int) -> Path:
        now = time.time()
        found = self.frames(now - days * 86400, now, every, hour)[-MAX_FRAMES:]
        if len(found) < 2:
            raise ValueError("there are not enough pictures from that time yet")
        self.lapses.mkdir(exist_ok=True)
        tmp = self.lapses / f".{name}"
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir()
        try:
            rate = 12 if len(found) > 48 else 6 if len(found) > 12 else 3
            for i, (ts, path) in enumerate(found):  # each picture gets its date before they become a film
                at = datetime.fromtimestamp(ts, self.db.tz)
                label = _text(tmp, "label.txt", f"{at:%B} {at.day}" + ("" if every == "day" else at.strftime(", %I %p").replace(" 0", " ")), 30, "40", "h-70")
                _run(["-i", str(path), "-frames:v", "1", "-vf", ",".join(x for x in [f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}", label] if x), "-q:v", "3", str(tmp / f"{i:05d}.jpg")], 60)
                self.jobs.get(f"timelapse {name}", {})["part"] = round((i + 1) / len(found), 2)
            _run(["-framerate", str(rate), "-i", str(tmp / "%05d.jpg"), "-vf", "setsar=1", *CODEC, "-movflags", "+faststart", str(tmp / "all.mp4")])
            os.replace(tmp / "all.mp4", self.lapses / f"{name}.mp4")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        return self.lapses / f"{name}.mp4"

    CHOICES = {"day": (1, "hour"), "week": (7, "hour"), "month": (31, "day"), "year": (366, "day")}

    def lapse(self, which: str) -> dict:
        if which not in self.CHOICES:
            raise ValueError("choose one of " + ", ".join(self.CHOICES))
        days, every = self.CHOICES[which]
        self.start(f"timelapse {which}", lambda: self.make_lapse(which, days, every, int(self.settings().get("timelapse_hour", 12))))
        return self.describe_lapses()

    def describe_lapses(self) -> dict:
        now, out = time.time(), []
        for which, (days, every) in self.CHOICES.items():
            path, job = self.lapses / f"{which}.mp4", self.jobs.get(f"timelapse {which}")
            out.append({"id": which, "pictures": len(self.frames(now - days * 86400, now, every, int(self.settings().get("timelapse_hour", 12)))),
                        "making": bool(job and not job["error"]), "part": (job or {}).get("part"), "error": (job or {}).get("error") or "",
                        **({"url": f"/media/timelapses/{path.name}?v={int(path.stat().st_mtime)}", "made": path.stat().st_mtime} if path.is_file() else {})})
        return {"timelapses": out}

    # ---- every evening -------------------------------------------------------

    def tick(self, now: float | None = None) -> bool:
        """Make the recap once the day is far enough along. Returns whether it did."""
        s, now = self.settings(), now or time.time()
        if int(s.get("recap_days", 90)):
            for old in self.recaps.glob("*.*"):
                if old.stat().st_mtime < now - int(s["recap_days"]) * 86400:
                    old.unlink(missing_ok=True)
        at = datetime.fromtimestamp(now, self.db.tz)
        day = at.date()
        if not s.get("recap_on") or at.hour < int(s.get("recap_hour", 19)) or self.recap_file(day).is_file() or len(self._visits_of(day)) < LEAST or not self.pick(day, 1):
            return False
        failed = self.jobs.get(f"recap {day}")
        if failed:
            return False
        self.jobs[f"recap {day}"] = {"at": now, "error": ""}
        try:
            self.make_recap(day)
        except Exception as exc:
            self.jobs[f"recap {day}"] = {"at": now, "error": str(exc)[:160]}
            print(f"roost: the recap failed: {exc!r}", flush=True)
            return False
        self.jobs.pop(f"recap {day}", None)
        n = len(self._visits_of(day))
        self.state.record_event({"event": "recap", "date": day.isoformat(), "alert": "birds"})
        base = str(self.state.web_address() or "").rstrip("/")
        self.state.alerts.send("recap", {"message": f"{n} visits today. The video is under Birds > By Day.", "date": day.isoformat(), **({"link": f"{base}/#/birds"} if base else {})})
        return True


def parse_day(value) -> date:
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d\d-\d\d", value):
        raise ValueError("date must look like 2026-12-27")
    return date.fromisoformat(value)
