"""Birds that somebody knows: the cardinal with the white feather, the jay with one foot.

Two healthy cardinals look the same, to people and to Roost. But a bird with a lasting mark can be told apart. Somebody
taps the mark on a picture. Roost keeps what the bird classifier sees at that spot, in a layer where it still sees
patches and edges, and looks for the same on every later visit of that kind of bird. It only ever asks: "Is this Bent
Crest?" Every yes shows it the mark from one more side, and every no tells it what is not enough.

The camera does not move and the birds stand on the same feeder, so the pictures are compared as they are, without
making the birds the same size. Nothing leaves the server.
"""
from __future__ import annotations

import json
import subprocess
import threading
import time
from pathlib import Path

from bird_look import H, W

LAYERS = (38, 49)  # of the classifier's network: one with a place for every 16 pixels, and one for every 32
FIRST = 96  # how many of the numbers come from the first of them
CELL, ROWS, COLS = 16, 40, 72
TOP = (H - ROWS * CELL) // 2  # pixels left out above and below
FRAMES = 4  # of every recording
MOST_CELLS = 1500
STUDY = 80  # the latest visits of a kind that are looked through
FEW = 8  # visits of a kind that it takes to know what is usual for it
SURE, SURE_TWICE = 0.55, 0.5  # how alike the spot has to be, with one picture of the mark and with more
LEARN = 0.45  # how alike the spot has to be for a yes to show the mark once more
MARKS = 12  # pictures of a mark that are kept
ASK = 6  # questions about one bird at a time
USUAL, SOME = 0.4, 0.25  # the share of other visits that have the same spot, from which it is no mark, or a weak one

TABLES = """
CREATE TABLE IF NOT EXISTS known_birds (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, species TEXT NOT NULL, mark TEXT NOT NULL DEFAULT '', created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS known_visits (bird INTEGER NOT NULL, visit INTEGER NOT NULL, answer TEXT NOT NULL, asked INTEGER NOT NULL DEFAULT 0,
    score REAL, x REAL, y REAL, frame INTEGER, at REAL NOT NULL, PRIMARY KEY (bird, visit));
CREATE TABLE IF NOT EXISTS known_marks (id INTEGER PRIMARY KEY AUTOINCREMENT, bird INTEGER NOT NULL, visit INTEGER NOT NULL, x REAL NOT NULL, y REAL NOT NULL, tapped INTEGER NOT NULL, seen BLOB NOT NULL);
"""


