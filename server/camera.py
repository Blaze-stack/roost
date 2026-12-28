"""The camera's own connection to Roost.

The camera runs roost-agent (firmware/agent). It calls in every few seconds, directly on the home
network or through the tunnel from anywhere else, so Roost never has to reach into the network the
camera is on. The answer to a call can ask for live video, a restart or an update.

Every request and every answer is signed with a key that only this Roost and the camera know:

    request   X-Roost-Sign = HMAC-SHA256(key, "request\\n" path "\\n" time "\\n" nonce "\\n" sha256(body))
    answer    X-Roost-Sign = HMAC-SHA256(key, "answer\\n" nonce "\\n" status "\\n" sha256(body))

So a stolen address is not enough to upload, a recorded request cannot be used twice, and the camera
takes orders and new software from nobody else, even on the unencrypted home connection.
"""
from __future__ import annotations

import hashlib
import hmac
import io
import json
import os
import re
import secrets
import struct
import threading
import time
import zipfile
from pathlib import Path
from urllib.parse import urlsplit

import night
from fw_validate import validate_fw
from wake import WakeLink, note

CLOCK_SLACK = 120
INSTALL_LIMIT = 20 * 60
ONLINE_AFTER = 90  # seconds without a call before the camera counts as offline
FILES = Path(__file__).resolve().parent / "camera_files"
AGENT = FILES / "roost" / "roost-agent"
MAX_PART = 128 * 1024


MAX_WAIT = 45  # a button press the camera has not taken by then is dropped, not carried out late

# Roost's settings and the names the camera's own program stores them under, with its values.
_switch, _number = (lambda v: int(bool(v))), int
_seconds, _millis = (lambda v: int(str(v)[:-1])), (lambda v: int(str(v)[:-1]) * 1000)
SETTINGS = {
    ("pir", "pirSensor"): ("detectEnable", _switch),
    ("pir", "pirSensitivity"): ("detectSensitivity", {"high": 10, "mid": 100, "low": 200}.__getitem__),
    ("pir", "pirRecordTime"): ("detectPushRecPeriod", _millis),
    ("pir", "sdCardPirRecordTime"): ("detectLocalRecPeriod", _millis),
    ("pir", "pirCooldown"): ("coolDownSec", _seconds),
    ("pir", "pirRecordingImageQuality"): ("pirRecordImageQuality", {"auto": 0, "low": 1, "medium": 2, "high": 3}.__getitem__),
    ("audio", "liveAudioToggleOn"): ("liveVoiceSwitch", _switch),
    ("audio", "recordingAudioToggleOn"): ("recordVoiceSwitch", _switch),
    ("audio", "liveSpeakerVolume"): ("talkVol", _number),
    ("audio", "voiceVolumeSwitch"): ("audioVoiceswitch", _switch),
    ("audio", "voiceVolume"): ("audioVoicevol", _number),
    ("audio", "alarmVolume"): ("audioAlarmvol", _number),
    ("image", "nightVisionMode"): ("nightVisionMode", _number),
    ("image", "mirrorFlip"): ("mirorFlipStatus", _number),
    ("power", "chargeAutoPowerOnSwitch"): ("chgAutoPwrOnSwitch", _switch),
    ("power", "chargeAutoPowerOnCapacity"): ("chgAutoPwrOnCapacity", _number),
}


def _rests(wanted: dict) -> dict:
    """The camera keeps one rest time for recordings that go to VicoHome and one for those on its SD card. Only the
    second one counts here: its Wi-Fi chip then leaves the motion sensor alone until the time is over."""
    if "coolDownSec" not in wanted:
        return wanted
    return {**wanted, "coolDownEnable": 1, "sdRecordCooldownEnable": 1, "sdRecordCooldownSec": wanted["coolDownSec"]}


AT_ONCE = {"nightVisionMode", "audioAlarmvol"}  # all others count from the next start of the camera


# ---- sleeping: see SleepKeeper
SETTLE = 45  # seconds the camera stays awake after a start, a viewer or a button
LINGER = (0, 5, 15, 45)  # and after the recording it woke up for has arrived; the first is the usual choice
NIGHT_LOOK = 3 * 3600  # seconds between two looks at Roost in the hours in which it sleeps through, in case they were changed
LOOK_IN = (15, 5, 30, 60, 180)  # minutes between two looks at Roost while it sleeps and nothing can wake it from here
# Ways the agent can write Roost's address for the Wi-Fi chip, the likely ones first. At home only the plain ones: the
# chip checks certificates, Roost's own is not good enough for it, and after a few refused ones the chip starts over.
HOME_WAYS, WEB_WAYS = (1, 3, 4), (5, 6, 7, 8)
GONE_AFTER = 12  # allowed to sleep and silent for this long: it is asleep
SILENT_AFTER = 60
CHIP_TRY = 25  # how long to wait for the Wi-Fi chip before writing Roost's address another way
WAKE_GIVE_UP = 75  # the camera should be back this long after the first WAKE_UP
FIRST_ALARM, ALARM = 600, 6 * 3600  # it starts by itself after this, should the wake-up not work
FIRST_REST = 120  # the same for the first time when its Wi-Fi chip cannot get through to Roost: only then can Connect reach it


class BadSignature(Exception):
    pass


class WrongClock(Exception):
    """Signed correctly, but the camera's clock is off. args[0] is the nonce to answer with."""


def check_firmware(data: bytes) -> str:
    """Refuse anything that is not a plain update package for this camera. Returns its version."""
    return validate_fw(data)["version"]


