"""Live video and sound.

From an RTSP camera: pulled all the time, and reconnected when it drops. From the camera's own
connection (see camera.py): only while somebody has pressed Connect, so the camera can sleep.

ffmpeg copies the video without re-encoding, three ways: as short MP4 pieces for the player in the
page (about a second behind), as HLS for iPhones and other players, and the newest key frame as
live.jpg for browsers that can play neither.
"""
from __future__ import annotations

import atexit
import json
import os
import queue
import re
import shutil
import socket
import struct
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

from camera import Relay

STALE_AFTER = 20  # seconds without a new segment before the picture counts as frozen
DIRECT_AFTER = 40  # seconds without anything from the camera before Roost tries its video server
GIVE_UP_AFTER = 30  # seconds without video before starting over
RETRY_MIN, RETRY_MAX = 5, 60
CAMERA = "camera"  # instead of an address: the camera sends its video to Roost itself
VIEWER_SECONDS = 20  # how long after the last sign of a viewer the camera keeps sending
RECORDER = "recorder"  # the viewer that is Roost itself, making a recording
MAX_VIEWERS = 20
TALK_ROOM = 8000 * 3  # at most three seconds of speech waiting for the camera
MAX_WAITING = 8 * 1024 * 1024
DEFAULT_PATH = "/MainStream"  # what VicoHome cameras serve


def clean_url(value) -> str:
    """Validate a camera address. A bare IP address becomes a VicoHome main stream URL."""
    if not isinstance(value, str):
        raise ValueError("the camera address must be text")
    value = value.strip()
    if not value or value.lower() == CAMERA:
        return value.lower()
    if "://" not in value:
        value = "rtsp://" + value
    if len(value) > 500 or re.search(r"[\s\x00-\x1f\x7f]", value):
        raise ValueError("the camera address is not valid")
    try:
        parts = urlsplit(value)
        host, port = parts.hostname, parts.port
    except ValueError:
        raise ValueError("the camera address is not valid")
    if parts.scheme not in ("rtsp", "rtsps"):
        raise ValueError("the camera address must start with rtsp://")
    if not host or not re.fullmatch(r"[A-Za-z0-9.:_-]+", host) or port == 0:
        raise ValueError("the camera address is not valid")
    if parts.path in ("", "/") and not parts.query:
        value = value.rstrip("/") + DEFAULT_PATH
    return value


def mask_url(url: str) -> str:
    """Hide the password in rtsp://user:password@host/path."""
    return re.sub(r"(://[^:/@]*):[^/]*@", r"\1:****@", url or "")


# ---- MP4 pieces for the player in the page ---------------------------------------------------------


def _boxes(data: bytes, at: int = 0, end: int | None = None):
    """(kind, start of the content, end) of each box."""
    end = len(data) if end is None else end
    while end - at >= 8:
        size, kind = struct.unpack_from(">I4s", data, at)
        if size < 8 or at + size > end:
            return
        yield kind, at + 8, at + size
        at += size


def _starts_with_key(moof: bytes) -> bool:
    """Whether the first picture of the video track (track 1) in this piece can be shown by itself."""
    for kind, a, b in _boxes(moof, 8):
        if kind != b"traf":
            continue
        flags = None
        for kind, c, _ in _boxes(moof, a, b):
            if kind == b"tfhd":
                bits, track = struct.unpack_from(">II", moof, c)
                if track != 1:
                    break
                c += 8 + (8 if bits & 1 else 0) + (4 if bits & 2 else 0) + (4 if bits & 8 else 0) + (4 if bits & 16 else 0)
                if bits & 32:
                    flags = struct.unpack_from(">I", moof, c)[0]
            elif kind == b"trun":
                bits, _count = struct.unpack_from(">II", moof, c)
                c += 8 + (4 if bits & 1 else 0)
                if bits & 4:
                    flags = struct.unpack_from(">I", moof, c)[0]
                elif bits & 0x400:
                    flags = struct.unpack_from(">I", moof, c + (4 if bits & 0x100 else 0) + (4 if bits & 0x200 else 0))[0]
                return flags is not None and not flags & 0x10000
    return False


