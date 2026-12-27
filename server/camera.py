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

from fw_validate import validate_fw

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
    ("pir", "sdCardCooldownSwitch"): ("sdRecordCooldownEnable", _switch),
    ("pir", "sdCardCooldownSeconds"): ("sdRecordCooldownSec", _seconds),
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


AT_ONCE = {"nightVisionMode", "audioAlarmvol"}  # all others count from the next start of the camera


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
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(saved, dict) and re.fullmatch(r"[0-9a-f]{64}", str(saved.get("key"))):
                self.saved = saved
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
        if not isinstance(data, dict) or set(data) - {"home", "url", "install", "live_quality", "new_key"}:
            raise ValueError("unknown setting")
        saved = dict(self.saved)
        if "home" in data:
            saved["home"] = self.clean_home(data["home"])
        if "url" in data:
            saved["url"] = self.clean_url(data["url"])
        for name, allowed in (("install", ("no", "yes")), ("live_quality", ("normal", "high"))):
            if name in data:
                if data[name] not in allowed:
                    raise ValueError(f"{name} must be one of: {', '.join(allowed)}")
                saved[name] = data[name]
        if not saved.get("home") and not saved.get("url"):
            raise ValueError("enter at least one address where the camera can find Roost")
        with self.lock:
            if data.get("new_key") is True or not saved.get("key"):
                saved["key"] = secrets.token_hex(32)
                self.seen, self.info, self.update, self.command = 0.0, {}, None, None
                self.buttons, self.setting = [], None
                saved.pop("applied", None)
            self.saved = saved
            self._save()

    def paired(self) -> bool:
        return bool(self.saved.get("key"))

    def key_id(self) -> str:
        """Tells keys apart without giving anything away."""
        return hashlib.sha256(b"id" + bytes.fromhex(self.saved["key"])).hexdigest()[:12] if self.paired() else ""

    def conf(self, camera_name: str, home: str, url: str) -> str:
        """The camera's settings file, with this Roost's key filled in."""
        home, _, port = home.partition(":")
        name = re.sub(r'[^ !#-\[\]-~]', "", camera_name)[:48] or "birdfeeder"
        values = {"server": home, "port": port or "8787", "url": url, "key": self.saved["key"],
                  "camera": name, "install": self.saved.get("install") or "yes",
                  "live_quality": self.saved.get("live_quality") or "normal"}
        text = (FILES / "roost" / "roost.conf").read_text(encoding="utf-8").replace("\r\n", "\n")
        for k, v in values.items():
            text, n = re.subn(rf"(?m)^{k}=.*$", lambda _m, k=k, v=v: f"{k}={v}", text)
            if n != 1:
                raise ValueError(f"camera_files/roost/roost.conf has no {k}= line")
        return text

    def card_zip(self, camera_name: str) -> bytes:
        """Everything that goes on the SD card, with this camera's settings and key filled in."""
        if not self.paired() or not self.agent:
            raise ValueError("save the camera's connection first")
        conf = self.conf(camera_name, self.saved.get("home") or "", self.saved.get("url") or "")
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

    def called(self, info: dict, tunnelled: bool) -> dict:
        """Note what a poll reported. Returns the cleaned report."""
        clean = {}
        for k, kind in (("agent", str), ("build", str), ("system", str), ("camera", str), ("ip", str), ("update", str), ("done", str),
                        ("uptime", int), ("rssi", int), ("wake", int), ("update_at", int),
                        ("trial", bool), ("started", bool), ("internet_blocked", bool), ("card", bool), ("controls", bool), ("light", bool)):
            v = info.get(k)
            if type(v) is kind:
                clean[k] = v[:120] if kind is str else v
        with self.lock:
            self.seen, self.via = time.time(), "tunnel" if tunnelled else "home"
            if "agent" in clean:  # a full report, not just an update note
                self.info = clean
            self._answered(clean.get("done", ""))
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

    def _end_update(self, what: str) -> None:
        up, self.update = self.update, None
        if up:
            self.last_update = {"id": up["id"], "kind": up["kind"], "version": up["version"], "result": what, "ended": int(time.time())}
            if up["kind"] == "firmware":
                self.fw_path.unlink(missing_ok=True)

    def _tidy(self) -> None:
        up = self.update
        if up and up["state"] == "installing" and time.time() - up.get("installing", time.time()) > INSTALL_LIMIT:
            self._end_update("failed: the camera has not come back since it started installing")

    # ---- buttons and settings -----------------------------------------------

    def controls(self) -> bool:
        """The camera is there and runs a version that can work the buttons."""
        return self.online() and self.info.get("controls") is True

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
            self.buttons.append({"id": secrets.token_hex(4), "what": what, "at": time.time()})
        return True

    def want(self, update: dict) -> bool:
        """Pass on settings that were just saved. The camera gets them now or when it is back."""
        if not self.paired():
            return False
        new = {}
        for (group, key), (name, convert) in SETTINGS.items():
            values = update.get(group)
            if isinstance(values, dict) and key in values:
                new[name] = convert(values[key])
        if "coolDownSec" in new:
            new["coolDownEnable"] = 1
        with self.lock:
            wanted = {**self.saved.get("wanted", {}), **new}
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
        for b in self.buttons:
            if b["id"] == uid:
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
                self.last_control, self.retry_settings = result, time.time() + 300

    def _next_control(self) -> str:
        """The one thing to do next, or nothing. Repeated until the camera has answered it."""
        if not self.controls():
            return ""
        self.buttons = [b for b in self.buttons if time.time() - b["at"] < MAX_WAIT]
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
            return bool(self.command or self._next_control())

    def orders(self, live: bool) -> bytes:
        """The answer to a poll: one name=value per line."""
        with self.lock:
            self._tidy()
            lines = [f"time={int(time.time())}", f"live={int(live)}"]
            command, self.command = self.command, None
            if command and time.time() - command[1] < 60:
                lines.append(f"command={command[0]}")
            up = self.update
            if up and up["state"] != "installing":
                lines.append(f"update={up['id']}:{up['kind']}:{up['size']}:{up['sha256']}")
            control = self._next_control()
            if control:
                lines.append(f"do={control}")
            lines.append(f"next={2 if up or live else 5}")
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
        if not self.online():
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
            if not self.online():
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
                "paired": self.paired(), "home": self.saved.get("home") or "", "url": self.saved.get("url") or "",
                "install": self.saved.get("install") or "yes", "live_quality": self.saved.get("live_quality") or "normal",
                "online": self.online(), "last_seen": int(self.seen) or None, "via": self.via if self.seen else "",
                "info": {k: v for k, v in self.info.items() if k not in ("update", "update_at", "started", "done")},
                "new_version": bool(build and self.agent_build and build != self.agent_build),
                "update": {k: v for k, v in self.update.items() if k not in ("sha256", "installing")} if self.update else None,
                "last_update": self.last_update,
                "controls": self.controls(), "light": self.light(), "control_error": self.last_control,
                "settings_waiting": bool(self._missing()),
            }