class CameraLink:
    def __init__(self, data: Path):
        self.path = Path(data) / "camera.json"
        self.fw_path = Path(data) / "camera-firmware.fw"
        self.lock = threading.RLock()
        self.nonces: dict[str, float] = {}
        self.seen = 0.0
        self.via = ""
        self.info: dict = {}
        self.command: tuple[str, float] | None = None
        self.buttons: list[dict] = []  # light and siren, oldest first: {"id", "what", "at"}
        self.setting: tuple[str, dict] | None = None  # the settings being sent right now
        self.last_control, self.retry_settings = "", 0.0
        self.update: dict | None = None
        self.last_update: dict | None = None
        self.saved: dict = {}
        self.wake = WakeLink(self.wake_token)
        self.saver = lambda: False  # whether the camera may sleep right now, set by the server
        self.watched = lambda: False  # whether somebody wants live video
        self.people = lambda: True  # and whether that is somebody, or only Roost recording what moves
        self.big_picture = lambda: self.saved.get("live_quality") == "high"
        self.card = None  # questions about the SD card, see card.py
        self.stopped = False
        self.busy = time.time()  # the last start, viewer or button
        self.roused = 0.0  # like busy, when the reason was motion and nothing else
        self.night_ends = lambda now: 0.0  # when the hours end in which nothing should wake it, 0 when it is none of them
        self.rests_until = lambda: 0.0  # the end of the rest after the last recording, set by the server
        self.through = 0.0  # until when it was told to sleep through, with nothing connected to it
        self.told = False  # the last answer allowed it to sleep
        self.nap = False  # "Sleep Now"
        self.chip: tuple[int, float] | None = None  # the way of writing the address being tried, and since when
        self.chip_given_up = False
        self.probed: list[dict] = []  # its last answers
        self.probing = 0.0  # until when the camera should send the chip's raw answers about power, for finding out what they mean
        self.away = 0  # how often in a row the camera has started on the web address
        self.unlinked = False  # the chip can connect, but does not this time: sleep without it
        self.linked_way = -1  # the address the chip was given last, and since when a connection counts for it
        self.linked_since = 0.0
        self.waking: tuple[float, int] | None = None  # first WAKE_UP, how many so far
        self.proving = False  # the first sleep: wake it again to see that it works
        self.asleep_since = 0.0
        # Cloudflare's answer to a web socket is some 700 bytes. The camera's Wi-Fi chip has room for 256, and
        # trying anyway has made the camera start over, so there is no point.
        self.long_answers = False
        self.motion = lambda: True  # whether the motion sensor should be on, set by the server
        self.lan_needed = lambda: False  # whether Roost itself opens the camera's video server, set by the server
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(saved, dict) and re.fullmatch(r"[0-9a-f]{64}", str(saved.get("key"))):
                self.saved = {**saved, "wanted": _rests(saved["wanted"])} if isinstance(saved.get("wanted"), dict) else saved
                self.linked_way = (saved.get("wake") or {}).get("way", -1)
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as exc:
            print(f"roost: ignoring unreadable camera.json: {exc}", flush=True)
        try:
            self.agent = AGENT.read_bytes()
        except OSError:
            self.agent = b""
        self.agent_build = hashlib.sha256(self.agent).hexdigest()[:12] if self.agent else ""

    # ---- pairing -----------------------------------------------------------

    def _save(self) -> None:
        tmp = self.path.with_name("camera.json.tmp")
        tmp.unlink(missing_ok=True)
        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as fh:
            json.dump(self.saved, fh, indent=2)
        os.replace(tmp, self.path)

    def remember(self, **facts) -> None:
        """Keep something that was learned about this camera."""
        with self.lock:
            self.saved = {**self.saved, **facts}
            self._save()

    @staticmethod
    def clean_home(value) -> str:
        home = str(value or "").strip()
        if not home:
            return ""
        m = re.fullmatch(r"(\d{1,3}(?:\.\d{1,3}){3})(?::(\d{1,5}))?", home)
        if not m or max(map(int, m[1].split("."))) > 255 or not 0 < int(m[2] or 8787) < 65536:
            raise ValueError("the home address must be an IP address, like 192.168.7.20:8787")
        return f"{m[1]}:{m[2] or 8787}"

    @staticmethod
    def clean_url(value) -> str:
        url = str(value or "").strip().rstrip("/")
        if not url:
            return ""
        parts = urlsplit(url if "://" in url else "https://" + url)
        if (parts.scheme != "https" or parts.path or parts.query or parts.username
                or not re.fullmatch(r"(?=.{4,128}$)[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+", parts.hostname or "")):
            raise ValueError("the web address must look like https://roost.example.com")
        return "https://" + parts.netloc.lower()

    def setup(self, data: dict) -> None:
        """Save how the camera finds Roost. The key stays the same unless new_key is set."""
        if not isinstance(data, dict) or set(data) - {"home", "url", "direct", "install", "live_quality", "auto_update", "lan_feed", "new_key", "linger", "look_in", "night", "lamp"}:
            raise ValueError("unknown setting")
        saved = dict(self.saved)
        if "home" in data:
            saved["home"] = self.clean_home(data["home"])
        if "url" in data:
            saved["url"] = self.clean_url(data["url"])
        if "direct" in data:
            saved["direct"] = self.clean_home(data["direct"])
        for name, allowed in (("install", ("no", "yes")), ("live_quality", ("normal", "high")), ("auto_update", ("no", "yes")), ("lan_feed", ("no", "yes"))):
            if name in data:
                if data[name] not in allowed:
                    raise ValueError(f"{name} must be one of: {', '.join(allowed)}")
                saved[name] = data[name]
        for name, allowed in (("linger", LINGER), ("look_in", LOOK_IN)):
            if name in data:
                if type(data[name]) is not int or data[name] not in allowed:
                    raise ValueError(f"{name} must be one of: {', '.join(map(str, allowed))}")
                saved[name] = data[name]
        if "night" in data:
            saved["night"] = night.clean(data["night"], saved.get("night"))
        if "lamp" in data:
            if data["lamp"] not in ("on", "off"):
                raise ValueError("lamp must be on or off")
            saved["lamp"] = data["lamp"]
        if data and set(data) <= {"linger", "look_in", "night", "lamp"}:  # these can wait for the addresses
            with self.lock:
                self.saved = saved
                self._save()
            return
        if not saved.get("home") and not saved.get("url"):
            raise ValueError("enter at least one address where the camera can find Roost")
        with self.lock:
            if data.get("new_key") is True or not saved.get("key"):
                saved["key"] = secrets.token_hex(32)
                self.seen, self.info, self.update, self.command = 0.0, {}, None, None
                self.buttons, self.setting = [], None
                saved.pop("applied", None)
                saved.pop("wake", None)
                saved.pop("proofs", None)
                self.wake.close()
                self._forget_chip()
            self.saved = saved
            self._save()

    def paired(self) -> bool:
        return bool(self.saved.get("key"))

    def wake_token(self) -> str:
        """What the Wi-Fi chip says to prove it is this camera. The agent works it out the same way."""
        return hmac.new(bytes.fromhex(self.saved["key"]), b"wake", hashlib.sha256).hexdigest()[:32] if self.paired() else ""

    def key_id(self) -> str:
        """Tells keys apart without giving anything away."""
        return hashlib.sha256(b"id" + bytes.fromhex(self.saved["key"])).hexdigest()[:12] if self.paired() else ""

    def rest(self) -> int:
        """How long it may sleep before it looks in by itself, in seconds."""
        return 60 * (self.saved.get("look_in") or LOOK_IN[0])

    @staticmethod
    def clean_wifi(name, password) -> tuple[str, str]:
        name, password = str(name or ""), str(password or "")
        if not name:
            return "", ""
        if len(name.encode()) > 32:
            raise ValueError("the Wi-Fi name is too long: 32 characters at most")
        if password and not 8 <= len(password.encode()) <= 63:
            raise ValueError("a Wi-Fi password has 8 to 63 characters")
        if re.search(r"[\x00-\x1f]", name + password):
            raise ValueError("the Wi-Fi name or password has a character that cannot be right")
        return name, password

    def conf(self, camera_name: str, home: str, url: str, wifi: tuple[str, str] = ("", "")) -> str:
        """The camera's settings file, with this Roost's key filled in."""
        home, _, port = home.partition(":")
        name = re.sub(r'[^ !#-\[\]-~]', "", camera_name)[:48] or "birdfeeder"
        values = {"server": home, "port": port or "8787", "url": url, "key": self.saved["key"],
                  "camera": name, "install": self.saved.get("install") or "yes",
                  "live_quality": self.saved.get("live_quality") or "normal",
                  "wifi_name": wifi[0].encode().hex(), "wifi_password": wifi[1].encode().hex()}
        text = (FILES / "roost" / "roost.conf").read_text(encoding="utf-8").replace("\r\n", "\n")
        for k, v in values.items():
            text, n = re.subn(rf"(?m)^{k}=.*$", lambda _m, k=k, v=v: f"{k}={v}", text)
            if n != 1:
                raise ValueError(f"camera_files/roost/roost.conf has no {k}= line")
        return text

    def card_zip(self, camera_name: str, wifi: tuple[str, str] = ("", "")) -> bytes:
        """Everything that goes on the SD card, with this camera's settings and key filled in."""
        if not self.paired() or not self.agent:
            raise ValueError("save the camera's connection first")
        conf = self.conf(camera_name, self.saved.get("home") or "", self.saved.get("url") or "", wifi)
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for path in sorted(FILES.rglob("*")):
                if not path.is_file():
                    continue
                body = path.read_bytes()
                if path.name == "roost.conf":
                    body = conf.replace("\n", "\r\n").encode()
                elif path.suffix == ".sh":
                    body = body.replace(b"\r\n", b"\n")
                z.writestr(path.relative_to(FILES).as_posix(), body)
        return out.getvalue()

    # ---- signatures --------------------------------------------------------

    def _sign(self, *parts) -> str:
        return hmac.new(bytes.fromhex(self.saved["key"]), "\n".join(map(str, parts)).encode(), hashlib.sha256).hexdigest()

    def signed_by(self, path: str, headers) -> bool:
        """Whether this request carries this camera's signature. check() does the rest."""
        if not self.paired():
            return False
        parts = [headers.get(k) or "" for k in ("X-Roost-Time", "X-Roost-Nonce", "X-Roost-Body")]
        return hmac.compare_digest(self._sign("request", path, *parts).encode(), (headers.get("X-Roost-Sign") or "").encode("utf-8", "replace"))

    def check(self, path: str, headers) -> str:
        """Check a request before reading its body. Returns the nonce the answer must be signed with."""
        stamp, nonce = headers.get("X-Roost-Time") or "", headers.get("X-Roost-Nonce") or ""
        body, sign = headers.get("X-Roost-Body") or "", headers.get("X-Roost-Sign") or ""
        if not (self.paired() and re.fullmatch(r"\d{1,12}", stamp) and re.fullmatch(r"[0-9a-f]{32}", nonce)
                and re.fullmatch(r"[0-9a-f]{64}", body) and re.fullmatch(r"[0-9a-f]{64}", sign)
                and hmac.compare_digest(self._sign("request", path, stamp, nonce, body), sign)):
            raise BadSignature
        now = time.time()
        if abs(now - int(stamp)) > CLOCK_SLACK:
            raise WrongClock(nonce)
        with self.lock:
            self.nonces = {k: t for k, t in self.nonces.items() if now - t < 2 * CLOCK_SLACK + 10}
            if nonce in self.nonces:
                raise BadSignature
            self.nonces[nonce] = now
        return nonce

    def answer_sign(self, nonce: str, status: int, body: bytes) -> str:
        return self._sign("answer", nonce, status, hashlib.sha256(body).hexdigest())

    # ---- calls from the camera ---------------------------------------------

    def called(self, info: dict, tunnelled: bool, long_answers: bool = False) -> dict:
        """Note what a poll reported. Returns the cleaned report."""
        clean = {}
        for k, kind in (("agent", str), ("build", str), ("system", str), ("camera", str), ("ip", str), ("update", str), ("done", str), ("video", str),
                        ("uptime", int), ("rssi", int), ("wake", int), ("update_at", int), ("moves", int), ("card_mb", int), ("card_free_mb", int),
                        ("battery", int), ("millivolts", int), ("charge_mv", int), ("charge_ma", int), ("probe", str), ("power_flags", int), ("signals", str), ("before", str), ("chip", int), ("charging", bool), ("can_sleep", bool), ("sleeping", bool),
                        ("trial", bool), ("started", bool), ("internet_blocked", bool), ("card", bool), ("controls", bool), ("light", bool), ("can_rest", bool), ("dark", bool), ("lamp", bool), ("recording", bool), ("lan_closed", bool)):
            v = info.get(k)
            if type(v) is kind:
                clean[k] = v[:420 if k == "probe" else 120] if kind is str else v
        if clean.get("probe"):
            self.probed = [*self.probed[-19:], {"at": int(time.time()), "charging": clean.get("charging"), "mv": clean.get("millivolts"), "in_mv": clean.get("charge_mv"), "in_ma": clean.get("charge_ma"), "raw": clean["probe"]}]
        if clean.get("battery") == 1 and clean.get("millivolts", 0) > 3300:
            clean.pop("battery")  # it has not looked yet
        with self.lock:
            via = "tunnel" if tunnelled else "home"
            if via != self.via:
                self.chip_given_up = self.unlinked = False  # what did not work from the other network may work from this one
            self.seen, self.via = time.time(), via
            self.long_answers = long_answers
            if "agent" in clean:  # a full report, not just an update note
                self._back(clean)
                self.info = clean
            self._answered(clean.get("done", ""))
            self._keep_up_to_date()
            up = self.update
            if up:
                uid, _, what = clean.get("update", "").partition(" ")
                if uid == up["id"] and what:
                    up["state"] = what
                    if what == "installing":
                        up.setdefault("installing", time.time())
                    if what.startswith(("finished", "failed")):
                        self._end_update(what)
                elif "agent" in clean:
                    up["at"] = clean.get("update_at", up["at"])
        return clean

    def touch(self) -> None:
        if self.seen:
            self.seen = time.time()

    def _keep_up_to_date(self) -> None:
        """Give the camera the software that came with this Roost. A version it could not start is not tried again."""
        build = self.info.get("build")
        if (build and self.agent and build != self.agent_build and not self.update and not self.info.get("trial")
                and self.saved.get("auto_update") != "no" and self.saved.get("refused") != self.agent_build):
            self._start("agent", self.agent_build, len(self.agent), hashlib.sha256(self.agent).hexdigest())

    def _end_update(self, what: str) -> None:
        up, self.update = self.update, None
        if up:
            if up["kind"] == "agent" and not what.startswith("finished"):
                self.saved = {**self.saved, "refused": up["version"]}
                self._save()
            self.last_update = {"id": up["id"], "kind": up["kind"], "version": up["version"], "result": what, "ended": int(time.time())}
            if up["kind"] == "firmware":
                self.fw_path.unlink(missing_ok=True)

    def _tidy(self) -> None:
        up = self.update
        if up and up["state"] == "installing" and time.time() - up.get("installing", time.time()) > INSTALL_LIMIT:
            self._end_update("failed: the camera has not come back since it started installing")

    # ---- sleeping and waking ---------------------------------------------------
    #
    # The camera only gets to sleep once its Wi-Fi chip is connected to Roost, and it keeps sleeping
    # only after Roost has seen it wake up again. If that fails, it stays awake like before.

    def asleep(self) -> bool:
        """It was allowed to sleep and has gone quiet."""
        if self.through and time.time() - self.seen > GONE_AFTER:
            return time.time() < self.through + 900
        if not self.seen:  # Roost has just started, and only the Wi-Fi chip has called
            return self.wake.connected() and time.monotonic() - self.wake.since > GONE_AFTER
        silent = time.time() - self.seen
        if silent > SILENT_AFTER and self.wake.connected():  # it went to sleep without telling: its Wi-Fi chip is still there
            return True
        return (self.told or self.info.get("sleeping") is True) and GONE_AFTER < time.time() - self.seen < ALARM + 900

    def _forget_chip(self) -> None:
        self.chip, self.chip_given_up, self.unlinked, self.waking, self.proving = None, False, False, None, False

    def _proof(self) -> dict:
        """What is known about waking it on the network it is on now."""
        return self._proof_on(self.ways())

    def _proof_on(self, ways) -> dict:
        for proof in ((self.saved.get("proofs") or {}).get("web" if ways is WEB_WAYS else "home"), self.saved.get("wake")):
            if isinstance(proof, dict) and proof.get("way", ways[0]) in ways:
                return proof
        return {}

    def alone(self) -> bool:
        """Its Wi-Fi chip cannot get through to Roost, so Roost cannot wake it."""
        return self.unlinked or bool(self.through) or bool(self._proof().get("alone"))

    def _prove(self, **proof) -> None:
        net = "web" if self.ways() is WEB_WAYS else "home"  # a stay on the other network does not undo what is known about this one
        self.saved = {**self.saved, "wake": proof, "proofs": {**(self.saved.get("proofs") or {}), net: proof}}
        self._save()

    def ask_about_power(self) -> dict:
        """The chip's raw answers about power and light, which the camera sends for the next minutes when it is awake."""
        self.probing = time.time() + 900
        return {"until": int(self.probing), "answers": self.probed}

    def _saver(self) -> str:
        """What the camera remembers for its next start: how to write the address for its chip. That also tells it on
        which network to look first, and one that starts on the web address stays there while its days are short."""
        if not self.saver() or not self._proof().get("proven"):
            return "0"
        home = self._proof_on(HOME_WAYS)
        if self.via == "tunnel" and home.get("proven") and self.away < 3:
            return str(home.get("way", HOME_WAYS[0]) + 1)
        return "a" if self._proof().get("alone") else str(self.chip_way() + 1)

    def retry_sleep(self) -> None:
        """Forget that waking failed and try again."""
        with self.lock:
            saved = dict(self.saved)
            saved.pop("wake", None)
            saved.pop("proofs", None)
            self.saved = saved
            self._save()
            self._forget_chip()
            self.busy = time.time()

    def sleep_now(self) -> bool:
        """Skip the wait. Returns whether the camera can sleep at all."""
        with self.lock:
            self.nap = self.online() and self.info.get("can_sleep") is True and (self.alone() or self._linked()) and not self._proof().get("failed")
            return self.nap

    def _back(self, clean: dict) -> None:
        """A full report came in. See whether the camera has just started, and why."""
        started = clean.get("started") is True
        if started or clean.get("sleeping") is False:
            self.through = 0.0
        was_down = self.info.get("sleeping") is True
        if started and self.alone() and self.asleep_since and not self._proof().get("proven"):
            way = self.chip_way()
            if time.time() - self.asleep_since < FIRST_REST + 180:
                self._prove(way=way, alone=True, proven=True)
            else:
                self._prove(way=way, alone=True, failed="the camera did not wake up by itself")
        if not started and not (was_down and clean.get("sleeping") is False):
            return
        if not started and self.roused and time.time() - self.roused < SETTLE and clean.get("uptime", SETTLE) < SETTLE:
            return  # its first word after waking up was still from before. This is no second start
        self.busy, self.nap, self.asleep_since = time.time(), False, 0.0
        self.roused = self.busy if started and clean.get("wake") == 0 else 0.0
        if not started:
            return
        waking, self.waking, self.proving, self.chip_given_up, self.unlinked = self.waking, None, False, False, False
        self.chip = None  # what the chip was told before counts for nothing now
        self.away = 0 if self.via == "home" else self.away + 1
        note(f"the camera started, reason {clean.get('wake')}, on the {'home network' if self.via == 'home' else 'web address'}")
        if waking and waking[1] and clean.get("wake") != 0 and not self._proof().get("proven"):  # 0 is motion
            self._prove(proven=True, way=self.chip_way(), seconds=round(time.time() - waking[0]))

    def ways(self) -> range:
        """At home the chip gets Roost's home address, elsewhere its web address."""
        web = self.via == "tunnel" if self.via else (self.saved.get("wake") or {}).get("way") in WEB_WAYS
        return WEB_WAYS if web else HOME_WAYS

    def chip_way(self) -> int:
        way = self.info.get("chip", self._proof().get("way"))
        return way if type(way) is int and way in self.ways() else self.ways()[0]

    def _linked(self) -> bool:
        return self.wake.connected() and self.wake.since >= self.linked_since

    def _sleep_orders(self, live: bool, waiting: bool) -> list[str]:
        """Lines for the answer to a poll. Called with the lock held."""
        allowed, now = bool(self.saver()), time.time()
        if self.long_answers and self.via == "tunnel" and self.info.get("can_rest") and not self._proof():
            self._prove(way=self.ways()[0], alone=True)
        failed = self._proof().get("failed")
        self.told = False
        self.through = 0.0
        ends = self.night_ends(now) if "dark" in self.info else 0.0  # older camera software cannot switch its motion sensor off
        if ends - now > night.MOMENT and self.info.get("can_sleep") is True and self.info.get("can_rest") is True:
            plan, rested = self.saved.get("night") or {}, self.info.get("wake") == 6
            quiet = self.nap or now - self.busy > (15 if rested else SETTLE)
            if not plan.get("connect") or self.alone():
                lines = [f"saver={self._saver()}", "dark=1"]
                self.chip = None
                if live or waiting or self.buttons or self.setting or not quiet:
                    return lines
                self.told, self.through = True, min(ends, now + NIGHT_LOOK)
                note("the camera may sleep through")
                return lines + ["alone=1", f"sleep={max(60, int(self.through - now))}"]
            return ["dark=1"] + self._usual_orders(live, waiting, failed, True, now)
        return ["dark=0"] + self._usual_orders(live, waiting, failed, allowed, now)

    def _usual_orders(self, live: bool, waiting: bool, failed, allowed: bool, now: float) -> list[str]:
        alone = self.alone()
        lines = [f"saver={self._saver()}"]
        if not (allowed or self.nap) or failed or self.info.get("can_sleep") is not True:
            self.chip = None
            return lines
        if alone:
            self.chip = None
            rested = self.info.get("wake") == 6 and self._proof().get("proven")  # just the timer: only a look whether something is wanted
            if live or waiting or self.buttons or self.setting or not (self.nap or now - self.busy > (15 if rested else SETTLE)):
                return lines
            self.told = True
            return lines + ["alone=1", f"sleep={self.rest() if self._proof().get('proven') else FIRST_REST}"]
        if not self._linked() or "chip" not in self.info:  # the agent has to set it up after every start
            if self.chip_given_up:
                return lines
            if self.chip and self.chip[0] not in self.ways():
                self.chip = None  # on another network now: from the top
            way, since = self.chip or (self.chip_way(), 0.0)
            if self.chip and now - since > CHIP_TRY and self._proof().get("proven") and self.info.get("can_rest"):
                # This address has worked, so another one is not the answer, and the chip does not take all of them well.
                self.unlinked, self.chip = True, None
                note("the chip does not connect this time, so the camera sleeps without it")
                return lines
            if self.chip is None or now - since > CHIP_TRY:
                if self.chip is not None:
                    after = self.ways()[self.ways().index(way) + 1:]
                    way = after[0] if after else self.ways()[0]
                    if not after:
                        if not self._proof().get("proven"):
                            self.chip, self.chip_given_up = None, True
                            if self.info.get("can_rest"):  # it can still sleep, but only wakes by itself
                                self._prove(way=way, alone=True)
                                self.busy = now
                            return lines
                self.chip = (way, now)
                if way != self.linked_way:  # a connection to the old address says nothing about the new one
                    self.linked_way, self.linked_since = way, time.monotonic() if self.linked_way >= 0 else 0.0
                lines.append(f"chip={way}")
                note(f"the chip gets Roost's address, way {way}")
            return lines
        self.chip = None
        quiet = now - self.busy > SETTLE or self.nap
        if live or waiting or self.buttons or self.setting or not quiet:
            return lines
        self.told = True
        note("the camera may sleep")
        lines.append(f"sleep={ALARM if self._proof().get('proven') else FIRST_ALARM}")
        return lines

    def needed(self) -> bool:
        """Something can only be done while the camera is awake."""
        self.buttons = [b for b in self.buttons if time.time() < b["until"]]
        return bool(self.watched() or self.buttons or (self.card and self.card.waiting()) or self.command or self.setting
                    or (self.update and self.update["state"] != "installing")
                    or (self._missing() and time.time() > self.retry_settings))

    def tick(self) -> None:
        """Once a second: wake the camera when it is needed."""
        with self.lock:
            if self.watched():
                if self.people():
                    self.busy = time.time()
                elif self.busy == self.roused or time.time() - self.busy > SETTLE:
                    self.busy = self.roused = time.time()  # only for this recording
            if not self.asleep():
                return
            now = time.time()
            if not self.asleep_since:
                self.asleep_since, self.nap = now, False
                self.proving = not self._proof().get("proven")
            if self.alone():  # nothing can be sent to it
                return
            if self._proof().get("failed") or not self.needed() and not (self.proving and now - self.asleep_since > 15):
                self.waking = None
                return
            first, count = self.waking or (now, 0)
            if self.waking and now - first > WAKE_GIVE_UP:
                if self._proof().get("proven"):  # it has worked before: test it again next time
                    self._prove(way=self.chip_way())
                else:
                    self._prove(failed="the camera did not react to the wake-up signal", way=self.chip_way())
                self.wake.last = "the camera did not react to the wake-up signal"
                self.buttons, self.waking, self.proving = [], None, False
                self.asleep_since = now
                return
            if now - first < 3 * count:  # one every three seconds
                return
            if count and self.wake.status == "normal" and first <= self.wake.told > now - 12:  # it is starting already
                return
            self.waking = (first, count + 1)
        self.wake.wake(count)

    def start(self) -> None:
        def loop():
            while not self.stopped:
                time.sleep(1)
                try:
                    self.tick()
                except Exception as exc:  # keep going whatever happens
                    print(f"roost: sleep keeper: {exc!r}", flush=True)
        threading.Thread(target=loop, daemon=True, name="roost-sleep").start()

    def stop(self) -> None:
        self.stopped = True
        self.wake.close()

    def sleep_state(self) -> dict:
        """For the page: what the camera is doing and, if it cannot sleep, why."""
        proof = self._proof()
        if self.asleep():
            state = "waking" if self.waking and (self.needed() or self.proving) else "asleep"
        elif self.online():
            state = "falling_asleep" if self.info.get("sleeping") else "awake"
        else:
            state = "offline"
        why, alone = "", self.alone()
        ends = self.night_ends(time.time())
        if alone and state in ("asleep", "waking"):
            state, why = "asleep", f"It is asleep. Motion or a button wakes it, and it looks in every {self.rest() // 60} minutes. Connect starts then."
            if self.through:
                why = "It sleeps through, as set under Sleep hours. Neither motion nor Connect wakes it before they are over."
        if self.saver() and state == "awake":
            if ends and "dark" not in self.info:
                why = "Update the camera software, then it can sleep through the hours you set."
            elif ends:
                why = "It sleeps through soon, as set under Sleep hours."
            elif proof.get("failed"):
                why = proof["failed"][0].upper() + proof["failed"][1:] + ", so it stays awake."
            elif self.info.get("can_sleep") is None:
                why = "Update the camera software, then it can sleep."
            elif self.info.get("can_sleep") is False:
                why = ("Update the camera software. This version can only sleep on your home network."
                       if self.via == "tunnel" and str(self.info.get("agent", "")) < "3.1" else "This camera program does not let Roost control its sleep.")
            elif alone:
                why = (f"It sleeps when nobody needs it. Motion or a button wakes it, and it looks in every {self.rest() // 60} minutes. "
                       "Connect cannot wake it, because its Wi-Fi chip cannot get through to Roost's web address. "
                       "A direct address under Camera Connection solves that.")
            elif self.chip_given_up:
                why = "The camera's Wi-Fi chip did not connect to Roost, so nothing could wake it."
            elif not self.wake.connected():
                why = "Waiting for the camera's Wi-Fi chip to connect."
            elif not proof.get("proven"):
                why = "It sleeps for a moment soon, to test that Roost can wake it."
        return {"state": state, "why": why, "saver": bool(self.saver()), "proven": bool(proof.get("proven")),
                "failed": bool(proof.get("failed")) or self.chip_given_up and not alone, "alone": alone, "until": int(ends) or None, "rests_until": int(self.rests_until()) if state == "asleep" and self.rests_until() > time.time() else None, "wake_seconds": proof.get("seconds"),
                "chip": self.wake.connected(), "chip_note": self.wake.last}

    # ---- buttons and settings -----------------------------------------------

    def controls(self) -> bool:
        """The camera is there, or can be woken, and runs a version that can work the buttons."""
        return (self.online() or self.asleep()) and (self.info.get("controls") is True or not self.seen)

    def light(self) -> bool:
        """What the light is doing, or is about to do."""
        for b in reversed(self.buttons):
            if b["what"].startswith("light "):
                return b["what"] == "light 1"
        return self.online() and self.info.get("light") is True

    def press(self, what: str) -> bool:
        """light 1, light 0 or siren. Returns whether the camera can take it."""
        if not self.controls():
            return False
        with self.lock:
            kind = what.split()[0]
            self.buttons = [b for b in self.buttons if b["what"].split()[0] != kind][-3:]
            wait = WAKE_GIVE_UP if self.asleep() else MAX_WAIT
            self.buttons.append({"id": secrets.token_hex(4), "what": what, "until": time.time() + wait})
            self.busy = time.time()
        return True

    def recorded(self) -> None:
        """What moved has been recorded. If that is all the camera woke up for, it can sleep again. Every second counts for the battery."""
        with self.lock:
            if self.roused and self.busy == self.roused:
                self.busy = min(self.busy, time.time() - SETTLE + (self.saved.get("linger") or 0))

    def want(self, update: dict) -> bool:
        """Pass on settings that were just saved. The camera gets them now or when it is back."""
        if not self.paired():
            return False
        new = {}
        for (group, key), (name, convert) in SETTINGS.items():
            values = update.get(group)
            if isinstance(values, dict) and key in values:
                new[name] = convert(values[key])
        with self.lock:
            wanted = _rests({**self.saved.get("wanted", {}), **new})
            if wanted != self.saved.get("wanted", {}):
                self.saved = {**self.saved, "wanted": wanted}
                self._save()
        return self.controls()

    def _missing(self) -> dict:
        applied = self.saved.get("applied", {})
        return {k: v for k, v in self.saved.get("wanted", {}).items() if applied.get(k) != v}

    def _answered(self, done: str) -> None:
        uid, _, result = done.partition(" ")
        if not result:
            return
        early = "does not answer" in result and self.info.get("uptime", 999) < 60  # its own program is still starting: ask again
        for b in self.buttons:
            if b["id"] == uid:
                if early:
                    b["id"] = secrets.token_hex(4)
                    return
                self.buttons.remove(b)
                self.last_control = "" if result.startswith("ok") else result
                return
        if self.setting and self.setting[0] == uid:
            values, self.setting = self.setting[1], None
            if result.startswith("ok"):
                self.last_control = ""
                self.saved = {**self.saved, "applied": {**self.saved.get("applied", {}), **values}}
                self._save()
                if not self.update and (result != "ok" or set(values) - AT_ONCE):
                    self.command = ("restart", time.time())  # it reads its settings when it starts
            else:
                self.last_control, self.retry_settings = "" if early else result, time.time() + (6 if early else 300)

    def _next_control(self) -> str:
        """The one thing to do next, or nothing. Repeated until the camera has answered it."""
        if not (self.online() and self.controls()):
            return ""
        self.buttons = [b for b in self.buttons if time.time() < b["until"]]
        if self.buttons:
            return f"{self.buttons[0]['id']} {self.buttons[0]['what']}"
        if self.setting is None and not self.update and not self.command and time.time() > self.retry_settings:
            missing = self._missing()
            if missing:
                self.setting = (secrets.token_hex(4), missing)
        if self.setting:
            return f"{self.setting[0]} set " + ",".join(f"{k}={v}" for k, v in sorted(self.setting[1].items()))
        return ""

    def urgent(self) -> bool:
        """Something is waiting, so the camera should ask now, even in the middle of live video."""
        with self.lock:
            return bool((self.card and self.card.waiting()) or self.command or self._next_control())

    def orders(self, live: bool) -> bytes:
        """The answer to a poll: one name=value per line."""
        with self.lock:
            self._tidy()
            lines = [f"time={int(time.time())}", f"live={int(live)}"]
            command, self.command = self.command, None
            if command and time.time() - command[1] < WAKE_GIVE_UP:
                lines.append(f"command={command[0]}")
            up = self.update
            if up and up["state"] != "installing":
                lines.append(f"update={up['id']}:{up['kind']}:{up['size']}:{up['sha256']}")
            control = self._next_control()
            if control:
                lines.append(f"do={control}")
            card = self.card.order() if self.card and not up else ""
            if card:
                lines.append(card)
                self.busy = time.time()
            lines.append(f"quality={'high' if self.big_picture() else 'normal'}")
            lines.append(f"lan={int(self.saved.get('lan_feed') == 'yes' or bool(self.lan_needed()))}")
            lines.append(f"pir={int(bool(self.motion()))}")
            if self.saved.get("lamp"):
                lines.append(f"lamp={int(self.saved['lamp'] == 'on')}")
            home = self.saved.get("direct") or self.saved.get("home")
            if home:  # it may have changed since the files on the card were made
                lines.append(f"home={home}")
            if time.time() < self.probing:
                lines.append("probe=1")
            lines += self._sleep_orders(live, bool(up or command or control or card))
            lines.append(f"next={2 if up or live or card or self.chip else 5}")
        return ("\n".join(lines) + "\n").encode()

    def part(self, body: bytes) -> bytes | None:
        m = re.fullmatch(rb"([0-9a-f]{1,16}) (\d{1,9}) (\d{1,7})", body)
        with self.lock:
            up = self.update
            if not m or not up or m[1].decode() != up["id"]:
                return None
            at, n = int(m[2]), min(int(m[3]), MAX_PART)
            up["at"], up["state"] = at, "downloading"
            if up["kind"] == "agent":
                return self.agent[at:at + n]
        try:
            with self.fw_path.open("rb") as fh:
                fh.seek(at)
                return fh.read(n)
        except OSError:
            return None

    # ---- orders from the user ----------------------------------------------

    def online(self) -> bool:
        return time.time() - self.seen < ONLINE_AFTER

    def restart(self) -> None:
        if not self.online() and not self.asleep():
            raise ValueError("the camera is not connected right now")
        with self.lock:
            if self.update:
                raise ValueError("wait until the update is finished")
            self.command = ("restart", time.time())

    def _start(self, kind: str, version: str, size: int, sha: str) -> None:
        self.update = {"id": secrets.token_hex(4), "kind": kind, "version": version, "size": size, "sha256": sha,
                       "at": 0, "state": "waiting for the camera", "started": int(time.time())}

    def update_agent(self) -> None:
        if not self.agent:
            raise ValueError("this Roost has no camera software to install")
        with self.lock:
            if self.update:
                raise ValueError("an update is already running")
            if self.info.get("build") == self.agent_build:
                raise ValueError("the camera already has this version")
            self._start("agent", self.agent_build, len(self.agent), hashlib.sha256(self.agent).hexdigest())

    def update_firmware(self, data: bytes) -> str:
        version = check_firmware(data)
        with self.lock:
            if self.update:
                raise ValueError("an update is already running")
            if not self.online() and not self.asleep():
                raise ValueError("the camera is not connected right now")
            if not self.info.get("card"):
                raise ValueError("a firmware update needs the SD card in the camera")
            tmp = self.fw_path.with_suffix(".tmp")
            tmp.write_bytes(data)
            os.replace(tmp, self.fw_path)
            self._start("firmware", version, len(data), hashlib.sha256(data).hexdigest())
            return self.update["id"]

    def cancel_update(self) -> None:
        with self.lock:
            if self.update and self.update["state"] == "installing":
                raise ValueError("the camera is already installing it")
            self._end_update("cancelled")

    # ---- for the web page --------------------------------------------------

    def describe(self) -> dict:
        with self.lock:
            self._tidy()
            build = self.info.get("build") or ""
            return {
                "paired": self.paired(), "home": self.saved.get("home") or "", "direct": self.saved.get("direct") or "", "url": self.saved.get("url") or "",
                "install": self.saved.get("install") or "yes", "live_quality": self.saved.get("live_quality") or "normal",
                "auto_update": self.saved.get("auto_update") or "yes", "lan_feed": self.saved.get("lan_feed") or "no",
                "night": {**night.DEFAULT, **(self.saved.get("night") or {})}, "lamp": self.saved.get("lamp") or "on",
                "linger": self.saved.get("linger") or 0, "look_in": self.rest() // 60,
                "online": self.online() or self.asleep(), "last_seen": int(self.seen) or None, "via": self.via if self.seen else "",
                "info": {k: v for k, v in self.info.items() if k not in ("update", "update_at", "started", "done")},
                "new_version": bool(build and self.agent_build and build != self.agent_build),
                "update": {k: v for k, v in self.update.items() if k not in ("sha256", "installing")} if self.update else None,
                "last_update": self.last_update,
                "controls": self.controls(), "light": self.light(), "control_error": self.last_control,
                "settings_waiting": bool(self._missing()), "sleep": self.sleep_state(),
            }


