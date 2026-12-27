"""Importing recordings from the SD card and from a computer."""
import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_camera import Base  # noqa: E402 (also finds the server's modules)
import json  # noqa: E402

OLD = "2026-03-05T08-09-10-06-00"


@unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
class TestImport(Base):
    def setUp(self):
        super().setUp()
        self.dir = Path(self.tmp.name)
        out = self.dir / "x.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=320x180:r=10", "-t", "2", "-pix_fmt", "yuv420p", str(out)], check=True)
        self.mp4 = out.read_bytes()
        self.looked = []
        self.state.queue_classify = self.looked.append

    def send(self, name, body, **q):
        status, out, _ = self.req("/api/import/file?name=" + quote(name) + "".join(f"&{k}={v}" for k, v in q.items()), "POST", body)
        return status, json.loads(out)

    def until(self, check, wait=15):
        end = time.time() + wait
        while time.time() < end and not check():
            time.sleep(0.05)
        return check()

    def test_from_a_computer(self):
        self.assertEqual(self.send(f"DCIM/20260305/{OLD}.mp4", self.mp4), (200, {"result": "added"}))
        visit = self.state.db.list_visits()[0]
        self.assertEqual(visit["source"], "import")
        self.assertEqual(int(visit["ts"]), 1772719750)
        self.assertEqual(self.looked, [visit["id"]])
        self.assertFalse([e for e in self.state.events if e["event"] in ("bird_visit", "clip")])  # a thousand of them must not flood the alerts
        self.assertEqual(self.send(f"{OLD}.mp4", self.mp4)[1], {"result": "known"})
        self.assertEqual(self.send("IMG_1.mp4", self.mp4, modified=1772800000123)[1], {"result": "added"})
        self.assertIn("nothing says", self.send("IMG_1.mp4", self.mp4)[1]["result"])
        self.assertIn("cut off", self.send("2026-03-06T08-09-10-06-00.mp4", self.mp4[:200])[1]["result"])
        self.assertIn("not a recording", self.send("2026-03-06T08-09-10-06-00.mp4", b"MZ" + b"\0" * 50)[1]["result"])
        self.assertEqual(self.send("notes.txt", b"hello")[0], 400)
        got = self.admin("/api/import")[1]
        self.assertEqual((got["done"], got["known"], len(got["failed"]), got["to_label"], got["running"]), (2, 1, 3, 2, False))
        self.assertFalse(list(self.dir.glob("import-*.part")))

    def test_labels_wait_for_a_person(self):
        self.state.classify_visit = type(self.state).classify_visit.__get__(self.state)
        self.state.birds.looks_at_recordings = lambda: True
        self.state.birds.identify_recording = lambda clip, still, known=None: {"species": "Blue Jay", "confidence": 0.99, "detections": [], "status": "identified", "backend": "roost"}
        self.admin("/api/birds/model", {"auto_verify_enabled": True, "auto_verify_threshold": 0.8})
        self.send(f"{OLD}.mp4", self.mp4)
        self.assertEqual(self.state.classify_visit(self.looked[0])["status"], "identified")
        queue = self.admin("/api/birds/review?queue=imported")[1]
        self.assertEqual((len(queue["visits"]), queue["counts"]["imported"]), (1, 1))
        self.admin(f"/api/birds/review/{self.looked[0]}/confirm", {})
        self.assertEqual(self.admin("/api/import")[1]["to_label"], 0)
        self.send("2026-03-06T08-09-10-06-00.mp4", self.mp4, check=0)
        self.assertEqual(self.state.classify_visit(self.looked[1])["status"], "verified")

    def test_from_the_card(self):
        self.pair()
        card, unit = self.state.unit.card, self.state.unit
        self.state.camera.called({"agent": "3.5", "battery": 80}, False)
        new, there, gone = f"20260305/{OLD}.mp4", "20260306/2026-03-06T08-00-00-06-00.mp4", "20260307/2026-03-07T08-00-00-06-00.mp4"
        card.files = {new: len(self.mp4), there: 10, gone: 10, new.replace(".mp4", ".thumbnail.jpg"): 5}
        (self.dir / "clips" / "1772805600000.mp4").write_bytes(b"0123456789")
        unit.status["battery"] = 10
        got = self.admin("/api/import/card", {})[1]
        self.assertEqual((got["left"], got["running"]), (2, True))
        self.assertTrue(self.until(lambda: "battery" in self.state.importer.note))
        self.assertFalse(card.jobs)  # nothing is asked of a tired camera
        unit.status["battery"] = 80
        self.assertTrue(self.until(lambda: card.jobs))
        card.dir.mkdir(exist_ok=True)
        card.cached(new).write_bytes(self.mp4)
        card.files.pop(gone)  # the camera says that it is not there
        self.assertTrue(self.until(lambda: self.state.importer.done == 1))
        self.assertEqual(len(list(card.dir.glob("*.mp4"))), 0)
        self.assertTrue(self.until(lambda: not self.state.importer.describe()["running"]))
        self.assertEqual([f["name"] for f in self.state.importer.failed], [gone.split("/")[1]])
        self.assertEqual(self.admin("/api/import/card", {"days": 7})[0], 400)

    def test_goes_on_after_a_restart(self):
        self.pair()
        self.state.unit.card.files = {f"a/{OLD}.mp4": 5}
        self.state.importer.start_card(self.state.unit, None, True)
        from importer import Importer
        again = Importer(self.state)
        self.assertEqual(again.describe()["left"], 1)
        self.state.importer.stop()
        self.assertEqual(Importer(self.state).describe()["left"], 0)


if __name__ == "__main__":
    unittest.main()
