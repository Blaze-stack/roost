"""Who gets told about what: the alerts drawer, and webhooks to other services.

A feeder has the same few guests all day, so for birds there is a choice of which ones are worth an alert:
all of them, the first of each kind each day, kinds that are rare here, kinds that have never been here, or
chosen ones. Quiet hours hold back everything except a low battery and a camera that has gone.

A webhook gets a POST for each alert it asked for, in the way its service wants it: Discord, Slack, ntfy, or
plain JSON for anything else (Home Assistant, Node-RED, n8n, ...). With a secret, the JSON carries
X-Roost-Signature: sha256=<HMAC of the body>, so the receiver can tell that it came from here.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import queue
import re
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

EVENTS = {
    "bird": "Birds",
    "new_species": "A kind of bird that has never been here",
    "motion": "Motion",
    "battery": "Low battery",
    "camera": "The camera is gone, or back",
    "disk": "The server's disk is almost full",
    "squirrel": "A squirrel or another animal",
    "feeder": "The feeder may be empty",
    "recap": "The daily recap is ready",
    "update": "A new version of Roost",
}
FORMATS = {"json": "JSON", "discord": "Discord", "slack": "Slack", "ntfy": "ntfy"}
PICK = {"all": "Every bird", "daily": "The first of each kind each day", "rare": "Only rare ones", "new": "Only new kinds", "chosen": "Only these"}
URGENT = {"battery", "camera", "disk"}  # not held back by quiet hours
RARE = 5  # a kind that has been here on fewer visits than this in the last 30 days is rare
CERTAIN = 0.7  # a kind that has never been here has to be this clear to be announced as new
MAX_HOOKS = 10
TRIES = (0, 5, 60)  # seconds to wait before each try
MAX_PICTURE = 6 * 1024 * 1024
TITLES = {"motion": "Motion at the feeder", "disk": "The disk is almost full", "battery": "Low battery", "recap": "Your daily recap is ready", "update": "A new version of Roost", "squirrel": "Squirrel!", "feeder": "Is the feeder empty?"}


def _hhmm(value, name: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", value):
        raise ValueError(f"{name} must be a time like 22:00")
    return value


def _bool(value, name: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{name} must be true or false")
    return value


class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None  # the address that was entered is the one that gets it


class Alerts:
    DEFAULTS = {"birds": {"pick": "all", "species": []}, "quiet": {"on": False, "from": "21:00", "to": "07:00"}, "webhooks": []}

    def __init__(self, data_dir, db, public_url=lambda: "", camera_name=lambda key: key):
        self.path = Path(data_dir) / "alerts.json"
        self.data, self.db, self.public_url, self.camera_name = Path(data_dir), db, public_url, camera_name
        self.lock = threading.Lock()
        self.values = json.loads(json.dumps(self.DEFAULTS))
        self.results: dict[str, dict] = {}  # webhook -> how the last one went
        self.jobs: queue.Queue = queue.Queue(maxsize=200)
        self.worker = None
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8"))
            self.values = self._clean(saved, {"webhooks": saved.get("webhooks") or []})
        except FileNotFoundError:
            pass
        except (OSError, ValueError, AttributeError) as exc:
            print(f"roost: ignoring unreadable alerts.json: {exc}", flush=True)

    # ---- settings ------------------------------------------------------------

    def _clean(self, new: dict, old: dict) -> dict:
        if not isinstance(new, dict):
            raise ValueError("an object is expected")
        out = {**json.loads(json.dumps(self.DEFAULTS)), **{k: v for k, v in old.items() if k in self.DEFAULTS}}
        if "birds" in new:
            birds = {**out["birds"], **(new["birds"] if isinstance(new["birds"], dict) else {})}
            if birds["pick"] not in PICK:
                raise ValueError("pick must be one of " + ", ".join(PICK))
            if not isinstance(birds["species"], list) or len(birds["species"]) > 200:
                raise ValueError("species must be a list")
            out["birds"] = {"pick": birds["pick"], "species": [str(s).strip()[:80] for s in birds["species"] if str(s).strip()]}
        if "quiet" in new:
            quiet = {**out["quiet"], **(new["quiet"] if isinstance(new["quiet"], dict) else {})}
            out["quiet"] = {"on": _bool(quiet["on"], "on"), "from": _hhmm(quiet["from"], "from"), "to": _hhmm(quiet["to"], "to")}
        if "webhooks" in new:
            hooks = new["webhooks"]
            if not isinstance(hooks, list) or len(hooks) > MAX_HOOKS:
                raise ValueError(f"webhooks must be a list of up to {MAX_HOOKS}")
            before = {h["id"]: h for h in old.get("webhooks") or [] if isinstance(h, dict) and h.get("id")}
            out["webhooks"] = [self._clean_hook(h, before) for h in hooks]
        return out

    @staticmethod
    def _clean_hook(hook, before: dict) -> dict:
        if not isinstance(hook, dict):
            raise ValueError("a webhook must be an object")
        was = before.get(hook.get("id")) or {}
        url = str(hook.get("url") or was.get("url") or "").strip()
        if "…" in url:  # as it was shown, so it was not changed
            url = was.get("url", "")
        parts = urllib.parse.urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname or len(url) > 1000 or re.search(r"[\s\x00-\x1f]", url):
            raise ValueError("the webhook's address must start with http:// or https://")
        kind = hook.get("format", was.get("format", "json"))
        events = hook.get("events", was.get("events", ["bird"]))
        if kind not in FORMATS:
            raise ValueError("format must be one of " + ", ".join(FORMATS))
        if not isinstance(events, list) or not set(map(str, events)) <= set(EVENTS):
            raise ValueError("events must be some of " + ", ".join(EVENTS))
        secret = hook.get("secret")
        return {"id": str(was.get("id") or secrets.token_hex(4)), "name": str(hook.get("name") or was.get("name") or FORMATS[kind]).strip()[:60], "url": url, "format": kind,
                "events": [e for e in EVENTS if e in events], "picture": _bool(hook.get("picture", was.get("picture", True)), "picture"),
                "on": _bool(hook.get("on", was.get("on", True)), "on"), "secret": str(was.get("secret") or "") if secret is None else str(secret)[:200]}

    def save(self, changes: dict, write) -> None:
        with self.lock:
            values = self._clean(changes, self.values)
            write(self.path, values)
            self.values = values

    def describe(self) -> dict:
        """For the page. Addresses often hold a key, so most of them stays here."""
        def shown(h):
            parts = urllib.parse.urlsplit(h["url"])
            tail = parts.path + ("?" + parts.query if parts.query else "")
            return {**{k: v for k, v in h.items() if k != "secret"}, "url": f"{parts.scheme}://{parts.hostname}{f':{parts.port}' if parts.port else ''}{tail[:8]}" + ("…" if len(tail) > 8 else ""),
                    "has_secret": bool(h["secret"]), "last": self.results.get(h["id"])}
        with self.lock:
            return {**self.values, "webhooks": [shown(h) for h in self.values["webhooks"]], "choices": {"events": EVENTS, "formats": FORMATS, "pick": PICK}}

    # ---- deciding ------------------------------------------------------------

    def quiet_now(self, now: float) -> bool:
        q = self.values["quiet"]
        clock = datetime.fromtimestamp(now, self.db.tz).strftime("%H:%M")
        if not q["on"] or q["from"] == q["to"]:
            return False
        return q["from"] <= clock < q["to"] if q["from"] < q["to"] else clock >= q["from"] or clock < q["to"]

    def seen_before(self, species: str, visit_id: int, since: float = 0.0) -> int:
        with self.db.lock, self.db._connect() as conn:
            return conn.execute("SELECT COUNT(DISTINCT id) AS n FROM sightings WHERE species = ? AND id != ? AND ts >= ?", (species, visit_id, since)).fetchone()["n"]

    def worth(self, visit: dict, now: float) -> tuple[bool, list[str]]:
        """Whether a visit is worth an alert, and which kinds in it have never been here."""
        names = [visit["species"]] + [b["species"] for b in visit.get("also") or []]
        sure = {b["species"]: b.get("confidence") for b in [visit, *(visit.get("also") or [])]}
        new = [n for n in names if (sure[n] is None or sure[n] >= CERTAIN) and not self.seen_before(n, visit["id"])]
        pick = self.values["birds"]["pick"]
        if pick == "all":
            return True, new
        if pick == "new":
            return bool(new), new
        if pick == "chosen":
            return any(n.lower() in {s.lower() for s in self.values["birds"]["species"]} for n in names), new
        if pick == "rare":
            return any(self.seen_before(n, visit["id"], now - 30 * 86400) < RARE for n in names), new
        midnight = datetime.fromtimestamp(now, self.db.tz).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        return any(not self.seen_before(n, visit["id"], midnight) for n in names), new

    # ---- telling -------------------------------------------------------------

    def bird(self, visit: dict) -> bool:
        """A visitor has got its name. Returns whether that is worth an alert."""
        now = time.time()
        if not visit.get("species") or visit.get("empty") or now - float(visit["ts"]) > 6 * 3600:  # nobody wants to hear about old recordings
            return False
        worth, new = self.worth(visit, now)
        if new:
            self.send("new_species", self._about(visit, f"First {' and '.join(new)} here!"), now)
        if worth:
            self.send("bird", self._about(visit), now, skip={"new_species"} if new else set())
        return worth and not self.quiet_now(now)

    def _about(self, visit: dict, title: str = "") -> dict:
        birds = [visit] + (visit.get("also") or [])
        names = " + ".join(b["species"] + (f" ×{b['count']}" if (b.get("count") or 1) > 1 else "") for b in birds)
        sure = visit.get("confidence")
        base = str(self.public_url() or "").rstrip("/")
        return {"title": title or names, "message": f"{names} at {self.camera_name(visit.get('camera') or '')}" + (f", {round(sure * 100)}% sure" if sure else ""),
                "visit_id": visit["id"], "time": visit.get("time"), "camera": visit.get("camera"),
                "species": visit["species"], "count": visit.get("count") or 1, "confidence": sure,
                "also": [{"species": b["species"], "count": b.get("count") or 1} for b in visit.get("also") or []],
                "_picture": visit.get("snapshot_path"), **({"link": f"{base}/#/birds"} if base else {})}

    def send(self, event: str, about: dict, now: float | None = None, skip: set = frozenset()) -> int:
        """Hand an alert to every webhook that wants it. Returns how many that are."""
        now = now or time.time()
        if event not in URGENT and self.quiet_now(now):
            return 0
        about = {"title": TITLES.get(event, "Roost"), "message": "", **about}
        with self.lock:
            hooks = [h for h in self.values["webhooks"] if h["on"] and event in h["events"] and not skip & set(h["events"])]
        for h in hooks:
            try:
                self.jobs.put_nowait((h, event, about, now))
            except queue.Full:
                self.results[h["id"]] = {"ok": False, "at": now, "text": "too many alerts at once"}
        if hooks:
            self._work()
        return len(hooks)

    def test(self, hook_id: str) -> dict:
        with self.lock:
            hook = next((h for h in self.values["webhooks"] if h["id"] == hook_id), None)
        if hook is None:
            raise ValueError("save the webhook first")
        self._deliver(hook, "test", {"title": "Hello from Roost", "message": "This webhook works."}, time.time(), tries=(0,))
        return self.results[hook_id]

    def _work(self) -> None:
        with self.lock:
            if self.worker and self.worker.is_alive():
                return
            self.worker = threading.Thread(target=self._loop, daemon=True, name="roost-webhooks")
            self.worker.start()

    def _loop(self) -> None:
        while True:
            hook, event, about, at = self.jobs.get()
            try:
                self._deliver(hook, event, about, at)
            except Exception as exc:  # the next one must still go out
                print(f"roost: webhook failed: {exc!r}", flush=True)
            finally:
                self.jobs.task_done()

    def _picture(self, about: dict) -> bytes:
        rel = str(about.get("_picture") or "")
        if not re.fullmatch(r"snapshots/[A-Za-z0-9_-]+\.jpg", rel):
            return b""
        try:
            path = self.data / rel
            return path.read_bytes() if path.stat().st_size <= MAX_PICTURE else b""
        except OSError:
            return b""

    def build(self, hook: dict, event: str, about: dict, at: float) -> urllib.request.Request:
        """The request the service wants."""
        title, message, link = about["title"], about["message"], about.get("link")
        picture = self._picture(about) if hook["picture"] else b""
        headers = {"User-Agent": "Roost"}
        if hook["format"] == "discord":
            embed = {"title": title, "description": message, "timestamp": datetime.fromtimestamp(at, self.db.tz).isoformat(timespec="seconds"),
                     **({"url": link} if link else {}), **({"image": {"url": "attachment://bird.jpg"}} if picture else {})}
            body = {"username": "Roost", "embeds": [embed], "allowed_mentions": {"parse": []}}
            if picture:
                edge = "roost" + secrets.token_hex(12)
                data = (f"--{edge}\r\nContent-Disposition: form-data; name=\"payload_json\"\r\nContent-Type: application/json\r\n\r\n{json.dumps(body)}\r\n"
                        f"--{edge}\r\nContent-Disposition: form-data; name=\"files[0]\"; filename=\"bird.jpg\"\r\nContent-Type: image/jpeg\r\n\r\n").encode() + picture + f"\r\n--{edge}--\r\n".encode()
                headers["Content-Type"] = f"multipart/form-data; boundary={edge}"
            else:
                data, headers["Content-Type"] = json.dumps(body).encode(), "application/json"
        elif hook["format"] == "slack":
            safe = lambda s: s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            data = json.dumps({"text": f"*{safe(title)}*" + (f"\n{safe(message)}" if message else "") + (f"\n<{link}|Open Roost>" if link else "")}).encode()
            headers["Content-Type"] = "application/json"
        elif hook["format"] == "ntfy":
            plain = lambda s: "=?UTF-8?B?" + base64.b64encode(s.encode()).decode() + "?="  # headers are ASCII
            headers.update({"Title": plain(title), "Tags": {"battery": "low_battery", "camera": "camera", "squirrel": "chipmunk"}.get(event, "bird"),
                            **({"Click": link} if link else {})})
            if picture:
                data, headers["Filename"], headers["Message"], headers["Content-Type"] = picture, "bird.jpg", plain(message or title), "image/jpeg"
            else:
                data, headers["Content-Type"] = (message or title).encode(), "text/plain; charset=utf-8"
        else:
            body = {"source": "roost", "event": event, "at": int(at), **{k: v for k, v in about.items() if not k.startswith("_")}}
            if picture:
                body["picture"] = "data:image/jpeg;base64," + base64.b64encode(picture).decode()
            data, headers["Content-Type"] = json.dumps(body).encode(), "application/json"
            if hook["secret"]:
                headers["X-Roost-Signature"] = "sha256=" + hmac.new(hook["secret"].encode(), data, hashlib.sha256).hexdigest()
        return urllib.request.Request(hook["url"], data=data, headers=headers, method="POST")

    def _deliver(self, hook: dict, event: str, about: dict, at: float, tries=TRIES) -> None:
        opener = urllib.request.build_opener(_Stay)
        for wait in tries:
            time.sleep(wait)
            try:
                with opener.open(self.build(hook, event, about, at), timeout=15) as r:
                    self.results[hook["id"]] = {"ok": True, "at": time.time(), "text": f"sent ({r.status})"}
                    return
            except urllib.error.HTTPError as exc:
                self.results[hook["id"]] = {"ok": False, "at": time.time(), "text": f"the service answered {exc.code}"}
                if exc.code < 500 and exc.code != 429:
                    return  # asking again would not change that
            except (OSError, ValueError) as exc:
                reason = getattr(exc, "reason", exc)
                self.results[hook["id"]] = {"ok": False, "at": time.time(), "text": f"could not be reached: {str(reason)[:120]}"}