# ---- live video -----------------------------------------------------------------------------------


def _crc32_mpeg(data: bytes) -> int:
    crc = 0xFFFFFFFF
    for b in data:
        crc ^= b << 24
        for _ in range(8):
            crc = (crc << 1 ^ 0x04C11DB7 if crc & 0x80000000 else crc << 1) & 0xFFFFFFFF
    return crc


def _parts(nal: bytes) -> list[bytes]:
    """The camera's video server sends all it has for one frame as a single unit: the parameter sets and the
    key frame arrive in one piece, with the start codes still between them."""
    if b"\0\0\1" not in nal:
        return [nal] if nal else []
    return [n for n in re.split(rb"\x00{2,}\x01", nal) if len(n) > 2]


class Relay:
    """Turns the RTSP bytes the camera hands on into an MPEG transport stream ffmpeg can read.

    The input is what follows an RTSP PLAY over TCP: '$', channel, 16-bit length, RTP packet.
    Channel 2 is sound, added by the agent: 8 bytes of time in microseconds, then an AAC frame.
    Chunks are numbered; after a gap everything up to the next key frame is dropped.
    """

    SOUND_WAIT = 2 * 90000  # how much video to hold back for the first sound

    def __init__(self):
        self.lock = threading.Lock()
        self.session, self.sink = "", None
        self.taken = 0
        self._reset()

    def _reset(self) -> None:
        self.next, self.buf, self.nals, self.fu, self.rtp_seq = 0, b"", [], None, None
        self.sets: list[bytes] = []
        self.stamp, self.base, self.last, self.codec = None, None, 0, ""
        self.synced, self.count = False, {}
        self.sound, self.shift, self.heard = False, None, 0  # sound: the stream has some
        self.held: list[tuple] | None = None  # the start, until it is clear whether sound follows

    def describe(self) -> dict:
        return {"pieces": self.next, "bytes": self.taken, "codec": self.codec, "key_frame": self.synced, "sound": self.heard > 0}

    def attach(self, sink) -> None:
        """sink(bytes) receives the stream, starting at the next key frame."""
        with self.lock:
            self.sink, self.synced, self.count, self.held = sink, False, {}, None

    def detach(self, sink) -> None:
        with self.lock:
            if self.sink is sink:
                self.sink = None

    def feed(self, session: str, number: int, body: bytes) -> bool:
        with self.lock:
            self.taken += len(body)
            if number == 0:
                if self.sink and self.synced:  # the camera started over, so its clock did too
                    self.sink(None)
                    self.sink = None
                self._reset()
                self.session = session
                self._sdp(body.decode("utf-8", "replace"))
                self.next = 1
                return True
            if session != self.session or number < self.next:
                return session == self.session
            if number != self.next:
                self.buf, self.nals, self.fu, self.synced = b"", [], None, False
            self.next = number + 1
            out = bytearray()
            data, at = self.buf + body, 0
            while len(data) - at >= 4:
                if data[at] != 0x24:  # lost our place, or an RTSP reply in between
                    found = min((i for i in (data.find(b"\x24\x00", at + 1), data.find(b"\x24\x02", at + 1)) if i >= 0), default=-1)
                    if found < 0:
                        at = len(data)
                        break
                    at = found
                    continue
                size = data[at + 2] << 8 | data[at + 3]
                if len(data) - at < 4 + size:
                    break
                if data[at + 1] == 0:
                    out += self._rtp(data[at + 4:at + 4 + size])
                elif data[at + 1] == 2:
                    out += self._sound(data[at + 4:at + 4 + size])
                at += 4 + size
            self.buf = data[at:]
            if out and self.sink:
                self.sink(bytes(out))
            return True

    def _sdp(self, sdp: str) -> None:
        import base64
        self.codec = "h265" if "H265/" in sdp else "h264"
        self.sound = "a=roost-sound:aac" in sdp
        found = re.findall(r"sprop-(?:vps|sps|pps|parameter-sets)=([^;\s]+)", sdp)
        for part in ",".join(found).split(","):
            try:
                nal = base64.b64decode(part + "=" * (-len(part) % 4), validate=True)
            except ValueError:
                continue
            if len(nal) > 3:
                self.sets.append(nal)

    def _rtp(self, p: bytes) -> bytes:
        if len(p) < 13 or p[0] >> 6 != 2:
            return b""
        seq, stamp = struct.unpack_from(">HI", p, 2)
        head = 12 + 4 * (p[0] & 15)
        if p[0] & 16:
            if len(p) < head + 4:
                return b""
            head += 4 + 4 * struct.unpack_from(">H", p, head + 2)[0]
        end = len(p) - (p[-1] if p[0] & 32 else 0)
        body = p[head:end]
        if len(body) < 3:
            return b""
        lost = self.rtp_seq is not None and seq != (self.rtp_seq + 1) & 0xFFFF
        self.rtp_seq = seq
        if lost:
            self.nals, self.fu, self.synced = [], None, False
        out = b""
        if self.stamp is not None and stamp != self.stamp:
            out = self._frame()
        self.stamp = stamp
        kind = body[0] & 31 if self.codec == "h264" else body[0] >> 1 & 63
        if (self.codec, kind) == ("h264", 24):
            self._split(body[1:])
        elif (self.codec, kind) == ("h265", 48):
            self._split(body[2:])
        elif (self.codec, kind) == ("h264", 28):
            self._fragment(bytes([body[0] & 0xE0 | body[1] & 31]), body[1], body[2:])
        elif (self.codec, kind) == ("h265", 49):
            self._fragment(bytes([body[0] & 0x81 | (body[2] & 63) << 1, body[1]]), body[2], body[3:])
        else:
            self.nals.append(body)
        if p[1] & 128:  # marker: the frame is complete
            out += self._frame()
        return out

    def _split(self, data: bytes) -> None:
        while len(data) > 2:
            n = data[0] << 8 | data[1]
            self.nals.append(data[2:2 + n])
            data = data[2 + n:]

    def _fragment(self, head: bytes, flags: int, data: bytes) -> None:
        if flags & 128:
            self.fu = bytearray(head)
        if self.fu is not None:
            self.fu += data
            if flags & 64:
                self.nals.append(bytes(self.fu))
                self.fu = None

    def _frame(self) -> bytes:
        nals, self.nals = [part for n in self.nals for part in _parts(n)], []
        if not nals:
            return b""
        h264 = self.codec == "h264"
        kinds = {n[0] & 31 if h264 else n[0] >> 1 & 63 for n in nals}
        key = bool(kinds & ({5} if h264 else set(range(16, 22))))
        have_sets = bool(kinds & ({7} if h264 else {33}))
        if have_sets:
            self.sets = [n for n in nals if (n[0] & 31 if h264 else n[0] >> 1 & 63) in ((7, 8) if h264 else (32, 33, 34))]
        if not kinds - ({7, 8, 9, 6} if h264 else {32, 33, 34, 35, 39, 40}):
            return b""  # no picture in here; the sets are kept for the next key frame
        if not self.sink:
            return b""
        if key:
            self.synced = True
        if not self.synced:
            return b""
        if key and not have_sets:
            nals = self.sets + nals
        if self.base is None:
            self.base = self.stamp
        delta = (self.stamp - self.base) & 0xFFFFFFFF
        if delta > 0x7FFFFFFF:
            delta = self.last + 1
        self.last = delta
        aud = b"\0\0\0\1\x09\xf0" if h264 else b"\0\0\0\1\x46\x01\x50"
        return self._emit(0x100, aud + b"".join(b"\0\0\0\1" + n for n in nals), delta + 90000, key)

    def _sound(self, p: bytes) -> bytes:
        """One AAC frame. Video and sound are stamped by the same clock in the camera; if the numbers
        turn out not to match, the first sound is put next to the picture it arrived with."""
        if len(p) < 16 or p[8] != 0xFF or not self.sink or not self.synced or self.base is None:
            return b""
        stamp = struct.unpack_from(">Q", p)[0] * 9 // 100
        if self.shift is None:
            off = (stamp - self.base - self.last + 0x80000000) % 0x100000000 - 0x80000000
            self.shift = -self.base if abs(off) < 3 * 90000 else self.last - stamp
        at = (stamp + self.shift + 0x80000000) % 0x100000000 - 0x80000000 + 90000
        if at <= self.heard or at < 0:
            return b""
        self.heard = at
        return self._emit(0x101, p[8:], at, False)

    def _emit(self, pid: int, data: bytes, pts: int, key: bool) -> bytes:
        """Hold the first frames back until it is known whether the stream has sound, because that is
        written at its very start."""
        if self.held is None and pid == 0x100 and not self.count:
            self.held = []
        if self.held is None:
            return self._ts(pid, data, pts, key)
        self.held.append((pid, data, pts, key))
        if self.sound and pid == 0x100 and pts - self.held[0][2] < self.SOUND_WAIT:
            return b""
        self.sound = pid == 0x101
        held, self.held = self.held, None
        return b"".join(self._ts(*frame) for frame in held)

    def _packet(self, pid: int, start: bool, payload: bytes, pcr: int | None = None, key: bool = False) -> bytes:
        """One 188-byte packet. payload must fit; the rest is stuffing."""
        n = self.count[pid] = (self.count.get(pid, -1) + 1) & 15
        extra = b"" if pcr is None else bytes([0x50 if key else 0x10]) + struct.pack(">Q", (pcr & 0x1FFFFFFFF) << 15 | 0x7E00)[2:]
        room = 184 - len(payload)
        field = b""
        if extra or room:
            if room == 1:
                field = b"\0"
            else:
                extra = extra or b"\0"
                field = bytes([room - 1]) + extra + b"\xff" * (room - 1 - len(extra))
        return struct.pack(">BHB", 0x47, start << 14 | pid, (0x30 if field else 0x10) | n) + field + payload

    def _ts(self, pid: int, data: bytes, pts: int, key: bool) -> bytes:
        out = bytearray()
        if key:
            pat = b"\0\xb0\x0d\0\1\xc1\0\0\0\1\xf0\0"
            tracks = bytes([0x1B if self.codec == "h264" else 0x24]) + b"\xe1\0\xf0\0" + b"\x0f\xe1\1\xf0\0" * self.sound
            pmt = b"\2\xb0" + bytes([13 + len(tracks)]) + b"\0\1\xc1\0\0\xe1\0\xf0\0" + tracks
            for at, table in ((0, pat), (0x1000, pmt)):
                table = b"\0" + table + struct.pack(">I", _crc32_mpeg(table))
                out += self._packet(at, True, table + b"\xff" * (184 - len(table)))
        t = pts & 0x1FFFFFFFF
        video = pid == 0x100
        pes = (b"\0\0\1\xe0\0\0" if video else b"\0\0\1\xc0" + struct.pack(">H", len(data) + 8)) + b"\x80\x80\5" + bytes([0x21 | t >> 29 & 14, t >> 22 & 255, 1 | t >> 14 & 254, t >> 7 & 255, 1 | t << 1 & 254])
        data, first = pes + data, True
        while data:
            room = 176 if first and video else 184
            out += self._packet(pid, first, data[:room], pts - 45000 if first and video else None, key)
            data, first = data[room:], False
        return bytes(out)
