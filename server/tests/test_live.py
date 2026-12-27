#!/usr/bin/env python3
"""Live video: camera address handling, reconnecting, and who may see what."""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import live
import server as srv
from live import LiveStream, clean_url, mask_url
from test_remote_access import RemoteCase

FFMPEG = shutil.which("ffmpeg")


def wait_for(check, seconds=25):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.1)
    return False


class UrlTests(unittest.TestCase):
    def test_accepts(self):
        for given, want in (("192.168.1.50", "rtsp://192.168.1.50/MainStream"), ("", ""),
                            (" cam.local:8554 ", "rtsp://cam.local:8554/MainStream"),
                            ("rtsp://192.168.1.50/SubStream", "rtsp://192.168.1.50/SubStream"),
                            ("rtsp://u:p@cam/ch0?x=1", "rtsp://u:p@cam/ch0?x=1")):
            self.assertEqual(clean_url(given), want)

    def test_rejects(self):
        for bad in (None, 5, "http://cam/", "file:///etc/passwd", "rtsp://", "rtsp://cam/a b", "rtsp://cam:99999/x",
                    "rtsp://ca\nm/", "rtsp://" + "a" * 600):
            with self.assertRaises(ValueError, msg=repr(bad)):
                clean_url(bad)

    def test_mask(self):
        self.assertEqual(mask_url("rtsp://u:s3cret@cam/x"), "rtsp://u:****@cam/x")
        self.assertEqual(mask_url("rtsp://cam:554/x"), "rtsp://cam:554/x")


class ApiTests(RemoteCase):
    cfg = {"admin_token": "from-the-config-file"}
    AUTH = {"Authorization": "Bearer from-the-config-file"}

    def test_admin_only_and_password_hidden(self):
        share = json.loads(self.req("/api/shares", "POST", {"name": "x", "role": "operator"}, **self.AUTH)[1])["share"]["token"]
        other = {"Authorization": "Bearer " + share}
        self.assertEqual(self.req("/api/live", "PUT", {"url": "rtsp://u:s3cret@cam/x", "enabled": False}, **self.AUTH)[0], 200)
        for method, body in (("GET", None), ("PUT", {"enabled": False})):
            self.assertEqual(self.req("/api/live", method, body)[0], 401)
            self.assertEqual(self.req("/api/live", method, body, **other)[0], 403)
        for path, who in (("/api/live", self.AUTH), ("/api/status", other)):
            self.assertNotIn(b"s3cret", self.req(path, **who)[1])
        self.assertEqual(self.req("/live.jpg", **other)[0], 404)
        self.assertEqual(self.req("/live.jpg")[0], 401)
        saved = Path(self.tmp.name) / "live.json"
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(saved.stat().st_mode), 0o600)

    def test_masked_address_keeps_the_password(self):
        self.req("/api/live", "PUT", {"url": "rtsp://u:s3cret@cam/x", "enabled": False}, **self.AUTH)
        self.req("/api/live", "PUT", {"url": "rtsp://u:****@cam/x", "enabled": False}, **self.AUTH)
        self.assertEqual(self.state.live.url(), "rtsp://u:s3cret@cam/x")

    def test_bad_requests(self):
        for body in ([], {"enabled": True}, {"url": "http://cam"}, {"enabled": "yes"}, {"x": 1}):
            self.assertEqual(self.req("/api/live", "PUT", body, **self.AUTH)[0], 400, body)


