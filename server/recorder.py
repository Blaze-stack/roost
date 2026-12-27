"""Records what live video shows, for motion the camera does not record by itself.

When the motion sensor wakes the camera, its own program records to the SD card and that recording is
uploaded. It does not do that while it is already awake, or without a card. Then Roost asks for live
video, keeps the pieces for as long as a recording should be, and adds them to the library.
"""
from __future__ import annotations

import subprocess
import tempfile
import threading
import time
from pathlib import Path

from live import RECORDER

START_LIMIT = 45  # how long the video may take to start
LONGEST = 180


class Recorder:
    def __init__(self, unit):
        self.unit = unit
        self.lock = threading.Lock()
        self.until = 0.0
        self.running = False
        self.stopped = False
        self.last = 0.0  # when the last recording for motion started
        self.made: dict[str, float] = {}  # recordings made here -> when the motion was

    def start(self, why: str, seconds: int, moved: float = 0.0) -> bool:
        """Record, or go on recording. Returns whether a recording is running."""
        with self.lock:
            if self.running:
                if self.until:
                    self.until = max(self.until, time.monotonic() + seconds)
                return True
            if not self.unit.live.can_record():
                return False
            self.running, self.stopped, self.until = True, False, 0.0
        threading.Thread(target=self._record, args=(why, max(3, min(seconds, LONGEST)), moved or time.time()), daemon=True,
                         name="roost-record").start()
        return True

    def cancel(self) -> None:
        self.stopped = True

    def _record(self, why: str, seconds: int, moved: float) -> None:
        live, name = self.unit.live, RECORDER
        try:
            with tempfile.TemporaryDirectory(dir=self.unit.data) as tmp:
                raw, out = Path(tmp) / "raw.mp4", Path(tmp) / "out.mp4"
                if self._collect(live, name, raw, seconds):
                    subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-i", str(raw), "-map", "0", "-c", "copy",
                                    "-movflags", "+faststart", str(out)], check=True, timeout=120, stdin=subprocess.DEVNULL)
                    if not self.stopped:
                        self.made = {k: v for k, v in self.made.items() if time.time() - v < 3600}
                        self.unit.state.keep_recording(self.unit, out.read_bytes(), why, moved)
        except Exception as exc:  # a failed recording must not stop the next one
            print(f"roost: recording failed: {exc!r}", flush=True)
        finally:
            live.disconnect(name)
            self.unit.link.recorded()
            with self.lock:
                self.running = False

    def _collect(self, live, name: str, raw: Path, seconds: int) -> bool:
        stream, number, begun = "", -1, time.monotonic()
        with raw.open("wb") as fh:
            while not self.stopped:
                live.connect(name)
                body, following = live.pieces.after(stream, number, 1)
                now = time.monotonic()
                if body and stream and live.pieces.stream != stream:
                    break  # the video started over: keep what there is
                if body:
                    if not stream:
                        stream = live.pieces.stream
                        with self.lock:
                            self.until = now + seconds
                        begun = now
                    fh.write(body)
                    number = following
                if (now > self.until or now - begun > LONGEST) if stream else now - begun > START_LIMIT:
                    break
        return bool(stream) and not self.stopped
