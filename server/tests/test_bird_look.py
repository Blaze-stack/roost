"""The classifier that comes with Roost: names a real photo, also when the bird is a small part of a recording."""
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from test_camera import Base  # noqa: E402 (also finds the server's modules)
import bird_look  # noqa: E402

PHOTO = HERE / "data" / "chickadee.jpg"
TWINS = ("Black-capped Chickadee", "Carolina Chickadee")  # hard to tell apart in a small, compressed picture


def garden(out: Path, bird: bool) -> None:
    """Ten seconds of a still garden. The bird sits in it from the third to the seventh second."""
    scene = "gradients=s=1920x1080:c0=0x3b5a2a:c1=0x9fb07a:c2=0x6c5a40:n=3:speed=0.00001:seed=3:r=15"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", scene, "-loop", "1", "-i", str(PHOTO), "-filter_complex",
                    f"[1]scale=380:-2[b];[0][b]overlay=x=1200:y=560:enable='between(t,3,{7 if bird else 0})'", "-t", "10", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "34",
                    "-pix_fmt", "yuv420p", str(out)], check=True)


@unittest.skipUnless(bird_look.available() and shutil.which("ffmpeg"), "needs numpy and ffmpeg")
class TestLook(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.look = bird_look.Looker("America/Chicago")
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls.tmp.name)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_photo(self):
        best = self.look.picture(PHOTO.read_bytes())[0]
        self.assertEqual(best["species"], "Black-capped Chickadee")
        self.assertGreater(best["confidence"], 0.4)

    def test_small_bird_in_a_recording(self):
        garden(self.dir / "a.mp4", True)
        still = self.dir / "a.jpg"
        guesses, seen = self.look.study(self.dir / "a.mp4", still)
        best = guesses[0]
        self.assertGreater(seen["activity"], 0.025)  # more than the quiet clip threshold
        self.assertIn(best["species"], TWINS)
        self.assertGreater(best["confidence"], 0.5)
        self.assertIn(self.look.picture(still.read_bytes())[0]["species"], TWINS)  # the bird is in the picture

    def test_nobody_there(self):
        garden(self.dir / "b.mp4", False)
        guesses, seen = self.look.study(self.dir / "b.mp4")
        self.assertTrue(all(g["confidence"] < 0.5 for g in guesses))
        self.assertLess(seen["activity"], 0.025)

    def test_rubbish(self):
        (self.dir / "c.mp4").write_bytes(b"\0\0\0\x18ftypmp42" + b"\0" * 5000)
        self.assertEqual(self.look.recording(self.dir / "c.mp4", self.dir / "c.jpg"), [])
        self.assertEqual(self.look.picture(b"no picture"), [])


@unittest.skipUnless(bird_look.available() and shutil.which("ffmpeg"), "needs numpy and ffmpeg")
class TestVisit(Base):
    def test_a_recording_becomes_a_named_visit_with_a_picture(self):
        self.state.cfg["bird_backend"] = "auto"
        self.pair()
        clip = Path(self.tmp.name) / "x.mp4"
        garden(clip, True)
        self.assertEqual(self.call("clip", clip.read_bytes())[0], 200)
        end = time.time() + 60
        while time.time() < end and not (v := self.admin("/api/birds/visits")[1]["visits"][0]).get("species"):
            time.sleep(0.2)
        self.assertIn(v["species"], TWINS)
        self.assertEqual((v["status"], v["backend"]), ("identified", "roost"))
        self.assertEqual(self.req("/media/" + v["snapshot_path"])[1][:2], b"\xff\xd8")


if __name__ == "__main__":
    unittest.main()