@unittest.skipUnless(FFMPEG, "needs ffmpeg")
class StreamTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.media = tempfile.TemporaryDirectory()
        cls.sample = Path(cls.media.name) / "s.mp4"
        subprocess.run([FFMPEG, "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=s=320x180:r=15", "-t", "60",
                        "-c:v", "libx264", "-g", "15", "-pix_fmt", "yuv420p", str(cls.sample)], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.media.cleanup()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        (Path(self.tmp.name) / "hls").mkdir()
        self.saved = live.RETRY_MIN, live.GIVE_UP_AFTER, live.STALE_AFTER
        live.RETRY_MIN = 0.3
        sample = self.sample

        class Fake(LiveStream):
            def _input(self, url):
                return ["-re", "-i", str(sample)] if "good" in url else ["-i", "/nonexistent"]

        self.live = Fake({}, Path(self.tmp.name))
        self.live.start()

    def tearDown(self):
        self.live.stop()
        live.RETRY_MIN, live.GIVE_UP_AFTER, live.STALE_AFTER = self.saved
        self.tmp.cleanup()

    def go_live(self):
        self.live.update({"url": "rtsp://good", "enabled": True})
        self.assertTrue(wait_for(lambda: self.live.state == "live"), self.live.info())

    def test_goes_live_and_turns_off(self):
        self.go_live()
        self.assertTrue(wait_for(self.live.still.is_file))
        self.assertTrue(self.live.still.read_bytes().startswith(b"\xff\xd8"))
        self.live.update({"enabled": False})
        self.assertTrue(wait_for(lambda: self.live.state == "off" and self.live.proc is None))
        self.assertEqual(list(self.live.dir.iterdir()), [])

    def test_reconnects_after_the_stream_dies(self):
        self.go_live()
        first = self.live.proc
        first.kill()
        self.assertTrue(wait_for(lambda: self.live.proc not in (None, first) and self.live.state == "live"))

    def test_restarts_a_frozen_stream(self):
        live.STALE_AFTER, live.GIVE_UP_AFTER = 4, 5
        self.go_live()
        first = self.live.proc
        first.send_signal(19)  # SIGSTOP: still running, but no more video
        self.assertTrue(wait_for(lambda: self.live.proc not in (None, first) and self.live.state == "live", 40))

    def test_bad_camera_reports_offline_then_recovers(self):
        self.live.update({"url": "rtsp://bad", "enabled": True})
        self.assertTrue(wait_for(lambda: self.live.state == "offline"))
        self.assertTrue(self.live.error)
        self.go_live()

    def test_fetches_the_video_when_the_camera_does_not_send_it(self):
        self.addCleanup(setattr, live, "DIRECT_AFTER", live.DIRECT_AFTER)
        live.DIRECT_AFTER = 0.5
        self.live._reach = lambda: "rtsp://good"
        self.live.update({"url": live.CAMERA, "enabled": True})
        self.live.viewers["me"] = time.monotonic()
        self.live.watched = lambda: bool(self.live.viewers)
        self.assertTrue(self.live.asked())
        self.assertTrue(wait_for(lambda: self.live.state == "live"), self.live.info())
        self.assertTrue(self.live.info()["direct"])
        self.assertFalse(self.live.asked())  # one viewer at a time is all the camera can do
        self.live.viewers.clear()
        self.assertTrue(wait_for(lambda: self.live.state == "idle"))
        self.assertFalse(self.live.info()["direct"])

    def test_pieces_for_the_page(self):
        self.go_live()
        p = self.live.pieces
        data, after = p.after("", -1, 5)
        self.assertEqual(data[4:8], b"ftyp")
        self.assertTrue(p.codecs.startswith("avc1."))
        more, following = p.after(p.stream, after, 5)
        self.assertEqual(more[4:8], b"moof")
        self.assertGreater(following, after)
        self.assertEqual(p.after("gone", after, 5)[0][4:8], b"ftyp")  # the video started over: from the top

    def test_nobody_is_kept_waiting_forever(self):
        self.assertEqual(self.live.pieces.after("", -1, 0.1), (b"", 0))

    def test_speech_is_never_late(self):
        self.assertFalse(self.live.say(b"x" * 100))
        self.live.cfg["camera_rtsp_url"], self.live.state = "camera", "live"
        self.live.say(b"a" * 30000)
        self.assertEqual(len(self.live.speech), live.TALK_ROOM)
        self.assertEqual([len(self.live.spoken()) for _ in range(4)], [8000, 8000, 8000, 0])

    def test_viewers(self):
        self.live.connect("one")
        self.live.connect("two")
        self.live.disconnect("one")
        self.assertTrue(self.live.watched())
        self.live.viewers["two"] -= live.VIEWER_SECONDS
        self.assertFalse(self.live.watched())

    def test_remembers_the_address(self):
        self.live.update({"url": "rtsp://good", "enabled": True})
        cfg = {}
        LiveStream(cfg, Path(self.tmp.name))
        self.assertEqual(cfg, {"camera_rtsp_url": "rtsp://good/MainStream", "enable_hls": True})


if __name__ == "__main__":
    unittest.main()