def _number(value, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1:
        raise ValueError(f"{name} must be a number from 0 to 1")
    return float(value)


def _id(value, name: str = "id") -> int:
    if isinstance(value, str) and value.isdigit():
        value = int(value)
    if type(value) is not int or value < 1:
        raise ValueError(f"{name} must be a number")
    return value


class Known:
    def __init__(self, state):
        self.state, self.db = state, state.db
        self.folder, self.pictures = Path(state.data) / "looks", Path(state.data) / "known"
        self.lock = threading.RLock()
        self.working = 0  # recordings that are still to be looked at
        self.found: dict[int, dict] = {}  # bird: what compare() said last
        self.changed: set[int] = set()  # birds whose questions have to be thought over
        with self.db.lock, self.db._connect() as conn:
            conn.executescript(TABLES)
            self.changed = {r["id"] for r in conn.execute("SELECT id FROM known_birds")}

    def _rows(self, sql: str, values=()) -> list[dict]:
        with self.db.lock, self.db._connect() as conn:
            return [dict(r) for r in conn.execute(sql, values).fetchall()]

    def _do(self, *steps) -> None:
        with self.db.lock, self.db._connect() as conn:
            for sql, values in steps:
                conn.execute(sql, values)

    # ---- what is seen ----------------------------------------------------------

    @property
    def looker(self):
        return self.state.birds._own

    def grid(self, frame):
        """What the network sees at every place of a frame: ROWS x COLS x 256, as numbers from 0 to 255."""
        import numpy as np
        self.looker._load()
        fine, coarse = self.looker.net.map(frame[TOP:TOP + ROWS * CELL], LAYERS)
        coarse = coarse.astype(np.float32)
        for axis in (0, 1):  # the coarse one gets as many places as the fine one
            n = coarse.shape[axis]
            at = np.clip((np.arange(2 * n) + 0.5) / 2 - 0.5, 0, n - 1)
            lo = np.floor(at).astype(int)
            t = (at - lo).reshape((-1, 1, 1) if axis == 0 else (1, -1, 1))
            coarse = np.take(coarse, lo, axis) * (1 - t) + np.take(coarse, np.minimum(lo + 1, n - 1), axis) * t
        return np.concatenate([fine, np.rint(coarse).astype(np.uint8)], 2)

    def frames(self, clip: Path) -> list[tuple[int, object, object]]:
        """The frames of a recording that show the visitor best, and where in them it is: (number, frame, ROWS x COLS yes or no)."""
        import numpy as np
        frames, groups = self.looker._visitor(clip)[:2]
        if len(frames) < 3:
            return []
        rank = sorted((i for i, g in enumerate(groups) if g), key=lambda i: -self.looker._sharp(frames[i], groups[i][0][1]) * groups[i][0][0] ** 0.5)
        usual = np.median(frames, 0).mean(2)
        out = []
        for i in rank[:FRAMES]:
            odd = np.abs(frames[i].astype(np.float32).mean(2) - usual)[TOP:TOP + ROWS * CELL].reshape(ROWS, CELL, COLS, CELL).mean((1, 3))
            box = np.zeros((ROWS, COLS), bool)
            for score, (x0, y0, x1, y1) in groups[i][:3]:
                if score >= 0.12 * groups[i][0][0]:
                    box[max(0, y0 - TOP) // CELL:-(-max(0, y1 - TOP) // CELL), x0 // CELL:-(-x1 // CELL)] = True
            hot = np.pad(odd > 9, 1)
            hot = np.any([hot[1 + r:ROWS + 1 + r, 1 + c:COLS + 1 + c] for r in (-1, 0, 1) for c in (-1, 0, 1)], 0)
            bird = box & hot if (box & hot).sum() >= 20 else box
            if bird.sum() > MOST_CELLS:
                bird &= odd >= np.sort(odd[bird])[-MOST_CELLS]
            out.append((i, frames[i], bird))
        return out

    def look(self, visit: dict) -> bool:
        """Look at a visit and keep what was seen, for as long as it may be compared."""
        import numpy as np
        clip = self.state.data / str(visit.get("clip_path") or "-")
        cells, where = [], []
        try:
            for i, frame, bird in self.frames(clip) if clip.is_file() else ():
                rows, cols = np.nonzero(bird)
                cells.append(self.grid(frame)[rows, cols])
                where.append(np.stack([np.full(len(rows), i), rows, cols], 1).astype(np.int16))
        except Exception as exc:
            print(f"roost: looking for known birds in {clip.name}: {exc!r}", flush=True)
            cells = []
        self.folder.mkdir(exist_ok=True)
        tmp = self.folder / f".{visit['id']}.npz"
        np.savez(tmp, cells=np.concatenate(cells) if cells else np.zeros((0, 256), np.uint8), where=np.concatenate(where) if cells else np.zeros((0, 3), np.int16))
        tmp.replace(self.folder / f"{visit['id']}.npz")  # an empty one keeps it from being tried again
        return bool(cells)

    def looked(self, visit_id: int):
        import numpy as np
        try:
            with np.load(self.folder / f"{visit_id}.npz") as z:
                cells, where = z["cells"], z["where"]
        except (OSError, ValueError, KeyError):
            return None
        return (cells, where) if len(cells) else None

    def recent(self, species: str) -> list[dict]:
        """The latest visits of a kind of bird that can be looked at."""
        return self._rows("""SELECT id, ts, clip_path FROM visits WHERE empty = 0 AND clip_path IS NOT NULL AND (species = ? OR (also IS NOT NULL AND EXISTS
                             (SELECT 1 FROM json_each(also) j WHERE json_extract(j.value, '$.species') = ?))) ORDER BY ts DESC LIMIT ?""", (species, species, STUDY))

    # ---- comparing -------------------------------------------------------------

    def usual(self, looks: list):
        """How the numbers of a kind of bird are spread. What all of them have in common says nothing about one."""
        import numpy as np
        some = np.concatenate([cells[::max(1, len(cells) // 400)] for cells, _ in looks]).astype(np.float32)
        return some.mean(0), some.std(0) + 0.1 * some.std() + 1e-3

    @staticmethod
    def plain(seen, usual):
        import numpy as np
        x = (np.asarray(seen, np.float32) - usual[0]) / usual[1]
        parts = [x[..., :FIRST], x[..., FIRST:]]
        return np.concatenate([p / np.maximum(np.linalg.norm(p, axis=-1, keepdims=True), 1e-6) for p in parts], -1) / 2 ** 0.5

    @staticmethod
    def like(cells, where, marks, not_it=None) -> tuple[float, int]:
        """How much the best spot of a visit looks like the mark, and which spot that is.

        With several pictures of the mark, two of them have to agree. With several frames, the two best ones count.
        not_it: spots that looked like the mark and were none. What looks even more like one of those does not count."""
        import numpy as np
        each = cells @ marks.T
        one = each[:, 0] if each.shape[1] == 1 else np.sort(each, 1)[:, -2:].mean(1)
        if not_it is not None:
            one = np.where((cells @ not_it.T).max(1) > one, one - 0.2, one)
        tops = sorted((float(one[where[:, 0] == i].max()) for i in np.unique(where[:, 0])), reverse=True)
        return (tops[0] + tops[1]) / 2 if len(tops) > 2 else tops[0], int(one.argmax())

    @staticmethod
    def place(where, row: dict) -> int | None:
        """Which of the places that were looked at a question was about."""
        import numpy as np
        at = np.nonzero((where == [row["frame"], round((row["y"] * H - TOP) / CELL - 0.5), round(row["x"] * W / CELL - 0.5)]).all(1))[0]
        return int(at[0]) if len(at) else None

    def compare(self, bird: dict) -> dict | None:
        """Every visit that was looked at against this bird: {"scores": {visit: (score, spot)}, "enough": how alike it has to be, "others": share}."""
        import numpy as np
        marks = self._rows("SELECT visit, seen FROM known_marks WHERE bird = ? ORDER BY tapped DESC, id DESC", (bird["id"],))
        ids = [v["id"] for v in self.recent(bird["species"])]
        looks = {i: got for i in ids if (got := self.looked(i))}
        if not marks or len(looks) < FEW:
            return None
        usual = self.usual(list(looks.values()))
        seen = self.plain(np.stack([np.frombuffer(m["seen"], np.float32) for m in marks]), usual)
        answers = {r["visit"]: r["answer"] for r in self._rows("SELECT visit, answer FROM known_visits WHERE bird = ?", (bird["id"],))}
        not_it = {}
        for r in self._rows("SELECT visit, x, y, frame FROM known_visits WHERE bird = ? AND answer = 'no' AND frame IS NOT NULL", (bird["id"],)):
            if r["visit"] in looks and (at := self.place(looks[r["visit"]][1], r)) is not None:
                not_it[r["visit"]] = self.plain(looks[r["visit"]][0][at], usual)
        def against(i):  # a visit is not compared with itself
            others = [v for k, v in not_it.items() if k != i]
            return np.stack(others) if others else None
        scores = {i: self.like(self.plain(cells, usual), where, seen, against(i)) for i, (cells, where) in looks.items() if answers.get(i) != "yes"}
        no = sorted((scores[i][0] for i in scores if answers.get(i) == "no"), reverse=True)
        base = SURE if len(marks) == 1 else SURE_TWICE
        # As sure as it was when it was wrong is not enough. With many answers one of them may have been a slip.
        enough = max(base, no[1 if len(no) > 4 else 0] + 0.01) if no else base
        own = {m["visit"] for m in marks}
        others = [s for i, (s, _) in scores.items() if i not in own]
        return {"scores": scores, "enough": enough, "others": sum(s >= base for s in others) / len(others) if others else 0.0, "of": len(others)}

    # ---- in the background -------------------------------------------------------

    def tick(self) -> None:
        """Look at new visits of the kinds somebody knows a bird of, one at a time, then think over what to ask."""
        birds = self._rows("SELECT * FROM known_birds")
        if not birds or not self.state.birds.looks_at_recordings():
            self.working = 0
            return
        have = {int(p.stem) for p in self.folder.glob("*.npz") if p.stem.isdigit()}
        recent = {s: self.recent(s) for s in {b["species"] for b in birds}}
        todo = {v["id"]: v for visits in recent.values() for v in visits if v["id"] not in have}
        self.working = len(todo)
        new = set()
        for visit in sorted(todo.values(), key=lambda v: -v["ts"]):
            with self.state.classify_lock:
                self.look(visit)
            self.working -= 1
            new.add(visit["id"])
            time.sleep(0.2)
        keep = {v["id"] for visits in recent.values() for v in visits}
        for i in have - keep:
            (self.folder / f"{i}.npz").unlink(missing_ok=True)
        for bird in birds:
            if bird["id"] in self.changed or any(v["id"] in new for v in recent[bird["species"]]):
                self.think(bird)

    def think(self, bird: dict) -> None:
        """Decide which visits to ask about."""
        with self.lock:
            self.changed.discard(bird["id"])
            got = self.found[bird["id"]] = self.compare(bird)
            if got is None:
                return
            answers = {r["visit"]: r["answer"] for r in self._rows("SELECT visit, answer FROM known_visits WHERE bird = ?", (bird["id"],))}
            maybe = {} if got["others"] >= USUAL else {i: s for i, s in got["scores"].items() if s[0] >= got["enough"] and answers.get(i) in (None, "maybe")}
            best = sorted(maybe, key=lambda i: -maybe[i][0])[:ASK]
            steps = [("DELETE FROM known_visits WHERE bird = ? AND visit = ?", (bird["id"], i)) for i, a in answers.items() if a == "maybe" and i not in best]
            for i in best:
                score, spot = maybe[i]
                frame, row, col = (int(n) for n in self.looked(i)[1][spot])
                steps.append(("INSERT OR REPLACE INTO known_visits (bird, visit, answer, asked, score, x, y, frame, at) VALUES (?, ?, 'maybe', 1, ?, ?, ?, ?, ?)",
                              (bird["id"], i, round(score, 4), (col + 0.5) * CELL / W, ((row + 0.5) * CELL + TOP) / H, frame, time.time())))
            self._do(*steps)
        for i in best:
            self.picture(bird["id"], i)
            visit = self.db.get(i) if i not in answers else None
            if visit and time.time() - float(visit["ts"]) < 3600:
                self.state.record_event({"event": "known_bird", "visit_id": i, "species": bird["name"], "alert": "birds"})
        for i in set(answers) - set(best):
            if answers[i] == "maybe":
                (self.pictures / f"{bird['id']}-{i}.jpg").unlink(missing_ok=True)

    def picture(self, bird_id: int, visit_id: int) -> None:
        """The frame a question is about, with the bird as it was when it looked like the known one."""
        row = self._rows("SELECT k.frame, v.clip_path FROM known_visits k JOIN visits v ON v.id = k.visit WHERE k.bird = ? AND k.visit = ?", (bird_id, visit_id))
        to = self.pictures / f"{bird_id}-{visit_id}.jpg"
        clip = self.state.data / str(row[0]["clip_path"] or "-") if row else None
        if not clip or row[0]["frame"] is None or not clip.is_file():
            return
        mark = to.with_suffix(".frame")
        if to.is_file() and mark.is_file() and mark.read_text() == str(row[0]["frame"]):
            return
        frames = self.looker._visitor(clip)[0]
        if row[0]["frame"] >= len(frames):
            return
        self.pictures.mkdir(exist_ok=True)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-i", "-", "-frames:v", "1", "-q:v", "3", str(to)],
                       input=frames[row[0]["frame"]].tobytes(), timeout=30, check=False)
        mark.write_text(str(row[0]["frame"]))

    # ---- what somebody says --------------------------------------------------------

    def _bird(self, bird_id) -> dict:
        got = self._rows("SELECT * FROM known_birds WHERE id = ?", (_id(bird_id),))
        if not got:
            raise ValueError("there is no such bird")
        return got[0]

    def _visit(self, visit_id) -> dict:
        visit = self.db.get(_id(visit_id, "visit"))
        if not visit or visit.get("empty"):
            raise ValueError("there is no bird in that visit")
        return visit

    def _name(self, name, but: int = 0) -> str:
        name = " ".join(str(name or "").split())
        if not 1 <= len(name) <= 40:
            raise ValueError("give the bird a name of up to 40 letters")
        if self._rows("SELECT 1 FROM known_birds WHERE name = ? COLLATE NOCASE AND id != ?", (name, but)):
            raise ValueError(f"there already is a {name}")
        return name

    def _tap(self, visit: dict, x, y):
        """What the network sees where somebody tapped on the picture of a visit."""
        import numpy as np
        x, y = _number(x, "x"), _number(y, "y")
        data = self.state._read_media(visit.get("snapshot_path"))
        frames = self.looker._decode(["-i", "pipe:0", "-frames:v", "1", "-vf", f"scale={W}:{H}"], data) if data else ()
        if not len(frames):
            raise ValueError("that visit has no picture")
        with self.state.classify_lock:
            grid = self.grid(frames[0]).astype(np.float32)
        col, row = np.clip(x * W / CELL - 0.5, 0, COLS - 1), np.clip((y * H - TOP) / CELL - 0.5, 0, ROWS - 1)
        c, r = int(col), int(row)
        c2, r2, t, s = min(c + 1, COLS - 1), min(r + 1, ROWS - 1), col - c, row - r
        seen = (grid[r, c] * (1 - t) + grid[r, c2] * t) * (1 - s) + (grid[r2, c] * (1 - t) + grid[r2, c2] * t) * s
        return x, y, seen.astype(np.float32).tobytes()

    def _yes(self, bird_id: int, visit_id: int, tap=None, asked: int = 0) -> list:
        steps = [("INSERT OR REPLACE INTO known_visits (bird, visit, answer, asked, x, y, at) VALUES (?, ?, 'yes', ?, ?, ?, ?)",
                  (bird_id, visit_id, asked, tap[0] if tap else None, tap[1] if tap else None, time.time()))]
        if tap:
            steps += [("DELETE FROM known_marks WHERE bird = ? AND visit = ?", (bird_id, visit_id)),
                      ("INSERT INTO known_marks (bird, visit, x, y, tapped, seen) VALUES (?, ?, ?, ?, 1, ?)", (bird_id, visit_id, *tap)),
                      ("DELETE FROM known_marks WHERE bird = ? AND id NOT IN (SELECT id FROM known_marks WHERE bird = ? ORDER BY tapped DESC, id DESC LIMIT ?)", (bird_id, bird_id, MARKS))]
        return steps

    def create(self, data: dict) -> dict:
        visit = self._visit(data.get("visit"))
        kinds = [visit.get("species"), *(b["species"] for b in visit.get("also") or [])]
        species = data.get("species") or kinds[0]
        if not species or species not in kinds:
            raise ValueError("say first what kind of bird it is")
        name, mark = self._name(data.get("name")), str(data.get("mark") or "").strip()[:120]
        tap = self._tap(visit, data.get("x"), data.get("y"))
        with self.db.lock, self.db._connect() as conn:
            bird_id = conn.execute("INSERT INTO known_birds (name, species, mark, created) VALUES (?, ?, ?, ?)", (name, species, mark, time.time())).lastrowid
            for sql, values in self._yes(bird_id, visit["id"], tap):
                conn.execute(sql, values)
        self.changed.add(bird_id)
        return self.describe_bird(bird_id)

    def spot(self, data: dict) -> dict:
        """It is this bird, and here is its mark."""
        bird, visit = self._bird(data.get("id")), self._visit(data.get("visit"))
        tap = self._tap(visit, data["x"], data.get("y")) if data.get("x") is not None else None
        self._do(*self._yes(bird["id"], visit["id"], tap))
        self.changed.add(bird["id"])
        return self.describe_bird(bird["id"])

    def answer(self, data: dict) -> dict:
        """Yes or no to "Is this it?", or undo to take back what was said about a visit."""
        import numpy as np
        bird, visit_id, said = self._bird(data.get("id")), _id(data.get("visit"), "visit"), data.get("answer")
        if said not in ("yes", "no", "undo"):
            raise ValueError("answer must be yes, no or undo")
        with self.lock:
            old = (self._rows("SELECT * FROM known_visits WHERE bird = ? AND visit = ?", (bird["id"], visit_id)) or [None])[0]
            if said == "undo":
                self._do(("DELETE FROM known_visits WHERE bird = ? AND visit = ?", (bird["id"], visit_id)), ("DELETE FROM known_marks WHERE bird = ? AND visit = ?", (bird["id"], visit_id)))
            elif said == "no":
                self._do(("INSERT OR REPLACE INTO known_visits (bird, visit, answer, asked, score, x, y, frame, at) VALUES (?, ?, 'no', ?, ?, ?, ?, ?, ?)",
                          (bird["id"], visit_id, old["asked"] if old else 0, *((old[k] for k in ("score", "x", "y", "frame")) if old else (None,) * 4), time.time())),
                         ("DELETE FROM known_marks WHERE bird = ? AND visit = ?", (bird["id"], visit_id)))
            else:
                self._visit(visit_id)
                steps = [("INSERT OR REPLACE INTO known_visits (bird, visit, answer, asked, score, x, y, frame, at) VALUES (?, ?, 'yes', ?, ?, ?, ?, ?, ?)",
                          (bird["id"], visit_id, old["asked"] if old else 0, *((old[k] for k in ("score", "x", "y", "frame")) if old else (None,) * 4), time.time()))]
                look = self.looked(visit_id)
                if old and old["x"] is not None and (old["score"] or 0) >= LEARN and look:  # the mark from one more side
                    at = self.place(look[1], old)
                    if at is not None and len(self._rows("SELECT id FROM known_marks WHERE bird = ?", (bird["id"],))) < MARKS:
                        steps += [("DELETE FROM known_marks WHERE bird = ? AND visit = ?", (bird["id"], visit_id)),
                                  ("INSERT INTO known_marks (bird, visit, x, y, tapped, seen) VALUES (?, ?, ?, ?, 0, ?)",
                                   (bird["id"], visit_id, old["x"], old["y"], look[0][at].astype(np.float32).tobytes()))]
                self._do(*steps)
        self.think(bird)
        return self.describe_bird(bird["id"])

    def change(self, data: dict) -> dict:
        bird = self._bird(data.get("id"))
        name = self._name(data["name"], bird["id"]) if "name" in data else bird["name"]
        mark = str(data["mark"] or "").strip()[:120] if "mark" in data else bird["mark"]
        self._do(("UPDATE known_birds SET name = ?, mark = ? WHERE id = ?", (name, mark, bird["id"])))
        return self.describe_bird(bird["id"])

    def forget(self, data: dict) -> dict:
        bird = self._bird(data.get("id"))
        with self.lock:
            self._do(*((f"DELETE FROM {t} WHERE {c} = ?", (bird["id"],)) for t, c in (("known_marks", "bird"), ("known_visits", "bird"), ("known_birds", "id"))))
        self.found.pop(bird["id"], None)
        for p in self.pictures.glob(f"{bird['id']}-*"):
            p.unlink(missing_ok=True)
        return self.describe()

    # ---- telling -------------------------------------------------------------------

    def _card(self, bird: dict) -> dict:
        rows = self._rows("""SELECT v.id, v.ts, v.snapshot_path, v.shot, v.favorite FROM known_visits k JOIN visits v ON v.id = k.visit
                             WHERE k.bird = ? AND k.answer = 'yes' ORDER BY v.ts DESC""", (bird["id"],))
        shown = max((r for r in rows if r["snapshot_path"]), key=lambda r: (r["favorite"] or 0, r["shot"] or 0), default=None)
        asked = {r["answer"]: r["n"] for r in self._rows("SELECT answer, COUNT(*) AS n FROM known_visits WHERE bird = ? AND asked = 1 GROUP BY answer", (bird["id"],))}
        return {**bird, "visits": len(rows), "first": rows[-1]["ts"] if rows else None, "last": rows[0]["ts"] if rows else None,
                "picture": "/media/" + shown["snapshot_path"] if shown else None, "questions": asked.get("maybe", 0),
                "right": asked.get("yes", 0), "wrong": asked.get("no", 0)}

    def _questions(self, bird_id: int | None = None) -> list[dict]:
        rows = self._rows("""SELECT k.bird, k.visit, k.score, k.x, k.y, b.name, b.species, b.mark, v.ts, v.snapshot_path FROM known_visits k JOIN known_birds b ON b.id = k.bird
                             JOIN visits v ON v.id = k.visit WHERE k.answer = 'maybe' AND (? IS NULL OR k.bird = ?) ORDER BY k.score DESC""", (bird_id, bird_id))
        out = []
        for r in rows:
            own = self._rows("""SELECT m.x, m.y, v.snapshot_path FROM known_marks m JOIN visits v ON v.id = m.visit WHERE m.bird = ? AND m.tapped = 1 AND v.snapshot_path IS NOT NULL
                                ORDER BY m.id DESC LIMIT 1""", (r["bird"],))
            made = self.pictures / f"{r['bird']}-{r['visit']}.jpg"
            if not made.is_file():
                continue  # still being made
            out.append({**{k: r[k] for k in ("bird", "visit", "name", "species", "mark", "ts", "x", "y")}, "sure": round(r["score"] * 100), "picture": f"/media/known/{made.name}?{int(made.stat().st_mtime)}",
                        "known": {"x": own[0]["x"], "y": own[0]["y"], "picture": "/media/" + own[0]["snapshot_path"]} if own else None})
        return out

    def describe(self, visit_id=None) -> dict:
        birds = [self._card(b) for b in self._rows("SELECT * FROM known_birds ORDER BY name COLLATE NOCASE")]
        out = {"birds": sorted(birds, key=lambda b: -(b["last"] or 0)), "working": self.working}
        if visit_id:
            rows = {r["bird"]: r["answer"] for r in self._rows("SELECT bird, answer FROM known_visits WHERE visit = ?", (_id(visit_id, "visit"),))}
            return {**out, "said": rows}
        return {**out, "questions": self._questions()}

    def describe_bird(self, bird_id) -> dict:
        bird = self._bird(bird_id)
        visits = self._rows("""SELECT v.id, v.ts, v.snapshot_path, v.also, v.species, v.flock, k.asked, m.x, m.y, m.tapped FROM known_visits k JOIN visits v ON v.id = k.visit
                               LEFT JOIN known_marks m ON m.bird = k.bird AND m.visit = k.visit WHERE k.bird = ? AND k.answer = 'yes' ORDER BY v.ts DESC""", (bird["id"],))
        import datetime as dt
        when = [dt.datetime.fromtimestamp(v["ts"], self.db.tz) for v in visits]
        hours = [0] * 24
        for w in when:
            hours[w.hour] += 1
        company: dict[str, int] = {}
        for v in visits:
            there = {b.get("species") for b in json.loads(v["also"] or "[]")} | {v["species"]}
            for name in there - {bird["species"], None, ""}:
                company[name] = company.get(name, 0) + 1
            if (v["flock"] or 1) > 1:
                company["another " + bird["species"]] = company.get("another " + bird["species"], 0) + 1
        for r in self._rows("""SELECT b.name, COUNT(*) AS n FROM known_visits k JOIN known_visits o ON o.visit = k.visit AND o.bird != k.bird AND o.answer = 'yes'
                               JOIN known_birds b ON b.id = o.bird WHERE k.bird = ? AND k.answer = 'yes' GROUP BY b.id""", (bird["id"],)):
            company[r["name"]] = r["n"]
        got = self.found.get(bird["id"])
        state = "waiting" if got is None else "usual" if got["others"] >= USUAL else "weak" if got["others"] >= SOME else "good"
        return {**self._card(bird), "days": len({w.date() for w in when}), "hours": hours, "company": sorted(company.items(), key=lambda c: (-c[1], c[0]))[:6],
                "all": [{"id": v["id"], "ts": v["ts"], "picture": "/media/" + v["snapshot_path"] if v["snapshot_path"] else None, "asked": bool(v["asked"])} for v in visits[:60]],
                "marks": [{"visit": v["id"], "x": v["x"], "y": v["y"], "picture": "/media/" + v["snapshot_path"]} for v in visits if v["tapped"] and v["snapshot_path"]][:MARKS],
                "mark_is": state, "others": round(100 * got["others"]) if got else None, "of": got["of"] if got else len(self.recent(bird["species"])), "need": FEW,
                "working": self.working, "asking": self._questions(bird["id"])}
