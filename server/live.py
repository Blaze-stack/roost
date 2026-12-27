"""Live video: keep pulling the camera's RTSP stream into HLS, and reconnect when it drops.

ffmpeg copies the video without re-encoding. It also writes the newest keyframe to
live.jpg, for browsers that cannot play HLS.
"""
from __future__ import annotations

import atexit
import json
import os
import queue
import re
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

from camera import Relay

STALE_AFTER = 20  # seconds without a new segment before the picture counts as frozen
GIVE_UP_AFTER = 30  # seconds without video before starting over
RETRY_MIN, RETRY_MAX = 5, 60
CAMERA = "camera"  # instead of an address: the camera sends its video to Roost itself
VIEWER_SECONDS = 45  # how long after the last sign of a viewer the camera keeps sending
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
        self.viewed = -VIEWER_SECONDS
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

    def info(self) -> dict:
        return {"enabled": self.enabled(), "url": mask_url(self.url()), "state": self.state, "error": self.error}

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

    def viewer(self) -> None:
        """Somebody has Roost open. The camera only sends video while that is so."""
        self.viewed = time.monotonic()
        if self.state == "idle":
            with self.changed:
                self.changed.notify_all()

    def wanted(self) -> bool:
        """Whether the camera should be sending its video right now."""
        return self.enabled() and self.url() == CAMERA and time.monotonic() - self.viewed < VIEWER_SECONDS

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
            return ["-skip_frame", "nokey", "-f", "mpegts", "-i", "pipe:0"]
        return ["-rtsp_transport", "tcp", "-skip_frame", "nokey", "-i", url]

    def _command(self, url: str) -> list[str]:
        return [
            "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", *self._input(url),
            "-map", "0:v:0", "-an", "-c:v", "copy", "-f", "hls", "-hls_time", "2", "-hls_list_size", "6",
            "-hls_flags", "delete_segments+omit_endlist", "-hls_start_number_source", "epoch", str(self.playlist),
            # skip_frame means only keyframes are decoded, so this second output costs little.
            "-map", "0:v:0", "-an", "-fps_mode", "passthrough", "-vf", "scale=min(1280\\,iw):-2", "-q:v", "5",
            "-f", "image2", "-update", "1", "-atomic_writing", "1", str(self.still),
        ]

    def _clean(self) -> None:
        for pattern in ("*.ts", "*.m3u8", "*.tmp", "live.jpg"):
            for path in self.dir.glob(pattern):
                path.unlink(missing_ok=True)

    def _fresh(self) -> bool:
        try:
            return time.time() - self.playlist.stat().st_mtime < STALE_AFTER
        except OSError:
            return False

    def _run(self) -> None:
        delay = RETRY_MIN
        while True:
            with self.changed:
                if self.stopping:
                    return
                generation, url = self.generation, self.url() if self.enabled() else ""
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
            delay = RETRY_MIN if was_live else min(delay * 2, RETRY_MAX)
            with self.changed:
                if generation != self.generation:
                    delay = RETRY_MIN
                    continue
                self.state, self.error = "offline", error
                self.changed.wait(delay)

    def _watch(self, url: str, generation: int) -> tuple[bool, str]:
        """Run ffmpeg until it ends, freezes, or the settings change."""
        self._clean()
        last_good, was_live = time.monotonic(), False
        with tempfile.TemporaryFile() as log:
            try:
                proc = self.proc = subprocess.Popen(self._command(url),
                                                    stdin=subprocess.PIPE if url == CAMERA else subprocess.DEVNULL,
                                                    stdout=subprocess.DEVNULL, stderr=log)
            except OSError:
                return False, "ffmpeg is not installed on the server"
            error = ""
            if url == CAMERA:
                threading.Thread(target=self._pump, args=(proc,), daemon=True, name="roost-live-pump").start()
            try:
                while proc.poll() is None:
                    if url == CAMERA and not self.wanted():
                        return was_live, ""
                    with self.changed:
                        if generation != self.generation:
                            return was_live, ""
                        self.changed.wait(1)
                        if generation != self.generation:
                            return was_live, ""
                        if self._fresh():
                            self.state, self.error = "live", ""
                            last_good, was_live = time.monotonic(), True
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
                self._clean()
            log.seek(0)
            return was_live, error or self._explain(log.read(20000).decode("utf-8", "replace"))

    def _pump(self, proc: subprocess.Popen) -> None:
        """Hand what the camera sends to ffmpeg without ever making the camera wait for it."""
        waiting: queue.Queue = queue.Queue()

        def sink(data: bytes) -> None:
            if waiting.qsize() * 32768 < MAX_WAITING:
                waiting.put(data)
        self.relay.attach(sink)
        try:
            while proc.poll() is None:
                try:
                    data = waiting.get(timeout=1)
                except queue.Empty:
                    continue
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
