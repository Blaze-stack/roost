"""Squirrels and other visitors that are no birds: learned from the visits somebody labelled.

The classifier only knows birds, and calls a squirrel some bird or nothing. But the network behind it sees more than
the names it was taught: two pictures of a squirrel look alike to it. So Roost keeps what the network saw in each visit
(1280 numbers), and once a few visits have been labelled Squirrel, it recognizes the next one by its likeness to them.
Nothing leaves the server, and every label makes it better.

The same helps with birds: a grackle that fills the picture looks like a crow or a turkey to the classifier. When it is
not sure, and the visits that look most like this one were all confirmed as one kind, then that is what it is.
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

ANIMALS = ("Squirrel", "Chipmunk", "Raccoon", "Cat", "Rat", "Mouse", "Opossum", "Deer", "Rabbit", "Bear", "Dog")
LIKE = 0.45  # how alike (1 = the same) two sights must be, after what all sights share has been taken away
BIRD_LIKE, BIRD_VOTES, UNSURE = 0.6, 4, 0.75  # the same for birds: how alike, how many have to agree, and up to which confidence of the classifier
MARGIN = 0.05  # how much more it must look like the animal than like any bird
SURE_BIRD = 0.9  # the classifier is this sure of a bird: then it is one
SOON = 180  # an alarm later than this after the visit would only scare the next bird
MOST = 4000  # sights that are compared
EACH = 250  # visits of one kind that are studied to learn from what was confirmed before
APART = 600  # visits closer together than this are likely the same bird, so one says nothing about how well Roost knows the other


def is_animal(name) -> bool:
    return str(name or "").strip().lower() in {a.lower() for a in ANIMALS}


def animal_name(name: str) -> str:
    """Squirrel for squirrel, so that there is only one of it."""
    return next((a for a in ANIMALS if a.lower() == str(name).strip().lower()), name)


class Animals:
    DEFAULTS = {"learn": True, "light": False, "siren": False, "which": ["Squirrel"], "pause": 10}

    def __init__(self, state):
        self.state, self.db = state, state.db
        self.path = Path(state.data) / "animals.json"
        self.values = dict(self.DEFAULTS)
        self.last = 0.0  # when the alarm last went off
        self.exam: dict = {}
        self.lock = threading.Lock()
        with self.db.lock, self.db._connect() as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS sights (visit_id INTEGER PRIMARY KEY, seen BLOB NOT NULL)")
        try:
            self.values = self._clean(json.loads(self.path.read_text(encoding="utf-8")))
        except FileNotFoundError:
            pass
        except (OSError, ValueError, AttributeError) as exc:
            print(f"roost: ignoring unreadable animals.json: {exc}", flush=True)

    def _clean(self, data: dict) -> dict:
        new = dict(self.values)
        for k in ("learn", "light", "siren"):
            if k in data:
                if not isinstance(data[k], bool):
                    raise ValueError(f"{k} must be true or false")
                new[k] = data[k]
        if "which" in data:
            if not isinstance(data["which"], list) or not all(is_animal(x) for x in data["which"]):
                raise ValueError("which must be some of " + ", ".join(ANIMALS))
            new["which"] = [a for a in ANIMALS if a in {animal_name(x) for x in data["which"]}]
        if "pause" in data:
            if data["pause"] not in (2, 10, 30, 60):
                raise ValueError("pause must be 2, 10, 30 or 60 minutes")
            new["pause"] = data["pause"]
        return new

    def save(self, data: dict, write) -> dict:
        new = self._clean(data)
        write(self.path, new)
        self.values = new
        return self.describe()

    def describe(self) -> dict:
        marks = ",".join("?" * len(ANIMALS))
        with self.db.lock, self.db._connect() as conn:
            taught = {r["species"]: r["n"] for r in conn.execute(
                f"SELECT v.species, COUNT(*) AS n FROM visits v JOIN sights s ON s.visit_id = v.id WHERE v.verified = 1 AND v.empty = 0 AND v.species IN ({marks}) GROUP BY v.species", ANIMALS)}
            today = {r["species"]: r["n"] for r in conn.execute(
                f"SELECT species, COUNT(*) AS n FROM visits WHERE empty = 0 AND ts >= ? AND species IN ({marks}) GROUP BY species", (time.time() - 86400, *ANIMALS))}
        return {**self.values, "animals": list(ANIMALS), "taught": taught, "lately": today, "birds": self.examine()}

    # ---- learning and recognizing --------------------------------------------

    def keep(self, visit_id: int, sight) -> None:
        with self.db.lock, self.db._connect() as conn:
            conn.execute("INSERT OR REPLACE INTO sights (visit_id, seen) VALUES (?, ?)", (int(visit_id), sight.astype("<f2").tobytes()))
            conn.execute("DELETE FROM sights WHERE visit_id NOT IN (SELECT id FROM visits)")

    def known(self) -> tuple[list[str], object]:
        """What has been confirmed: every animal, and the latest birds."""
        import numpy as np
        marks = ",".join("?" * len(ANIMALS))
        with self.db.lock, self.db._connect() as conn:
            rows = conn.execute(f"SELECT v.species, s.seen FROM sights s JOIN visits v ON v.id = s.visit_id WHERE v.empty = 0 AND v.verified = 1 AND length(s.seen) > 0 AND v.species IN ({marks}) ORDER BY v.ts DESC LIMIT 500", ANIMALS).fetchall()
            rows += conn.execute(f"""SELECT v.species, s.seen FROM sights s JOIN visits v ON v.id = s.visit_id WHERE v.empty = 0 AND COALESCE(v.species, '') != '' AND v.species NOT IN ({marks})
                                     AND v.verified = 1 AND length(s.seen) > 0 ORDER BY v.ts DESC LIMIT ?""", (*ANIMALS, MOST)).fetchall()
        return [r["species"] for r in rows], np.stack([np.frombuffer(r["seen"], "<f2").astype(np.float32) for r in rows]) if rows else None

    def recognize(self, sight, result: dict) -> dict:
        """The classifier's answer, or what somebody has shown Roost before."""
        import numpy as np
        if not self.values["learn"] or (result.get("confidence") or 0) >= SURE_BIRD:
            return result
        names, seen = self.known()
        if seen is None:
            return result
        wild = np.array([is_animal(n) for n in names])
        # What every sight has in common (a feeder, a lawn) says nothing. Take it away once there is enough to know it by.
        common = seen[~wild].mean(0) if (~wild).sum() >= 20 else np.full(seen.shape[1], float(seen.mean()), np.float32)
        def plain(x):
            x = x - common
            return x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), 1e-6)
        like = plain(seen) @ plain(np.asarray(sight, np.float32))
        bird = float(like[~wild].max()) if (~wild).any() else -1.0
        if wild.any():
            best = int(np.argmax(np.where(wild, like, -1)))
            if like[best] >= LIKE and like[best] >= bird + MARGIN:
                return self._instead(result, names[best], float(like[best]))
        near = np.argsort(-like)[:BIRD_VOTES]
        kind = names[near[0]]
        if (result.get("confidence") or 0) < UNSURE and (~wild).sum() >= 20 and kind != result.get("species") and like[near[-1]] >= BIRD_LIKE and {names[i] for i in near} == {kind}:
            return self._instead(result, kind, float(like[near].mean()))
        return result

    @staticmethod
    def _instead(result: dict, name: str, like: float) -> dict:
        sure = round(min(0.99, 0.5 + like / 2), 4)
        guesses = [{"species": name, "confidence": sure}] + [d for d in result.get("detections") or [] if d.get("species") != name][:2]
        return {**result, "species": name, "confidence": sure, "detections": guesses, "status": "identified", "count": 1, "also": []}

    def to_study(self) -> list[int]:
        """Confirmed visits that Roost has not learned from yet, such as imported ones. The rarest kinds first."""
        with self.db.lock, self.db._connect() as conn:
            rows = conn.execute("""SELECT v.id, v.species, s.visit_id AS done FROM visits v LEFT JOIN sights s ON s.visit_id = v.id
                                   WHERE v.verified = 1 AND v.empty = 0 AND COALESCE(v.species, '') != '' AND v.clip_path IS NOT NULL ORDER BY v.ts DESC""").fetchall()
        have: dict[str, int] = {}
        todo: dict[str, list[int]] = {}
        for r in rows:
            if r["done"] is None:
                todo.setdefault(r["species"], []).append(r["id"])
            else:
                have[r["species"]] = have.get(r["species"], 0) + 1
        out = []
        for kind in sorted(todo, key=lambda k: len(todo[k]) + have.get(k, 0)):
            room = max(0, EACH - have.get(kind, 0))
            step = max(1, len(todo[kind]) // room) if room else 1
            out += todo[kind][::step][:room]  # spread over all the days
        return out

    def forget(self, visit_id: int) -> None:
        """Nothing can be learned from this one. An empty sight keeps it from being tried again."""
        with self.db.lock, self.db._connect() as conn:
            conn.execute("INSERT OR IGNORE INTO sights (visit_id, seen) VALUES (?, x'')", (int(visit_id),))

    def examine(self) -> dict:
        """How well Roost would have named the confirmed visits from the others: how many it dares to name, and how many of those are right."""
        import numpy as np
        with self.db.lock, self.db._connect() as conn:
            rows = conn.execute("""SELECT v.species, v.ts, s.seen FROM sights s JOIN visits v ON v.id = s.visit_id
                                   WHERE v.empty = 0 AND v.verified = 1 AND COALESCE(v.species, '') != '' AND length(s.seen) > 0 ORDER BY v.ts DESC LIMIT 2000""").fetchall()
        n = len(rows)
        if n < 20 or abs(n - self.exam.get("of", 0)) < 0.05 * n:
            return {**self.exam, "learned": n}
        seen = np.stack([np.frombuffer(r["seen"], "<f2") for r in rows]).astype(np.float32)
        seen -= seen.mean(0)
        seen /= np.maximum(np.linalg.norm(seen, axis=1, keepdims=True), 1e-6)
        at = np.array([r["ts"] for r in rows])
        names = np.array([r["species"] for r in rows])
        named = right = first = asked = 0
        for i in range(n):
            like = seen @ seen[i]
            like[np.abs(at - at[i]) < APART] = -1
            near = np.argsort(-like)[:BIRD_VOTES]
            if like[near[-1]] <= -1:
                continue
            asked += 1
            first += bool(names[near[0]] == names[i])
            if like[near[-1]] >= BIRD_LIKE and len(set(names[near])) == 1:
                named += 1
                right += bool(names[near[0]] == names[i])
        self.exam = {"of": n, "asked": asked, "named": named, "right": right, "nearest": first}
        return {**self.exam, "learned": n}

    # ---- the alarm -----------------------------------------------------------

    def seen(self, visit: dict, now: float | None = None) -> str:
        """An animal was recognized. Works the light or the siren if somebody wants that, and says what it did."""
        now = now or time.time()
        if visit["species"] not in self.values["which"]:
            return ""
        done = []
        with self.lock:
            unit = self.state.units.all.get(visit.get("camera")) or self.state.unit
            if now - float(visit["ts"]) <= SOON and now - self.last >= self.values["pause"] * 60:
                if self.values["light"] and unit.link.press("light 1"):
                    done.append("light")
                    timer = threading.Timer(12, unit.link.press, ("light 0",))
                    timer.daemon = True
                    timer.start()
                if self.values["siren"] and unit.link.press("siren"):
                    done.append("alarm")
                if done:
                    self.last = now
        return " and ".join(done)
