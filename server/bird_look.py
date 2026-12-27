"""Finds the bird in a picture or recording and names it, with the classifier in models/.

The classifier wants a photo of a bird, not a garden with a bird in one corner. The camera does not
move, so in a recording whatever differs from the usual picture is the visitor: that part is cut out
of several frames and looked at closely. In a single picture, overlapping parts are tried.
"""
from __future__ import annotations

import re
import subprocess
import threading
from pathlib import Path

MODELS = Path(__file__).resolve().parent / "models"
W, H = 1152, 648  # what frames are scaled to
CELL = 24  # motion is looked for in squares of this size
FRAMES = 14
ELSEWHERE = 0.15  # how much less a species counts that does not live here


def available() -> bool:
    try:
        import numpy  # noqa: F401
    except ImportError:
        return False
    return (MODELS / "birds.tflite").is_file()


class Looker:
    def __init__(self, zone: str = ""):
        self.lock = threading.Lock()
        self.net = None
        self.north_america = zone.startswith(("America/", "US/", "Canada/"))

    def _load(self) -> None:
        import numpy as np
        from bird_net import BirdNet
        with self.lock:
            if self.net is not None:
                return
            lines = (MODELS / "birds.txt").read_text(encoding="utf-8").splitlines()
            self.names = [m[1] if (m := re.search(r"\((.+)\)", line)) else line for line in lines]
            here = {x.strip() for x in (MODELS / "north-america.txt").read_text(encoding="utf-8").splitlines()}
            self.trust = np.array([1.0 if not self.north_america or n in here or n == "background" else ELSEWHERE for n in self.names], np.float32)
            self.nothing = self.names.index("background")
            self.net = BirdNet(MODELS / "birds.tflite")

    # ---- pictures ------------------------------------------------------------------

    @staticmethod
    def _decode(args: list[str], data: bytes | None = None):
        import numpy as np
        out = subprocess.run(["ffmpeg", "-nostdin" if data is None else "-hide_banner", "-v", "error", *args, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                             input=data, stdin=subprocess.DEVNULL if data is None else None, capture_output=True, timeout=120).stdout
        n = len(out) // (W * H * 3)
        return np.frombuffer(out[:n * W * H * 3], np.uint8).reshape(n, H, W, 3)

    @staticmethod
    def _cut(frame, x0, y0, x1, y1):
        """A square part, scaled to what the classifier wants by averaging."""
        import numpy as np
        part = frame[y0:y1, x0:x1].astype(np.float32)
        def lines(n):  # for each of 224 places: the pixels next to it and how much each counts
            at = np.clip((np.arange(224) + 0.5) * n / 224 - 0.5, 0, n - 1)
            lo = np.floor(at).astype(int)
            return lo, np.minimum(lo + 1, n - 1), (at - lo).astype(np.float32)
        k = min(part.shape[0], part.shape[1]) // 224
        if k > 1:  # shrink in whole steps first, so no detail turns into noise
            h, w = part.shape[0] // k * k, part.shape[1] // k * k
            part = part[:h, :w].reshape(h // k, k, w // k, k, 3).mean((1, 3))
        a, b, t = lines(part.shape[0])
        part = part[a] * (1 - t)[:, None, None] + part[b] * t[:, None, None]
        a, b, t = lines(part.shape[1])
        return part[:, a] * (1 - t)[None, :, None] + part[:, b] * t[None, :, None]

    @staticmethod
    def _square(x0, y0, x1, y1, grow=1.35, least=190):
        """The square around a box, a little larger, inside the picture."""
        side = int(min(H, max(least, grow * max(x1 - x0, y1 - y0))))
        cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
        x, y = min(max(0, cx - side // 2), W - side), min(max(0, cy - side // 2), H - side)
        return x, y, x + side, y + side

    @classmethod
    def _tiles(cls):
        side = 432
        return [((W - H) // 2, 0, (W + H) // 2, H)] + [(x, y, x + side, y + side) for y in (0, H - side) for x in (0, (W - side) // 2, W - side)]

    # ---- motion ----------------------------------------------------------------------

    @staticmethod
    def moving(frames) -> list[tuple[float, tuple[int, int, int, int] | None]]:
        """For each frame how much of it is unusual, and the box around the largest unusual part."""
        import numpy as np
        rows, cols = H // CELL, W // CELL
        gray = frames.astype(np.float32).mean(3)
        cells = gray.reshape(len(frames), rows, CELL, cols, CELL)
        # The brightness of a square and its texture. Light that changes everywhere is taken out.
        mean, rough = cells.mean((2, 4)), cells.std((2, 4))
        def odd(v):
            d = v - np.median(v, 0)
            return np.abs(d - np.median(d, (1, 2), keepdims=True))
        diff = np.maximum(odd(mean), odd(rough) * 1.5)
        out = []
        for d in diff:
            hot, best = d > 11, []
            seen = np.zeros_like(hot)
            for start in zip(*np.nonzero(hot)):
                if seen[start]:
                    continue
                seen[start], todo, group = True, [start], []
                while todo:
                    r, c = todo.pop()
                    group.append((r, c))
                    for rr in range(max(0, r - 1), min(rows, r + 2)):
                        for cc in range(max(0, c - 1), min(cols, c + 2)):
                            if hot[rr, cc] and not seen[rr, cc]:
                                seen[rr, cc] = True
                                todo.append((rr, cc))
                if sum(d[p] for p in group) > sum(d[p] for p in best):
                    best = group
            if len(best) < 2:
                out.append((0.0, None))
                continue
            r, c = [p[0] for p in best], [p[1] for p in best]
            out.append((float(sum(d[p] for p in best)), (min(c) * CELL, min(r) * CELL, (max(c) + 1) * CELL, (max(r) + 1) * CELL)))
        return out

    # ---- naming ------------------------------------------------------------------------

    def _name(self, frames, crops: list[tuple[int, tuple]]) -> tuple[list[dict], int, float]:
        """crops: (frame, square). Returns the best guesses, the frame that shows it best, and how sure it is that no part shows a bird."""
        import numpy as np
        self._load()
        p = np.concatenate([self.net.scores(np.stack([self._cut(frames[i], *sq) for i, sq in crops[k:k + 6]])) for k in range(0, len(crops), 6)])
        p = p * self.trust
        p /= p.sum(1, keepdims=True)
        birds = p.copy()
        birds[:, self.nothing] = 0
        # A bird is only well visible in some of the parts, so the clearest ones decide.
        clear = np.sort(birds, 0)[::-1][:3]
        score = clear.mean(0) if len(clear) == 3 and len({i for i, _ in crops}) > 2 else clear[0]
        order = np.argsort(-score)[:3]
        ranked = [{"species": self.names[i], "confidence": round(float(score[i]), 4)} for i in order if score[i] >= 0.03]
        return ranked, crops[int(np.argmax(birds[:, order[0]]))][0], round(float(p[:, self.nothing].min()), 4)

    def picture(self, data: bytes) -> list[dict]:
        frames = self._decode(["-i", "pipe:0", "-frames:v", "1", "-vf", f"scale={W}:{H}"], data)
        return self._name(frames, [(0, sq) for sq in self._tiles()])[0] if len(frames) else []

    def recording(self, path: Path, still: Path | None = None) -> list[dict]:
        return self.study(path, still)[0]

    def study(self, path: Path, still: Path | None = None) -> tuple[list[dict], dict]:
        """Look at a recording. Saves the frame that shows the visitor best as a picture.

        Returns the best guesses, and what speaks for an empty feeder: how much of the picture the largest
        moving part covered (activity), and how sure the classifier is that there is no bird (no_bird).
        """
        try:
            length = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                                          capture_output=True, timeout=60).stdout)
        except ValueError:
            length = 10.0
        rate = min(4.0, FRAMES / max(length, 1.0))
        frames = self._decode(["-i", str(path), "-vf", f"fps={rate:.4f},scale={W}:{H}", "-frames:v", str(FRAMES)])
        if not len(frames):
            return [], {}
        found = self.moving(frames) if len(frames) > 2 else []
        busy = sorted((i for i, (_, box) in enumerate(found) if box), key=lambda i: -found[i][0])[:8]
        if busy:
            crops = [(i, self._square(*found[i][1])) for i in busy] + [(i, self._square(*found[i][1], grow=2.2, least=320)) for i in busy[:4]]
        else:
            crops = [(i, sq) for i in {0, len(frames) // 2, len(frames) - 1} for sq in self._tiles()]
        ranked, best, nothing = self._name(frames, crops)
        seen = {"no_bird": nothing}
        if found:
            seen["activity"] = round(float(max(((b[2] - b[0]) * (b[3] - b[1]) for _, b in found if b), default=0)) / (W * H), 4)
        if still is not None:
            subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", f"{min(best / rate, max(0.0, length - 0.3)):.2f}", "-i", str(path), "-frames:v", "1",
                            "-q:v", "3", str(still)], timeout=60, stdin=subprocess.DEVNULL)
        return ranked, seen
