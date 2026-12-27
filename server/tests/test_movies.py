"""The recap of a day and the timelapse."""
import json
import shutil
import subprocess
import sys
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_camera import Base  # noqa: E402 (also finds the server's modules)

JAY, WREN, JUNCO = "Blue Jay", "Carolina Wren", "Dark-eyed Junco"


@unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
class TestMovies(Base):
    def setUp(self):
        super().setUp()
        self.dir, self.m, self.db = Path(self.tmp.name), self.state.movies, self.state.db
        self.clip = self.dir / "x.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=640x360:r=10", "-f", "lavfi", "-i", "sine", "-t", "6", "-pix_fmt", "yuv420p", str(self.clip)], check=True)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(self.clip), "-frames:v", "1", str(self.dir / "x.jpg")], check=True)
        self.noon = datetime.now(self.db.tz).replace(hour=12, minute=0, second=0, microsecond=0)

    def visit(self, minutes, species, shot=0.5, sound=True, days=0, **more):
        ts = (self.noon - timedelta(days=days)).timestamp() + minutes * 60
        name = str(int(ts * 1000))
        if sound:
            shutil.copy(self.clip, self.dir / "clips" / f"{name}.mp4")
        else:
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(self.clip), "-an", "-t", "2", "-c:v", "copy", str(self.dir / "clips" / f"{name}.mp4")], check=True)
        shutil.copy(self.dir / "x.jpg", self.dir / "snapshots" / f"{name}.jpg")
        v = self.db.create_visit(camera="birdfeeder", ts=ts, clip_path=f"clips/{name}.mp4", snapshot_path=f"snapshots/{name}.jpg")
        return self.db.set_identification(v["id"], species=species, confidence=0.9, detections=[], status="identified", backend="roost", shot=shot, **more)["id"]

    def length(self, path):
        out = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,width,height", "-of", "json", str(path)], capture_output=True).stdout)
        return float(out["format"]["duration"]), sorted(s["codec_type"] for s in out["streams"])

    def test_which_moments(self):
        day = self.noon.date()
        jays = [self.visit(i * 10, JAY, 0.9 - i / 10) for i in range(4)]
        wren, quick = self.visit(100, WREN, 0.1), self.visit(1, JAY, 0.89)
        both = self.visit(-60, JUNCO, 0.2, also=[{"species": WREN, "confidence": 0.8}])
        self.visit(0, JAY, 1.0, days=1)
        got = [v["id"] for v in self.m.pick(day, 4)]
        self.assertEqual(got, [both, jays[0], jays[1], jays[2]])  # the wren is in there with the junco; the second jay came right after the first
        self.assertNotIn(quick, got)
        self.db.update_visit(wren, {"favorite": True})
        self.assertIn(wren, [v["id"] for v in self.m.pick(day, 3)])

    def test_recap(self):
        day = self.noon.date()
        self.assertEqual(self.admin("/api/recap", {"date": day.isoformat()})[0], 400)
        self.visit(0, JAY)
        self.visit(20, "Harris's Sparrow: 100% %{x}", sound=False, count=2)
        self.visit(40, WREN)
        self.assertEqual(self.admin("/api/recap?date=" + day.isoformat())[1]["possible"], True)
        self.state.empties.values["recap_hour"] = "0"
        self.assertTrue(self.m.tick())
        self.assertFalse(self.m.tick())  # once
        got = self.admin("/api/recap?date=" + day.isoformat())[1]
        self.assertTrue(got["ready"])
        self.assertEqual(self.req(got["url"])[0], 200)
        self.assertEqual(self.req(got["poster"])[1][:2], b"\xff\xd8")
        length, streams = self.length(self.m.recap_file(day))
        self.assertEqual(streams, ["audio", "video"])
        self.assertAlmostEqual(length, 2.5 + 4 + 2 + 4, delta=0.6)
        self.assertEqual([p.name for p in self.m.recaps.glob(".*")], [])
        self.assertIn("recap", [e["event"] for e in self.state.events])

    def test_timelapse(self):
        for d in range(4):
            self.visit(5, JAY, days=d)
            empty = self.visit(20, None, days=d)
            self.db.update_visit(empty, {"empty": True})
        found = self.m.frames(time.time() - 10 * 86400, time.time() + 86400, "hour", 12)
        self.assertEqual(len(found), 4)
        self.assertTrue(all(datetime.fromtimestamp(ts, self.db.tz).minute == 20 for ts, _ in found))  # the ones without a bird
        self.m.make_lapse("week", 9, "day", 12)
        self.assertGreater(self.length(self.m.lapses / "week.mp4")[0], 0.5)
        self.assertEqual({t["id"]: "url" in t for t in self.admin("/api/timelapse")[1]["timelapses"]}, {"day": False, "week": True, "month": False, "year": False})
        self.assertEqual(self.admin("/api/timelapse", {"id": "../x"})[0], 400)
        self.assertEqual(self.req("/media/timelapses/.week")[0], 404)


if __name__ == "__main__":
    unittest.main()
