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
SURE = 0.6  # how sure the classifier has to be of one part for it to speak for another bird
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
    def parts(frames) -> list[list[tuple[float, tuple[int, int, int, int]]]]:
        """For each frame the boxes around its unusual parts, and how unusual each is. The largest comes first."""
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
            hot, groups = d > 11, []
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
                if len(group) > 1:
                    r, c = [p[0] for p in group], [p[1] for p in group]
                    groups.append((float(sum(d[p] for p in group)), (min(c) * CELL, min(r) * CELL, (max(c) + 1) * CELL, (max(r) + 1) * CELL)))
            out.append(sorted(groups, key=lambda g: -g[0]))
        return out

    @classmethod
    def moving(cls, frames) -> list[tuple[float, tuple[int, int, int, int] | None]]:
        """For each frame how much of it is unusual, and the box around the largest unusual part."""
        return [(found[0] if found else (0.0, None)) for found in cls.parts(frames)]

    # ---- several birds -----------------------------------------------------------------

    @staticmethod
    def _apart(a, b) -> bool:
        """Whether two boxes show different places. What is close together may be one bird."""
        return min(a[2], b[2]) - max(a[0], b[0]) <= -CELL or min(a[3], b[3]) - max(a[1], b[1]) <= -CELL

    @classmethod
    def company(cls, main: str, votes: list[tuple[int, tuple, str, float]], known: set | None = None) -> tuple[int, list[dict]]:
        """Who else is in the recording.

        votes: (frame, box, species, how sure) for the parts that show a bird clearly. Returns how many of the main
        species were there at the same time, and the other species. One bird can look like two species from different
        sides, so another name only counts when both birds are in the picture together, or when the other one was
        there several times and not in the place where the main one had just been. known: the kinds that have been here.
        """
        def together(name: str) -> int:
            most, twice = 1, 0
            for frame in {v[0] for v in votes}:
                places, weakest = [], 1.0
                for _, box, _, sure in sorted((v for v in votes if v[0] == frame and v[2] == name), key=lambda v: -v[3]):
                    if all(cls._apart(box, other) for other in places):
                        places.append(box)
                        weakest = min(weakest, sure)
                if len(places) > 1:
                    twice += 1
                    if weakest >= 0.85:
                        twice += 1
                    most = max(most, len(places))
            return most if twice > 1 else 1

        def same_bird(a, b) -> bool:  # in the same place, in the same moment or right after
            return abs(a[0] - b[0]) <= 1 and not cls._apart(a[1], b[1])

        found = []
        ours = [v for v in votes if v[2] == main]
        for name in dict.fromkeys(v[2] for v in votes if v[2] != main) if ours else ():
            theirs = [v for v in votes if v[2] == name]
            clean = [v for v in theirs if not any(same_bird(v, o) for o in ours)]
            if len(clean) < len(theirs) / 2 or not clean:
                continue  # mostly the main one seen from another side
            best, frames = max(v[3] for v in clean), len({v[0] for v in clean if v[3] >= 0.75})
            both = any(v[3] >= 0.7 and v[0] == o[0] for v in clean for o in ours)
            sure = best >= 0.85 and (frames >= 3 or both) or best >= 0.7 and both and len({v[0] for v in clean}) > 1
            if known is not None and name not in known:  # a surprise needs more than that
                sure = best >= 0.9 and frames >= 4
            if sure:
                found.append((sum(v[3] for v in clean), name, best, clean))
        others = []
        for weight, name, best, clean in sorted(found, key=lambda f: -f[0]):
            if any(sum(any(same_bird(v, o) for o in taken) for v in clean) >= len(clean) / 2 for _, _, _, taken in others):
                continue  # another name for one that is in the list
            others.append((weight, name, best, clean))
        return together(main), sorted(({"species": n, "confidence": round(best, 4), "count": together(n)} for _, n, best, _ in others), key=lambda o: -o["confidence"])[:4]

    # ---- naming ------------------------------------------------------------------------

    def _scores(self, frames, crops):
        import numpy as np
        self._load()
        p = np.concatenate([self.net.scores(np.stack([self._cut(frames[i], *sq) for i, sq in crops[k:k + 6]])) for k in range(0, len(crops), 6)])
        p = p * self.trust
        return p / p.sum(1, keepdims=True)

    def _others(self, frames, groups, main: str, known: set | None = None) -> tuple[int, list[dict]]:
        """Look at every part that moves on its own, not only the largest one."""
        places = []
        for i, found in enumerate(groups):
            if found:
                places += [(i, box) for score, box in found[:4] if score >= 0.12 * found[0][0]]
        places = places[:36]
        if not places:
            return 1, []
        votes = []
        for (i, box), p in zip(places, self._scores(frames, [(i, self._square(*box)) for i, box in places])):
            k = int(p.argmax())
            if k != self.nothing and p[k] >= SURE:
                votes.append((i, box, self.names[k], float(p[k])))
        return self.company(main, votes, known)

    @staticmethod
    def _sharp(frame, box) -> float:
        """How crisp a part is: how much each pixel differs from its neighbors. 0 to 1."""
        import numpy as np
        g = frame[box[1]:box[3], box[0]:box[2]].astype(np.float32).mean(2)
        if min(g.shape) < 3:
            return 0.0
        edge = 4 * g[1:-1, 1:-1] - g[:-2, 1:-1] - g[2:, 1:-1] - g[1:-1, :-2] - g[1:-1, 2:]
        return min(1.0, float(edge.std()) / 25)

    def _name(self, frames, crops: list[tuple[int, tuple]]) -> tuple[list[dict], int, float, float]:
        """crops: (frame, square). Returns the best guesses, the frame that shows it best, how sure it is that no part
        shows a bird, and how good a picture that frame makes (0 to 1)."""
        import numpy as np
        p = self._scores(frames, crops)
        birds = p.copy()
        birds[:, self.nothing] = 0
        # A bird is only well visible in some of the parts, so the clearest ones decide.
        clear = np.sort(birds, 0)[::-1][:3]
        score = clear.mean(0) if len(clear) == 3 and len({i for i, _ in crops}) > 2 else clear[0]
        order = np.argsort(-score)[:3]
        ranked = [{"species": self.names[i], "confidence": round(float(score[i]), 4)} for i in order if score[i] >= 0.03]
        # The best picture: clearly this bird, crisp, and large.
        sure = birds[:, order[0]]
        shots = {k: float(sure[k]) * (0.3 + self._sharp(frames[crops[k][0]], crops[k][1])) / 1.3 * ((crops[k][1][3] - crops[k][1][1]) / H) ** 0.5
                 for k in np.nonzero(sure >= 0.7 * sure.max())[0]}
        best = max(shots, key=shots.get)
        return ranked, crops[best][0], round(float(p[:, self.nothing].min()), 4), round(float(shots[best]), 4)

    def picture(self, data: bytes) -> list[dict]:
        frames = self._decode(["-i", "pipe:0", "-frames:v", "1", "-vf", f"scale={W}:{H}"], data)
        return self._name(frames, [(0, sq) for sq in self._tiles()])[0] if len(frames) else []

    def recording(self, path: Path, still: Path | None = None) -> list[dict]:
        return self.study(path, still)[0]

    def sight(self, path: Path):
        """What the network sees in a recording, without putting a name to it. See animals.py."""
        frames, _, crops = self._visitor(path)[:3]
        if not len(frames):
            return None
        self._load()
        return self._saw(frames, crops)

    def _saw(self, frames, crops):
        """What the network saw where most of the movement was."""
        import numpy as np
        return self.net.look(np.stack([self._cut(frames[i], *sq) for i, sq in crops[:3]]))[1].mean(0)

    def _visitor(self, path: Path):
        """The frames of a recording, the parts that move in each, the squares to look at, frames a second, and seconds."""
        try:
            length = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                                          capture_output=True, timeout=60).stdout)
        except ValueError:
            length = 10.0
        rate = min(4.0, FRAMES / max(length, 1.0))
        frames = self._decode(["-i", str(path), "-vf", f"fps={rate:.4f},scale={W}:{H}", "-frames:v", str(FRAMES)])
        if not len(frames):
            return frames, [], [], rate, length
        groups = self.parts(frames) if len(frames) > 2 else []
        found = [g[0] if g else (0.0, None) for g in groups]
        busy = sorted((i for i, (_, box) in enumerate(found) if box), key=lambda i: -found[i][0])[:8]
        if busy:
            crops = [(i, self._square(*found[i][1])) for i in busy] + [(i, self._square(*found[i][1], grow=2.2, least=320)) for i in busy[:4]]
        else:
            crops = [(i, sq) for i in {0, len(frames) // 2, len(frames) - 1} for sq in self._tiles()]
        return frames, groups, crops, rate, length

    def study(self, path: Path, still: Path | None = None, known: set | None = None) -> tuple[list[dict], dict]:
        """Look at a recording. Saves the frame that shows the visitor best as a picture.

        Returns the best guesses, and what speaks for an empty feeder: how much of the picture the largest
        moving part covered (activity), and how sure the classifier is that there is no bird (no_bird). With several
        birds also how many of the first kind there are (count), and the other kinds (also).
        """
        frames, groups, crops, rate, length = self._visitor(path)
        if not len(frames):
            return [], {}
        found = [g[0] if g else (0.0, None) for g in groups]
        ranked, best, nothing, shot = self._name(frames, crops)
        seen = {"no_bird": nothing, "shot": shot, "sight": self._saw(frames, crops)}
        if ranked and ranked[0]["confidence"] >= 0.5:
            seen["count"], seen["also"] = self._others(frames, groups, ranked[0]["species"], known)
        if found:
            seen["activity"] = round(float(max(((b[2] - b[0]) * (b[3] - b[1]) for _, b in found if b), default=0)) / (W * H), 4)
        if still is not None:
            subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", f"{min(best / rate, max(0.0, length - 0.3)):.2f}", "-i", str(path), "-frames:v", "1",
                            "-q:v", "3", str(still)], timeout=60, stdin=subprocess.DEVNULL)
        return ranked, seen