def codecs(moov: bytes) -> str:
    """What a browser wants to know before it plays this, like avc1.4D0028, mp4a.40.2."""
    out = []
    i = moov.find(b"avcC")
    if i >= 0:
        out.append("avc1." + moov[i + 5:i + 8].hex().upper())
    i = moov.find(b"hvcC")
    if i >= 0:
        c = moov[i + 4:]
        compat = int(f"{struct.unpack_from('>I', c, 2)[0]:032b}"[::-1], 2)
        limits = c[6:12].rstrip(b"\0")
        out.append(f"hvc1.{['', 'A', 'B', 'C'][c[1] >> 6]}{c[1] & 31}.{compat:X}.{'LH'[c[1] >> 5 & 1]}{c[12]}" + "".join(f".{b:X}" for b in limits))
    if b"mp4a" in moov:
        out.append("mp4a.40.2")
    return ", ".join(out)


class Pieces:
    """The newest MP4 pieces, numbered, for any number of players."""

    KEEP = 40

    def __init__(self):
        self.ready = threading.Condition()
        self.clear()

    def clear(self) -> None:
        with self.ready:
            self.stream = os.urandom(4).hex()
            self.head, self.codecs, self.next = b"", "", 0
            self.list: list[tuple[int, bool, bytes]] = []
            self.ready.notify_all()

    def read(self, pipe) -> None:
        """Cut ffmpeg's output into pieces until it ends."""
        def box():
            head = pipe.read(8)
            if len(head) < 8:
                return None, b""
            size, kind = struct.unpack(">I4s", head)
            body = pipe.read(size - 8) if 8 <= size < 64 * 1024 * 1024 else b""
            return (kind, head + body) if len(body) == size - 8 else (None, b"")
        head, moof = b"", b""
        while True:
            kind, data = box()
            if kind is None:
                return
            if kind in (b"ftyp", b"moov"):
                head += data
                if kind == b"moov":
                    with self.ready:
                        self.head, self.codecs = head, codecs(data)
            elif kind == b"moof":
                moof = data
            elif kind == b"mdat" and moof:
                with self.ready:
                    self.list.append((self.next, _starts_with_key(moof), moof + data))
                    self.next += 1
                    del self.list[:-self.KEEP]
                    self.ready.notify_all()
                moof = b""

    def after(self, stream: str, number: int, wait: float) -> tuple[bytes, int]:
        """Everything from `number` on. Another stream, or -1, starts over at the newest key frame."""
        def found():
            if not self.head:
                return None
            if stream != self.stream or number < 0 or (self.list and number < self.list[0][0]):
                keys = [i for i, (_n, key, _d) in enumerate(self.list) if key]
                return [self.head] + [d for _n, _k, d in self.list[keys[-1]:]] if keys else None
            return [d for n, _k, d in self.list if n >= number]
        with self.ready:
            self.ready.wait_for(found, wait)
            return b"".join(found() or []), self.next


