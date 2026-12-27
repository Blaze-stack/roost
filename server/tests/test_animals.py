"""Animals that are no birds: learned from labels, and what happens when one comes."""
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_camera import Base  # noqa: E402 (also finds the server's modules)

try:
    import numpy as np
except ImportError:
    np = None


@unittest.skipIf(np is None, "NumPy is not installed")
class TestAnimals(Base):
    def setUp(self):
        super().setUp()
        self.db, self.a = self.state.db, self.state.animals
        rng = self.rng = np.random.default_rng(3)
        self.base, self.kinds = rng.random(1280) * 2, {k: rng.random(1280) for k in ("Squirrel", "Blue Jay", "House Finch")}

    def sight(self, kind):
        """The garden, which all have in common, the visitor, and chance."""
        return (self.base + self.kinds[kind] + 0.35 * self.rng.random(1280)).astype(np.float32)

    def visit(self, kind, species=None, verified=True, age=3600, **more):
        v = self.db.create_visit(camera="birdfeeder", ts=time.time() - age)
        if species:
            self.db.update_visit(v["id"], {"species": species, "verified": verified})
        self.a.keep(v["id"], self.sight(kind))
        return self.db.get(v["id"])

    def guess(self, kind, species="Blue Jay", confidence=0.4):
        got = self.a.recognize(self.sight(kind), {"species": species, "confidence": confidence, "detections": [], "status": "identified"})
        return got["species"]

    def test_it_knows_none_before_somebody_shows_it_one(self):
        self.visit("Squirrel")
        self.assertEqual(self.guess("Squirrel"), "Blue Jay")

    def test_it_learns_from_one_label(self):
        for _ in range(15):
            self.visit("Blue Jay", "Blue Jay")
            self.visit("House Finch", "House Finch")
        v = self.visit("Squirrel", "squirrel")
        self.assertEqual(v["species"], "Squirrel")
        self.assertEqual([self.guess("Squirrel") for _ in range(5)], ["Squirrel"] * 5)
        self.assertEqual([self.guess("Blue Jay", "Blue Jay") for _ in range(5)], ["Blue Jay"] * 5)
        self.assertEqual(self.guess("House Finch", None, None), "House Finch")
        self.assertEqual(self.guess("Squirrel", "Blue Jay", 0.95), "Blue Jay")  # the classifier is sure
        self.admin("/api/animals", {"learn": False})
        self.assertEqual(self.guess("Squirrel"), "Blue Jay")
        got = self.admin("/api/animals")[1]
        self.assertEqual((got["taught"], got["lately"]), ({"Squirrel": 1}, {"Squirrel": 1}))
        self.assertNotIn("Squirrel", [s["species"] for s in self.db.life_list()])  # that is for birds

    def test_it_learns_the_birds_of_the_garden(self):
        for _ in range(12):
            self.visit("Blue Jay", "Blue Jay")
            self.visit("House Finch", "Common Grackle")
        self.assertEqual(self.guess("House Finch", "Wild Turkey", 0.55), "Common Grackle")
        self.assertEqual(self.guess("House Finch", None, None), "Common Grackle")
        self.assertEqual(self.guess("House Finch", "Wild Turkey", 0.85), "Wild Turkey")  # the classifier is sure enough
        self.assertEqual(self.guess("Squirrel", "Wild Turkey", 0.55), "Wild Turkey")  # like nothing it knows
        self.visit("House Finch", "Rusty Blackbird", age=60)
        near = [self.guess("House Finch", "Wild Turkey", 0.55) for _ in range(12)]
        self.assertIn("Common Grackle", near)  # one odd label does not spoil it

    def test_it_learns_from_what_was_confirmed_before(self):
        clips = Path(self.tmp.name) / "clips"
        kinds = {}

        def add(kind, ts, **label):
            name = f"{kind.replace(' ', '')}-{ts}.mp4"
            (clips / name).write_bytes(b"x")
            v = self.db.create_visit(camera="birdfeeder", ts=float(ts), clip_path=f"clips/{name}")
            kinds[name] = kind
            if label:
                self.db.update_visit(v["id"], {**label, "verified": True})
            return v["id"]
        old = int(time.time()) - 30 * 86400
        for i in range(15):
            add("Blue Jay", old + i * 3600, species="Blue Jay")
            add("House Finch", old + i * 3600 + 900, species="Common Grackle")
        broken = add("broken", old, species="Blue Jay")
        nameless = add("House Finch", old + 86400 * 3)
        with mock.patch.object(self.state.birds, "looks_at_recordings", lambda: True), mock.patch("server.time.sleep"), \
                mock.patch.object(self.state.birds, "sight", lambda clip: None if kinds[clip.name] == "broken" else self.sight(kinds[clip.name])), \
                mock.patch.object(self.state.birds, "identify_recording", lambda clip, still, known: {"species": "Wild Turkey", "confidence": 0.5, "detections": [], "status": "identified", "backend": "roost", "sight": self.sight(kinds[clip.name])}):
            self.state.learn()
            self.assertEqual(self.a.to_study(), [])
            self.state.learn()
        v = self.db.get(nameless)
        self.assertEqual((v["species"], v["verified"], v["backend"]), ("Common Grackle", False, "roost"))
        self.assertNotIn(broken, [r for r in self.a.to_study()])
        self.assertEqual([e for e in self.state.events if e["event"] == "bird_seen"], [])  # no news
        got = self.admin("/api/animals")[1]["birds"]
        self.assertEqual((got["learned"], got["asked"], got["named"], got["right"]), (30, 30, got["right"], got["named"]))
        self.assertGreater(got["named"], 25)

    def test_the_alarm(self):
        self.assertEqual(self.admin("/api/animals", {"which": ["Dragon"]})[0], 400)
        self.admin("/api/animals", {"light": True, "siren": True, "which": ["Squirrel", "Rat"]})
        self.state.alerts.send = mock.Mock(return_value=0)
        pressed = []
        with mock.patch.object(type(self.state.unit.link), "press", lambda link, what: pressed.append(what) or True), mock.patch("animals.threading.Timer"):
            old = self.visit("Squirrel", "Squirrel", age=600)
            self.state.animal_seen(old)
            self.assertEqual(pressed, [])  # it has long gone
            self.state.animal_seen(self.visit("Squirrel", "Squirrel", age=20))
            self.assertEqual(pressed, ["light 1", "siren"])
            self.state.animal_seen(self.visit("Squirrel", "Squirrel", age=10))
            self.state.animal_seen(self.visit("Squirrel", "Cat", age=10))
            self.assertEqual(len(pressed), 2)
        self.assertEqual([c.args[0] for c in self.state.alerts.send.call_args_list], ["squirrel"] * 4)
        self.assertEqual([e.get("did") for e in self.state.events if e["event"] == "animal_seen"], ["", "light and alarm", "", ""])

    def test_a_real_picture_gives_a_sight(self):
        from bird_look import Looker, available
        if not available():
            self.skipTest("no classifier")
        look = Looker("America/Chicago")
        frames = look._decode(["-i", str(Path(__file__).parent / "data" / "chickadee.jpg"), "-frames:v", "1", "-vf", "scale=1152:648"])
        look._load()
        p, saw = look.net.look(np.stack([look._cut(frames[0], 200, 0, 848, 648)]))
        self.assertEqual((p.shape, saw.shape), ((1, 965), (1, 1280)))
        self.assertGreater(saw.std(), 0)


if __name__ == "__main__":
    unittest.main()
