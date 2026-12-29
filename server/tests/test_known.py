"""Birds that somebody knows by a mark: tapping it, the questions, and what the answers change."""
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_camera import Base  # noqa: E402 (also finds the server's modules)

import known  # noqa: E402

try:
    import numpy as np
except ImportError:
    np = None

BIRD = Path(__file__).parent / "data" / "chickadee.jpg"


@unittest.skipIf(np is None, "NumPy is not installed")
class TestKnown(Base):
    def setUp(self):
        super().setUp()
        self.db, self.k = self.state.db, self.state.known
        rng = self.rng = np.random.default_rng(5)
        self.feathers = rng.integers(60, 200, (30, 256)).astype(float)  # what every cardinal has
        self.mark, self.trick = rng.integers(60, 200, (2, 256)).astype(float)
        self.trick = 0.45 * self.trick + 0.55 * self.mark  # something that looks a bit like the mark
        self.has: dict[int, str] = {}
        self.state.birds.looks_at_recordings = lambda: True
        self.k.look = self.look
        self.k.picture = self.picture
        self.k._tap = lambda visit, x, y: (known._number(x, "x"), known._number(y, "y"), self.near(self.mark if self.has[visit["id"]] == "mark" else self.feathers[3]).astype(np.float32).tobytes())
        mock.patch("known.time.sleep").start()
        self.addCleanup(mock.patch.stopall)

    def near(self, what):
        return np.clip(what + self.rng.normal(0, 12, 256), 0, 255)

    def look(self, visit):
        cells, where = [], []
        for frame in range(4):
            for i in range(60):
                cells.append(self.near(self.feathers[i % 30])), where.append((frame, 10 + i // 10, 20 + i % 10))
            what = self.has[visit["id"]]
            if what in ("mark", "trick"):
                cells.append(self.near(getattr(self, what))), where.append((frame, 30, 40))
        self.k.folder.mkdir(exist_ok=True)
        np.savez(self.k.folder / f"{visit['id']}.npz", cells=np.rint(cells).astype(np.uint8), where=np.array(where, np.int16))

    def picture(self, bird, visit):
        self.k.pictures.mkdir(exist_ok=True)
        (self.k.pictures / f"{bird}-{visit}.jpg").write_bytes(b"jpg")

    def visit(self, has="", species="Northern Cardinal", age=7200, **more):
        v = self.db.create_visit(camera="birdfeeder", ts=time.time() - age - 1000 * len(self.has), clip_path="clips/x.mp4", snapshot_path="snapshots/x.jpg")
        self.db.update_visit(v["id"], {"species": species, "verified": True, **more})
        self.has[v["id"]] = has
        return v["id"]

    def make(self, visit, name="Snowflake", **more):
        return self.admin("/api/known", {"visit": visit, "name": name, "x": 0.5, "y": 0.6, **more})

    def asked(self):
        return {q["visit"] for q in self.admin("/api/known")[1]["questions"]}

    def test_it_finds_the_others_and_learns(self):
        plain = [self.visit() for _ in range(12)]
        marked = [self.visit("mark") for _ in range(4)]
        code, bird = self.make(marked[0], mark="White feather")
        self.assertEqual((code, bird["visits"], bird["mark_is"], bird["species"]), (200, 1, "waiting", "Northern Cardinal"))
        self.k.tick()
        self.assertEqual(self.asked(), set(marked[1:]))
        q = self.admin("/api/known")[1]["questions"][0]
        self.assertAlmostEqual(q["x"], 40.5 * 16 / 1152)
        self.assertEqual((q["known"]["x"], q["mark"]), (0.5, "White feather"))
        self.assertEqual(self.req(q["picture"].split("?")[0])[0], 200)
        for v in marked[1:]:
            code, bird = self.admin("/api/known/answer", {"id": 1, "visit": v, "answer": "yes"})
            self.assertEqual(code, 200)
        self.assertEqual((bird["visits"], bird["right"], bird["wrong"], bird["mark_is"], bird["asking"], len(bird["marks"])), (4, 3, 0, "good", [], 1))
        with self.db._connect() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM known_marks").fetchone()[0], 4)  # every yes showed it the mark again
        new = self.visit("mark", age=-100000)
        self.k.tick()
        self.assertEqual(self.asked(), {new})
        self.assertEqual(self.admin(f"/api/known?visit={new}")[1]["said"], {"1": "maybe"})
        self.assertEqual(self.admin(f"/api/known?visit={plain[0]}")[1]["said"], {})

    def test_a_no_makes_it_stricter(self):
        for _ in range(12):
            self.visit()
        real, wrong = self.visit("mark"), [self.visit("trick") for _ in range(3)]
        self.make(real)
        self.k.tick()
        self.assertTrue(self.asked() and self.asked() <= set(wrong), self.asked())
        for _ in range(3):
            for v in sorted(self.asked())[:1]:
                bird = self.admin("/api/known/answer", {"id": 1, "visit": v, "answer": "no"})[1]
        self.assertEqual(self.asked(), set())  # not about the same trick again
        self.assertGreaterEqual(bird["wrong"], 1)
        again = self.visit("mark")
        self.k.tick()
        self.assertEqual(self.asked(), {again})

    def test_an_ordinary_spot_is_no_mark(self):
        ids = [self.visit() for _ in range(12)]
        self.make(ids[0], "Plain Jane")
        self.k.tick()
        bird = self.admin("/api/known/bird?id=1")[1]
        self.assertEqual((bird["mark_is"], bird["others"], bird["asking"]), ("usual", 100, []))

    def test_it_needs_some_visits_first(self):
        ids = [self.visit("mark") for _ in range(4)]
        self.make(ids[0])
        self.k.tick()
        bird = self.admin("/api/known/bird?id=1")[1]
        self.assertEqual((bird["mark_is"], bird["of"], bird["need"], self.asked()), ("waiting", 4, 8, set()))

    def test_what_is_refused(self):
        v = self.visit("mark")
        for change in ({"name": ""}, {"name": "x" * 41}, {"x": 2}, {"y": "a"}, {"visit": 999}, {"species": "Blue Jay"}):
            self.assertEqual(self.admin("/api/known", {"visit": v, "name": "A", "x": 0.1, "y": 0.1, **change})[0], 400, change)
        self.assertEqual(self.make(v)[0], 200)
        self.assertEqual(self.make(v, "snowflake")[0], 400)  # there is one already
        self.assertEqual(self.admin("/api/known/answer", {"id": 1, "visit": v, "answer": "perhaps"})[0], 400)
        self.assertEqual(self.admin("/api/known/bird?id=7")[0], 400)

    def test_changing_and_forgetting(self):
        a, b = self.visit("mark"), self.visit("mark", also=[{"species": "Blue Jay"}])
        self.make(a)
        bird = self.admin("/api/known/spot", {"id": 1, "visit": b})[1]
        self.assertEqual((bird["visits"], bird["company"], bird["days"]), (2, [["Blue Jay", 1]], bird["days"]))
        self.assertEqual(self.admin("/api/known/change", {"id": 1, "name": "Flake"})[1]["name"], "Flake")
        self.assertEqual(self.admin("/api/known/answer", {"id": 1, "visit": b, "answer": "undo"})[1]["visits"], 1)
        self.assertEqual(self.admin("/api/known/forget", {"id": 1})[1]["birds"], [])
        self.assertIsNotNone(self.db.get(a))
        with self.db._connect() as conn:
            self.assertEqual([conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("known_marks", "known_visits")], [0, 0])

    def test_only_what_is_needed_is_kept(self):
        self.visit(species="Blue Jay")
        self.k.tick()
        self.assertFalse(self.k.folder.exists())  # nobody knows a bird yet
        self.make(self.visit("mark"))
        self.k.tick()
        self.assertEqual(len(list(self.k.folder.glob("*.npz"))), 1)  # and no jays


@unittest.skipIf(np is None, "NumPy is not installed")
class TestSeeing(Base):
    def test_the_map_is_what_the_classifier_sees(self):
        look = self.state.birds._own
        look._load()
        image = np.random.default_rng(1).integers(0, 255, (224, 224, 3)).astype(np.uint8)
        last = max(n for n, s in enumerate(look.net.steps) if "stride" in s[4])
        scale, zero = look.net.steps[last][3]
        there = look.net.map(image, (last,))[0]
        np.testing.assert_allclose((there.astype(float).mean((0, 1)) - zero) * scale, look.net.look(image[None])[1][0], atol=1e-3)

    def test_it_looks_at_the_bird(self):
        clip = self.state.data / "clips" / "b.mp4"
        clip.parent.mkdir(exist_ok=True)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=0x6f8a5a:s=1152x648:r=4:d=10", "-loop", "1", "-t", "10", "-i", str(BIRD), "-filter_complex",
                        "[1]scale=300:-2[b];[0][b]overlay=x='620+20*sin(t*2)':y=200:enable='between(t,5,8)'", "-pix_fmt", "yuv420p", str(clip)], check=True)
        k = self.state.known
        got = k.frames(clip)
        self.assertTrue(got)
        for _, frame, bird in got:
            rows, cols = np.nonzero(bird)
            self.assertTrue(cols.min() * 16 >= 540 and cols.max() * 16 <= 1000, (cols.min(), cols.max()))
        self.assertTrue(k.look({"id": 5, "clip_path": "clips/b.mp4"}))
        cells, where = k.looked(5)
        self.assertEqual((cells.shape[1], len(cells)), (256, len(where)))
        self.assertFalse(k.look({"id": 6, "clip_path": "clips/none.mp4"}))
        self.assertIsNone(k.looked(6))


if __name__ == "__main__":
    unittest.main()
