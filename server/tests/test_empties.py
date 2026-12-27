"""Empty visits: filed out of the review queue, checked by samples, hidden, and their recordings deleted in time."""
import json
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_birds_full import Base, decode  # noqa: E402 (also finds the server's modules)
from birds_api import required_role  # noqa: E402
from db import VisitDB  # noqa: E402
import empties  # noqa: E402

DAY = 86400


class EmptiesBase(Base):
    def setUp(self):
        super().setUp()
        self.e = self.api.empties
        (self.data / "clips").mkdir()
        self.now = time.time()

    def visit(self, age=0.0, activity=0.0, no_bird=0.0, guess=0.1, species=None, clip=True, **more):
        ts = self.now - age
        name = f"clips/{int(ts * 1000)}.mp4"
        if clip:
            (self.data / name).write_bytes(b"x" * 100)
        v = self.db.create_visit(camera="feeder", ts=ts, clip_path=name if clip else None, snapshot_path=name.replace("clips", "snapshots").replace("mp4", "jpg") if clip else None)
        self.sql("UPDATE visits SET created = ? WHERE id = ?", ts, v["id"])
        if clip:
            self.db.set_identification(v["id"], species=species, confidence=guess, detections=[{"species": "Mallard", "confidence": guess}],
                                       status="identified" if species else "pending", backend="roost", activity=activity, no_bird=no_bird)
        return v["id"]

    def sql(self, text, *values):
        with self.db.lock, self.db._connect() as conn:
            conn.execute(text, values)

    def queue(self, name="review"):
        return [v["id"] for v in decode(self.call("GET", "/api/birds/review", {"queue": [name]}))["visits"]]

    def put(self, **settings):
        return self.call("PUT", "/api/birds/settings", body=settings)


class TestFiling(EmptiesBase):
    def test_only_sure_ones_are_filed(self):
        quiet = self.visit(1)
        sure = self.visit(2, activity=0.3, no_bird=0.95)
        nothing = self.visit(empties.NOTHING_AFTER + 60, clip=False)
        windy = self.visit(3, activity=0.3)
        idea = self.visit(4, guess=0.45)
        bird = self.visit(5, species="Blue Jay", guess=0.6)
        fresh = self.visit(6, clip=False)  # its recording may still arrive
        unseen = self.visit(7, activity=None, no_bird=None)
        self.e.tick(self.now)
        self.assertEqual(set(self.queue("filed")), {quiet, sure, nothing})
        self.assertEqual(set(self.queue()), {windy, idea, bird, fresh, unseen})
        counts = decode(self.call("GET", "/api/birds/review"))["counts"]
        self.assertEqual(counts, {"review": 5, "imported": 0, "filed": 3, "empty": 0, "labelled": 0})
        self.assertEqual(self.db.summary()["pending_review"], 5)

    def test_hidden_from_the_birds(self):
        self.visit(1)
        jay = self.visit(2, species="Blue Jay", guess=0.6)
        unsure = self.visit(3, activity=0.3)
        self.e.tick(self.now)
        g = decode(self.call("GET", "/api/birds/gallery", {"status": ["birds"]}))
        self.assertEqual([v["id"] for v in g["visits"]], [jay])
        self.assertEqual(g["counts"], {"birds": 1, "pending": 2, "empty": 1})
        self.assertEqual([v["id"] for v in decode(self.call("GET", "/api/birds/gallery", {"status": ["pending"]}))["visits"]], [jay, unsure])
        self.assertEqual(self.db.summary()["today"]["visits"], 2)

    def test_sent_back_is_not_filed_again(self):
        v = self.visit(1)
        self.e.tick(self.now)
        self.call("POST", f"/api/birds/review/{v}/reopen", body={})
        self.e.tick(self.now)
        self.assertEqual(self.queue(), [v])

    def test_a_better_recording_brings_it_back(self):
        v = self.visit(1)
        self.e.tick(self.now)
        self.db.set_identification(v, species="Blue Jay", confidence=0.9, detections=[], status="verified", backend="roost", activity=0.2, no_bird=0)
        self.assertEqual(self.queue("labelled"), [v])
        self.e.tick(self.now)
        self.assertEqual(self.queue("filed"), [])

    def test_switched_off(self):
        v, mine = self.visit(1), self.visit(2)
        self.call("POST", f"/api/birds/review/{mine}/empty", body={})
        self.e.tick(self.now)
        self.assertEqual(self.queue("filed"), [v])
        self.assertEqual(self.put(empty_auto_file=False)[0], 200)
        self.assertEqual((self.queue(), self.queue("empty")), ([v], [mine]))

    def test_some_come_back_the_next_day(self):
        midnight = self.db._day_start(0)
        for h in range(2, 20, 2):
            self.visit(self.now - (midnight - 3600 * h), activity=0.001 * h)
        self.e.tick(self.now)
        self.assertEqual((len(self.queue()), len(self.queue("filed"))), (2, 7))
        self.e.tick(self.now)
        self.assertEqual(len(self.queue()), 2)  # once a day
        self.assertEqual(self.put(empty_review_per_day=0)[0], 200)

    def test_person_and_all_at_once(self):
        a, b, c = self.visit(1), self.visit(2), self.visit(3, activity=0.3)
        self.e.tick(self.now)
        self.assertEqual(decode(self.call("POST", "/api/birds/review/bulk-empty", body={"ids": [a, b, c]}))["confirmed"], 2)
        got = decode(self.call("POST", f"/api/birds/review/{c}/empty", body={"person": True}))["visit"]
        self.assertEqual((got["species"], got["empty"], got["verified"]), ("Person", True, True))
        self.assertEqual(set(self.queue("empty")), {a, b, c})
        self.assertEqual(decode(self.call("GET", "/api/birds/species"))["observed"], [])
        self.assertIsNone(decode(self.call("POST", f"/api/birds/review/{c}/reopen", body={}))["visit"]["species"])