class LiveStream:
    def __init__(self, cfg: dict, data: Path):
        self.cfg = cfg
        self.dir = Path(data) / "hls"
        self.path = Path(data) / "live.json"
        self.playlist = self.dir / "index.m3u8"
        self.still = self.dir / "live.jpg"
        self.changed = threading.Condition()
        self.generation = 0
        self.state = "off"
        self.error = ""
        self.proc: subprocess.Popen | None = None
        self.thread: threading.Thread | None = None
        self.stopping = False
        self.relay = Relay()
        self.pieces = Pieces()
        self.viewers: dict[str, float] = {}  # who is watching: name -> last sign of life
        self.last_still = Path(data) / "live-last.jpg"
        self.direct = lambda: ""  # where the camera's own video server is, if Roost can reach it, set by the server
        self.going_direct = False
        self.direct_until = 0.0
        self.sound = lambda: True  # whether live sound is switched on, set by the server
        self.speech = bytearray()  # 8 kHz mu-law on its way to the camera's speaker
        self.speech_lock = threading.Lock()
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8"))
            url, enabled = clean_url(saved["url"]), saved["enabled"] is True
            cfg["camera_rtsp_url"], cfg["enable_hls"] = url, enabled
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError) as exc:
            print(f"roost: ignoring unreadable live.json: {exc}", flush=True)

    # ---- settings ------------------------------------------------------------

    def url(self) -> str:
        return str(self.cfg.get("camera_rtsp_url") or "")

    def enabled(self) -> bool:
        return bool(self.cfg.get("enable_hls")) and bool(self.url())

    def can_record(self) -> bool:
        """With Roost on the camera, motion is recorded also while "Show live video" is off. That is about looking on."""
        return self.enabled() or self.url() == CAMERA

    def _on(self) -> bool:
        return self.enabled() or (self.url() == CAMERA and time.monotonic() - self.viewers.get(RECORDER, -1e9) < VIEWER_SECONDS)

    def info(self) -> dict:
        return {"enabled": self.enabled(), "url": mask_url(self.url()), "state": self.state, "error": self.error,
                "direct": self.going_direct, "relay": self.relay.describe()}

    def update(self, data: dict) -> None:
        if not isinstance(data, dict) or set(data) - {"enabled", "url"}:
            raise ValueError("send only enabled and url")
        url, enabled = self.url(), bool(self.cfg.get("enable_hls"))
        if "url" in data and data["url"] != mask_url(url):  # the masked address means "unchanged"
            url = clean_url(data["url"])
        if "enabled" in data:
            if not isinstance(data["enabled"], bool):
                raise ValueError("enabled must be true or false")
            enabled = data["enabled"]
        if enabled and not url:
            raise ValueError("enter the camera's address")
        tmp = self.path.with_name("live.json.tmp")
        tmp.unlink(missing_ok=True)
        # The address may hold a camera password, so only the server's own user may read it.
        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as fh:
            json.dump({"url": url, "enabled": enabled}, fh, indent=2)
        os.replace(tmp, self.path)
        with self.changed:
            self.cfg["camera_rtsp_url"], self.cfg["enable_hls"] = url, enabled
            self.state = "connecting" if enabled else "off"
            self.error = ""
            self.generation += 1
            self.changed.notify_all()

    def connect(self, name: str) -> None:
        """Somebody pressed Connect, or still has live video open."""
        now = time.monotonic()
        with self.changed:
            self.viewers = {k: v for k, v in self.viewers.items() if now - v < VIEWER_SECONDS}
            if name in self.viewers or len(self.viewers) < MAX_VIEWERS:
                self.viewers[name] = now
            if self.state == "idle":
                self.state = "connecting"
            self.changed.notify_all()

    def disconnect(self, name: str) -> None:
        with self.changed:
            self.viewers.pop(name, None)
            self.changed.notify_all()

    def seen_by_people(self) -> bool:
        """Whether somebody other than Roost's own recorder is watching."""
        now = time.monotonic()
        return any(now - v < VIEWER_SECONDS for k, v in list(self.viewers.items()) if k != RECORDER)

    def watched(self) -> bool:
        now = time.monotonic()
        return any(now - v < VIEWER_SECONDS for v in list(self.viewers.values()))

    def wanted(self) -> bool:
        """Whether the camera should be sending its video right now."""
        return self._on() and self.url() == CAMERA and self.watched()

    def asked(self) -> bool:
        """Whether the camera itself should send it. Not while Roost fetches it, because the camera serves one viewer only."""
        return self.wanted() and not self.going_direct

    # ---- talking ---------------------------------------------------------------

    def say(self, mulaw: bytes) -> bool:
        """Speech for the camera's speaker. It travels with the answers to live video."""
        if self.state != "live" or self.url() != CAMERA or self.going_direct:
            return False
        with self.speech_lock:
            self.speech += mulaw
            del self.speech[:-TALK_ROOM]  # late speech is worse than none
        return True

    def spoken(self) -> bytes:
        """What to send with the next answer: whole 20 ms pieces, at most a second."""
        with self.speech_lock:
            n = min(len(self.speech), 8000) // 160 * 160
            out = bytes(self.speech[:n])
            del self.speech[:n]
            return out

    # ---- supervisor ----------------------------------------------------------

    def start(self) -> None:
        if self.thread is None:
            self.thread = threading.Thread(target=self._run, daemon=True, name="roost-live")
            self.thread.start()
            atexit.register(self.stop)

    def stop(self) -> None:
        with self.changed:
            self.stopping = True
            self.generation += 1
            self.changed.notify_all()
        if self.thread is not None and self.thread is not threading.current_thread():
            self.thread.join(timeout=6)

    def _input(self, url: str) -> list[str]:
        if url == CAMERA:
            return ["-probesize", "2000000", "-analyzeduration", "1000000", "-f", "mpegts", "-i", "pipe:0"]
        return ["-rtsp_transport", "tcp", "-i", url]

    def _command(self, url: str) -> list[str]:
        if not self.sound():
            sound, unpack = ["-an"], []
        elif url == CAMERA:
            sound, unpack = ["-map", "0:a:0?", "-c:a", "copy"], ["-bsf:a", "aac_adtstoasc"]
        else:
            sound, unpack = ["-map", "0:a:0?", "-c:a", "aac", "-b:a", "48k"], []
        h265 = url == CAMERA and self.relay.codec == "h265"
        # The page's player only accepts H.265 under this name.
        tag = ["-tag:v", "hvc1"] if h265 else []
        # skip_frame means only key frames are decoded, so the still picture costs little.
        return [
            "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-skip_frame:v", "nokey", *self._input(url),
            "-map", "0:v:0", *sound, *unpack, "-c:v", "copy", *tag, "-f", "mp4", "-movflags", "delay_moov+default_base_moof+frag_keyframe",
            "-frag_duration", "400000", "-flush_packets", "1", "pipe:1",
            "-map", "0:v:0", *sound, "-c:v", "copy", "-f", "hls", "-hls_time", "2", "-hls_list_size", "6",
            "-hls_flags", "delete_segments+omit_endlist", "-hls_start_number_source", "epoch", str(self.playlist),
            "-map", "0:v:0", "-an", "-fps_mode", "passthrough", "-vf", "scale=min(1280\\,iw):-2", "-q:v", "5",
            "-f", "image2", "-update", "1", "-atomic_writing", "1", str(self.still),
        ]

    def _clean(self) -> None:
        self.pieces.clear()
        try:
            shutil.copyfile(self.still, self.last_still)  # shown until the next time somebody connects
        except OSError:
            pass
        for pattern in ("*.ts", "*.m3u8", "*.tmp", "live.jpg"):
            for path in self.dir.glob(pattern):
                path.unlink(missing_ok=True)

    def _fresh(self, seen: list) -> bool:
        """Whether new video has come out since the last look."""
        if self.pieces.next != seen[0]:
            seen[:] = [self.pieces.next, time.monotonic()]
        return self.pieces.next > 0 and time.monotonic() - seen[1] < STALE_AFTER

    def _run(self) -> None:
        delay = RETRY_MIN
        while True:
            with self.changed:
                if self.stopping:
                    return
                generation, url = self.generation, self.url() if self._on() else ""
                if not url:
                    self.state, self.error = "off", ""
                    self.changed.wait()
                    continue
                if url == CAMERA and not self.wanted():
                    self.state, self.error = "idle", ""
                    self.changed.wait(5)
                    continue
                if self.state != "offline":
                    self.state = "connecting"
            was_live, error = self._watch(url, generation)
            delay = 1 if url == CAMERA else RETRY_MIN if was_live else min(delay * 2, RETRY_MAX)
            with self.changed:
                if generation != self.generation:
                    delay = RETRY_MIN
                    continue
                if not error and url == CAMERA and not self.wanted():
                    continue  # everybody has left
                self.state, self.error = "offline", error
                self.changed.wait(delay)

    def _watch(self, url: str, generation: int) -> tuple[bool, str]:
        """Run ffmpeg until it ends, freezes, or the settings change."""
        self._clean()
        waiting: queue.Queue | None = None
        source, self.going_direct = url, False
        if url == CAMERA and time.monotonic() < self.direct_until:
            source = self._reach() or url
        if source == CAMERA:  # nothing to do until the camera is awake and sends something
            waiting = queue.Queue()

            def sink(data: bytes | None) -> None:
                if data is None or waiting.qsize() * 32768 < MAX_WAITING:
                    waiting.put(data)
            self.relay.attach(sink)
            begun = time.monotonic()
            try:
                while waiting.empty():
                    if time.monotonic() - begun > DIRECT_AFTER:
                        begun, source = time.monotonic(), self._reach() or CAMERA
                        if source != CAMERA:
                            self.relay.detach(sink)
                            waiting = None
                            break
                    with self.changed:
                        if generation != self.generation or not self.wanted():
                            self.relay.detach(sink)
                            return False, ""
                        self.changed.wait(0.1)
            except BaseException:
                self.relay.detach(sink)
                raise
        self.going_direct = source != url
        last_good, was_live, seen = time.monotonic(), False, [0, time.monotonic()]
        with tempfile.TemporaryFile() as log:
            try:
                proc = self.proc = subprocess.Popen(self._command(source),
                                                    stdin=subprocess.PIPE if source == CAMERA else subprocess.DEVNULL,
                                                    stdout=subprocess.PIPE, stderr=log)
            except OSError:
                if waiting is not None:
                    self.relay.detach(sink)
                return False, "ffmpeg is not installed on the server"
            error = ""
            reader = threading.Thread(target=self.pieces.read, args=(proc.stdout,), daemon=True, name="roost-live-pieces")
            reader.start()
            if waiting is not None:
                threading.Thread(target=self._pump, args=(proc, waiting, sink), daemon=True, name="roost-live-pump").start()
            try:
                while proc.poll() is None:
                    if url == CAMERA and not self.wanted():
                        return was_live, ""
                    with self.changed:
                        if generation != self.generation:
                            return was_live, ""
                        self.changed.wait(0.2 if not was_live else 1)
                        if generation != self.generation:
                            return was_live, ""
                        if self._fresh(seen):
                            self.state, self.error = "live", ""
                            last_good, was_live = time.monotonic(), True
                            if self.going_direct:
                                self.direct_until = time.monotonic() + 600
                    if time.monotonic() - last_good > GIVE_UP_AFTER:
                        error = "the camera stopped sending video" if was_live else "the camera did not send any video"
                        break
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
                self.proc = None
                self.going_direct = False
                reader.join(3)
                proc.stdout.close()
                self._clean()
            log.seek(0)
            return was_live, error or self._explain(log.read(20000).decode("utf-8", "replace"))

    def _reach(self) -> str:
        """The address of the camera's own video server, if it answers. Second choice: it has no sound."""
        url = self.direct()
        m = re.match(r"rtsp://([\d.]+)/", url)
        try:
            if m:
                socket.create_connection((m[1], 554), 3).close()
                return url
        except OSError:
            pass
        return ""

    def _pump(self, proc: subprocess.Popen, waiting: queue.Queue, sink) -> None:
        """Hand what the camera sends to ffmpeg without ever making the camera wait for it."""
        try:
            while proc.poll() is None:
                try:
                    data = waiting.get(timeout=1)
                except queue.Empty:
                    continue
                if data is None:  # the camera started over
                    break
                proc.stdin.write(data)
                proc.stdin.flush()
        except (OSError, ValueError):
            pass  # ffmpeg ended
        finally:
            self.relay.detach(sink)
            try:
                proc.stdin.close()
            except OSError:
                pass

    @staticmethod
    def _explain(log: str) -> str:
        """A short reason in plain words. The raw log can contain the camera's password."""
        low = log.lower()
        for needle, reason in (
            ("401", "the camera asked for a user name and password"),
            ("404", "the camera has no video at that path"),
            ("connection refused", "the camera answered, but its video server is off"),
            ("no route to host", "the camera could not be reached on the network"),
            ("network is unreachable", "the camera could not be reached on the network"),
            ("timed out", "the camera did not answer"),
        ):
            if needle in low:
                return reason
        return "the video connection ended"