# ---- live video -----------------------------------------------------------------------------------


def _crc32_mpeg(data: bytes) -> int:
    crc = 0xFFFFFFFF
    for b in data:
        crc ^= b << 24
        for _ in range(8):
            crc = (crc << 1 ^ 0x04C11DB7 if crc & 0x80000000 else crc << 1) & 0xFFFFFFFF
    return crc


class Relay:
    """Turns the RTSP bytes the camera hands on into an MPEG transport stream ffmpeg can read.

    The input is what follows an RTSP PLAY over TCP: '$', channel, 16-bit length, RTP packet.
    Chunks are numbered; after a gap everything up to the next key frame is dropped.
    """

    def __init__(self):
        self.lock = threading.Lock()
        self.session, self.sink = "", None
        self._reset()

    def _reset(self) -> None:
        self.next, self.buf, self.nals, self.fu, self.rtp_seq = 0, b"", [], None, None
        self.sets: list[bytes] = []
        self.stamp, self.base, self.last, self.codec = None, None, 0, ""
        self.synced, self.count = False, {}

    def attach(self, sink) -> None:
        """sink(bytes) receives the stream, starting at the next key frame."""
        with self.lock:
            self.sink, self.synced, self.count = sink, False, {}

    def detach(self, sink) -> None:
        with self.lock:
            if self.sink is sink:
                self.sink = None

    def feed(self, session: str, number: int, body: bytes) -> bool:
        with self.lock:
            if number == 0:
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
                    found = data.find(b"\x24\x00", at + 1)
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
                at += 4 + size
            self.buf = data[at:]
            if out and self.sink:
                self.sink(bytes(out))
            return True

    def _sdp(self, sdp: str) -> None:
        import base64
        self.codec = "h265" if "H265/" in sdp else "h264"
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
        nals, self.nals = [n for n in self.nals if n], []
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
        return self._ts(aud + b"".join(b"\0\0\0\1" + n for n in nals), delta + 90000, key)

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

    def _ts(self, data: bytes, pts: int, key: bool) -> bytes:
        out = bytearray()
        if key:
            pat = b"\0\xb0\x0d\0\1\xc1\0\0\0\1\xf0\0"
            pmt = b"\2\xb0\x12\0\1\xc1\0\0\xe1\0\xf0\0" + bytes([0x1B if self.codec == "h264" else 0x24]) + b"\xe1\0\xf0\0"
            for pid, table in ((0, pat), (0x1000, pmt)):
                table = b"\0" + table + struct.pack(">I", _crc32_mpeg(table))
                out += self._packet(pid, True, table + b"\xff" * (184 - len(table)))
        t = pts & 0x1FFFFFFFF
        pes = b"\0\0\1\xe0\0\0\x80\x80\5" + bytes([0x21 | t >> 29 & 14, t >> 22 & 255, 1 | t >> 14 & 254, t >> 7 & 255, 1 | t << 1 & 254])
        data, first = pes + data, True
        while data:
            room = 176 if first else 184
            out += self._packet(0x100, first, data[:room], pts - 45000 if first else None, key)
            data, first = data[room:], False
        return bytes(out)