class TestDeleting(EmptiesBase):
    def clip(self, i):
        path = self.db.get(i)["clip_path"]
        return path and (self.data / path).exists()

    def test_only_old_empty_recordings_go(self):
        filed, marked, person, bird = (self.visit(20 * DAY + i) for i in range(4))
        windy, young = self.visit(20 * DAY + 9, activity=0.4), self.visit(10 * DAY)
        for i, json_body in ((marked, {}), (person, {"person": True})):
            self.call("POST", f"/api/birds/review/{i}/empty", body=json_body)
        self.call("POST", f"/api/birds/review/{bird}/confirm", body={"species": "Blue Jay"})
        files = {i: self.data / self.db.get(i)["clip_path"] for i in (filed, marked, person)}
        self.e.tick(self.now)
        self.assertEqual(self.e.clean(self.now)["removed"], 0)  # all of that was only just decided
        done = self.e.clean(self.now + DAY + 60)
        self.assertEqual((done["removed"], done["freed_bytes"]), (3, 300))
        for i, path in files.items():
            v = self.db.get(i)
            self.assertFalse(path.exists())
            self.assertEqual((v["clip_path"], v["clip_url"]), (None, None))
            self.assertTrue(v["clip_removed"] and v["snapshot_path"])  # the picture stays
        self.assertTrue(all(self.clip(i) for i in (bird, windy, young)))
        self.assertEqual(self.e.stats()["clips_deleted"], 3)

    def test_never(self):
        self.visit(400 * DAY)
        self.put(empty_clip_days=0)
        self.e.tick(self.now)
        self.assertEqual(self.e.clean(self.now + 5 * DAY)["removed"], 0)

    def test_not_too_many_at_once_and_no_odd_paths(self):
        ids = [self.visit(20 * DAY + i) for i in range(4)]
        self.e.tick(self.now)
        self.sql("UPDATE visits SET clip_path = '../secret.mp4' WHERE id = ?", ids[3])
        old, empties.MAX_PER_DAY = empties.MAX_PER_DAY, 3
        try:
            self.assertEqual(self.e.clean(self.now + 2 * DAY)["removed"], 2)
            self.assertEqual(self.e.clean(self.now + 2 * DAY + 60)["removed"], 0)  # the odd one is still in the way of the last
            self.sql("UPDATE visits SET clip_path = NULL WHERE id = ?", ids[3])
            self.assertEqual(self.e.clean(self.now + 2 * DAY + 60)["removed"], 1)
        finally:
            empties.MAX_PER_DAY = old


class TestSettings(EmptiesBase):
    def test_defaults_and_saving(self):
        got = {s["key"]: s["value"] for s in decode(self.call("GET", "/api/birds/settings"))["settings"]}
        self.assertEqual((got["empty_clip_days"], got["empty_auto_file"], got["empty_review_per_day"], got["quiet_activity"]), (14, True, 2, 0.025))
        self.assertEqual(self.put(empty_clip_days=30, auto_verify_enabled=True, auto_verify_threshold=0.8)[0], 200)
        again = empties.Empties(self.db, self.data)
        self.assertEqual(again.values["empty_clip_days"], 30)
        self.assertTrue(self.api.model_info()["auto_verify_enabled"])
        self.put(empty_clip_days=None)
        self.assertEqual(json.loads((self.data / "birds_settings.json").read_text()), {})

    def test_wrong_values_change_nothing(self):
        for bad in ({"empty_clip_days": 1.5}, {"empty_clip_days": -1}, {"empty_clip_days": True}, {"empty_auto_file": 1}, {"bird_sort": "x"},
                    {"nope": 1}, {"quiet_activity": 2}, {"empty_clip_days": 3, "auto_verify_threshold": 0.1}, {"confidence_threshold": 0.6, "empty_clip_days": "7"}):
            self.assertEqual(self.put(**bad)[0], 400, bad)
        self.assertEqual(self.e.values["empty_clip_days"], 14)
        self.assertEqual(self.api.model_info()["confidence_threshold"], 0.5)

    def test_only_the_owner(self):
        self.assertEqual(required_role("PUT", "/api/birds/settings"), "admin")
        self.assertEqual(required_role("GET", "/api/birds/settings"), "viewer")

    def test_a_database_from_before(self):
        self.db.close()
        path = self.data / "old.sqlite3"
        import sqlite3
        con = sqlite3.connect(path)
        con.execute("""CREATE TABLE visits (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, camera TEXT NOT NULL DEFAULT '', snapshot_path TEXT, clip_path TEXT,
                       species TEXT, confidence REAL, detections TEXT NOT NULL DEFAULT '[]', verified INTEGER NOT NULL DEFAULT 0, empty INTEGER NOT NULL DEFAULT 0,
                       status TEXT NOT NULL DEFAULT 'pending', notes TEXT NOT NULL DEFAULT '', source TEXT NOT NULL DEFAULT '', backend TEXT NOT NULL DEFAULT '',
                       created REAL NOT NULL, updated REAL NOT NULL)""")
        con.execute("INSERT INTO visits (ts, created, updated) VALUES (1, 1, 1)")
        con.commit()
        con.close()
        for _ in range(2):
            db = VisitDB(path, "UTC")
            self.assertIsNone(db.get(1)["triage"])
            db.close()


if __name__ == "__main__":
    unittest.main()
