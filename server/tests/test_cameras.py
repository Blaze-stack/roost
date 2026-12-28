"""Several cameras, motion, and looking at the SD card."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_camera import Base  # noqa: E402 (also finds the server's modules)
from test_wake import Chip, until  # noqa: E402
from camera import CameraLink  # noqa: E402
from card import recorded_at  # noqa: E402
from recorder import Recorder  # noqa: E402

MP4 = b"\0\0\0\x18ftypmp42" + bytes(12) + b"\0\0\x10\x08mdat" + bytes(4096) + b"\0\0\0\x10moov" + bytes(8)


def stamp(t):
    return time.strftime("%Y-%m-%dT%H-%M-%SZ", time.gmtime(t))


class CamerasBase(Base):
    def setUp(self):
        super().setUp()
        self.pair()
        self.first = self.key

    def add(self, name="Back yard"):
        code, d = self.admin("/api/cameras", {"name": name})
        self.assertEqual(code, 200, d)
        self.state.units.all[d["id"]].link.setup({"auto_update": "no"})
        self.second = bytes.fromhex(self.state.units.all[d["id"]].link.saved["key"])
        return d["id"]

    def get(self, path):
        return json.loads(self.req(path)[1])


class TestCameras(CamerasBase):
    def test_each_has_its_own_key_settings_and_reports(self):
        uid = self.add()
        self.assertEqual(uid, "cam2")
        self.assertNotEqual(self.first, self.second)
        self.poll(battery=70)
        self.key = self.second
        self.poll(battery=20, light=True, controls=True)
        self.assertEqual(self.get("/api/status")["status"]["battery"], 70)
        second = self.get("/api/status?cam=cam2")
        self.assertEqual((second["status"]["battery"], second["status"]["light"], second["name"]), (20, True, "Back yard"))
        self.assertEqual([c["name"] for c in second["cameras"]], ["Bird Feeder", "Back yard"])
        self.admin("/api/settings?cam=cam2", {"pir": {"pirSensitivity": "high"}, "notifications": {"motion": False}})
        a, b = (self.get("/api/settings" + q)["settings"] for q in ("", "?cam=cam2"))
        self.assertEqual((a["pir"]["pirSensitivity"], b["pir"]["pirSensitivity"]), ("mid", "high"))
        self.assertEqual((a["notifications"]["motion"], b["notifications"]["motion"]), (False, False))
        self.assertIn("do", self.poll(battery=20, controls=True))  # the second one gets the setting ...
        self.key = self.first
        self.assertNotIn("do", self.poll(battery=70, controls=True))  # ... and only that one

    def test_card_files_hold_the_right_key(self):
        self.add()
        import io
        import zipfile
        for q, key in (("", self.first), ("?cam=cam2", self.second)):
            with zipfile.ZipFile(io.BytesIO(self.req("/api/camera/card.zip" + q)[1])) as z:
                self.assertIn("key=" + key.hex(), z.read("roost/roost.conf").decode())

    def test_recordings_say_which_camera(self):
        self.add()
        self.key = self.second
        self.assertEqual(self.call("clip", MP4)[0], 200)
        self.assertEqual([c["cam"] for c in self.get("/api/clips")["clips"]], ["cam2"])
        self.assertEqual(self.get("/api/birds/visits")["visits"][0]["camera"], "cam2")

    def test_survives_a_restart_rename_and_removal(self):
        self.add()
        self.assertEqual(self.admin("/api/cameras/cam2", {"name": "Pond"})[0], 200)
        self.assertEqual(self.admin("/api/cameras/main", {"name": "Window"})[0], 200)
        self.stop()
        self.start()
        self.assertEqual([c["name"] for c in self.get("/api/cameras")["cameras"]], ["Window", "Pond"])
        self.assertEqual(self.req("/api/cameras/main", "DELETE")[0], 400)
        self.assertEqual(self.req("/api/cameras/cam2", "DELETE")[0], 200)
        self.assertEqual(self.req("/api/status?cam=cam2")[0], 404)
        self.key = self.second
        self.assertEqual(self.call("poll")[0], 401)
        self.assertEqual(self.add("Third"), "cam3")  # ids are not used twice

    def test_a_request_without_cam_after_one_with_it(self):
        self.add()
        import http.client
        c = http.client.HTTPConnection("127.0.0.1", self.port)  # one connection, so one thread
        got = []
        for path in ("/api/status?cam=cam2", "/api/status", "/hls/~cam2/index.m3u8", "/api/status"):
            c.request("GET", path)
            r = c.getresponse()
            body = r.read()
            got.append(json.loads(body)["id"] if path.startswith("/api") else r.status)
        self.assertEqual(got, ["cam2", "main", 404, "main"])
        self.assertTrue(self.state.units.all["cam2"].live.watched())
        self.assertFalse(self.state.units.all["main"].live.watched())

    def test_the_chip_that_calls_wakes_its_own_camera(self):
        self.add()
        two = self.state.units.all["cam2"].link
        c = Chip(self.port, two.wake_token())
        self.assertEqual(c.hear()["method"], "AUTH_RESPONSE")
        self.assertTrue(until(two.wake.connected))
        self.assertFalse(self.state.units.all["main"].link.wake.connected())
        c.close()

    def test_bad_names(self):
        for name in ("", "  ", None):
            self.assertEqual(self.admin("/api/cameras", {"name": name})[0], 400)


class TestMotion(CamerasBase):
    def setUp(self):
        super().setUp()
        self.recorded = []
        p = mock.patch.object(Recorder, "start", lambda r, why, seconds, moved=0.0: self.recorded.append((why, seconds)) or True)
        p.start()
        self.addCleanup(p.stop)

    def events(self):
        return [e["event"] for e in self.get("/api/events")["events"]]

    def test_motion_while_awake_is_recorded_once_per_cooldown(self):
        self.poll(started=True, wake=1, moves=0)
        self.poll(moves=0)
        self.assertEqual(self.recorded, [])
        self.poll(moves=1)
        self.poll(moves=1)
        self.poll(moves=3)
        self.assertEqual(self.recorded, [("motion", 15)])
        self.assertEqual(self.events().count("motion"), 1)
        self.assertTrue(self.get("/api/status")["status"]["motion"])
        self.state.unit.moved -= 61
        self.poll(moves=3)
        self.assertFalse(self.get("/api/status")["status"]["motion"])
        self.poll(moves=4)
        self.assertEqual(len(self.recorded), 2)

    def test_switched_off(self):
        self.admin("/api/settings", {"pir": {"pirSensor": False}})
        self.poll(moves=0)
        self.poll(moves=1)
        self.assertEqual(self.recorded, [])

    def test_the_cameras_own_recording_is_preferred(self):
        self.poll(started=True, wake=0, card=True)
        self.assertEqual(self.recorded, [])  # the camera records by itself
        unit, now = self.state.unit, time.time()
        copy = self.state.keep_recording(unit, MP4, "motion", now)
        unit.recorder.made[copy] = now
        self.assertEqual(self.call("clip/" + stamp(now - 3) + ".mp4", MP4 + b"x")[0], 200)
        clips = self.get("/api/clips")["clips"]
        self.assertEqual([c["bytes"] for c in clips], [len(MP4) + 1])
        visits = self.get("/api/birds/visits")["visits"]
        self.assertEqual([v["clip_path"] for v in visits], ["clips/" + clips[0]["file"]])
        for expected in (0, 0, 0, 1):  # until nothing has come from the card for a while
            unit.moved = 0
            self.poll(started=True, wake=0, card=True)
            self.assertEqual(len(self.recorded), expected)
        unit.moved = 0
        self.poll(started=True, wake=0, card=False)
        self.assertEqual(len(self.recorded), 2)  # and always without a card

    def test_it_rests_after_a_recording(self):
        self.admin("/api/settings", {"pir": {"pirCooldown": "300s"}})
        link, unit = self.state.unit.link, self.state.unit
        wanted = link.saved["wanted"]
        self.assertEqual((wanted["coolDownSec"], wanted["sdRecordCooldownSec"], wanted["sdRecordCooldownEnable"]), (300, 300, 1))
        self.assertEqual(link.rests_until(), 0.0)
        self.poll(started=True, wake=0, card=False)
        self.assertEqual(len(self.recorded), 1)
        first = unit.moved
        self.assertEqual(link.rests_until(), first + 300)
        self.poll(started=True, wake=0, card=False)  # woken all the same: nothing is recorded, and it may sleep at once
        self.assertEqual((len(self.recorded), unit.moved), (1, first))
        self.assertGreater(time.time() - link.busy, 40)
        unit.moved -= 301
        self.poll(started=True, wake=0, card=False)
        self.assertEqual(len(self.recorded), 2)

    def test_a_rest_from_before_counts_for_the_card_as_well(self):
        link = self.state.unit.link
        link.saved = {**link.saved, "wanted": {"coolDownSec": 180, "coolDownEnable": 1}}
        link._save()
        self.assertEqual(CameraLink(self.state.unit.data).saved["wanted"]["sdRecordCooldownSec"], 180)

    def test_roost_records_when_the_camera_does_not(self):
        self.poll(started=True, wake=0, card=True)
        unit = self.state.unit
        self.poll(card=True, recording=False)
        self.assertEqual(self.recorded, [])  # it may still start
        unit.expecting -= 9
        self.poll(card=True, recording=False)
        self.poll(card=True, recording=False)
        self.assertEqual(self.recorded, [("motion", 15)])
        self.poll(started=True, wake=0, card=True)
        self.poll(card=True, recording=True)
        unit.moved = 0
        self.poll(card=True, recording=True, moves=1)
        self.poll(card=True, recording=False, moves=1)
        self.assertEqual(len(self.recorded), 1)  # it does it by itself, so leave it alone

    def test_a_recording_cut_short_replaces_nothing(self):
        self.poll(started=True, wake=0, card=True)
        unit, now = self.state.unit, time.time()
        copy = self.state.keep_recording(unit, MP4, "motion", now)
        unit.recorder.made[copy] = now
        self.assertEqual(self.call("clip/" + stamp(now - 3) + ".mp4", MP4[:-12])[0], 200)
        self.assertEqual([c["file"] for c in self.get("/api/clips")["clips"]], [copy])
        self.assertEqual(self.events().count("clip_damaged"), 1)

    def test_an_old_recording_gets_its_own_time(self):
        then = int(time.time()) - 86400
        self.call("clip/" + stamp(then) + ".mp4", MP4)
        c = self.get("/api/clips")["clips"][0]
        self.assertEqual((c["file"], c["mtime"]), (f"{then * 1000}.mp4", then))
        self.assertAlmostEqual(self.get("/api/birds/visits")["visits"][0]["ts"], then, delta=1)

    def test_times_in_names(self):
        self.assertEqual(recorded_at("2026-06-01T12-00-00-06-00.mp4"), recorded_at("2026-06-01T18-00-00Z.mp4"))
        self.assertEqual(recorded_at("2026-06-01T12-00-00+02-00.mp4"), recorded_at("2026-06-01T10-00-00Z.mp4"))
        for bad in ("1970-01-01T00-00-10Z.mp4", "2099-01-01T00-00-00Z.mp4", "bird.mp4", "2026-13-41T00-00-00Z.mp4"):
            self.assertIsNone(recorded_at(bad), bad)

    def test_video_moves_to_the_cameras_own_connection(self):
        self.state.live.update({"url": "rtsp://192.168.7.50/MainStream", "enabled": True})
        self.poll(ip="192.168.7.51", can_sleep=True)
        self.assertIn("rtsp", self.state.live.url())  # some other camera's address
        self.poll(ip="192.168.7.50", can_sleep=True)
        self.assertEqual(self.state.live.url(), "camera")


class TestCard(CamerasBase):
    def setUp(self):
        super().setUp()
        self.poll(card_mb=30000, card_free_mb=10000)

    def ask(self):
        got = self.poll().get("card", "").split(" ", 1)
        return got if len(got) == 2 else ("", "")

    def listing(self, text):
        self.assertEqual(self.admin("/api/card/refresh", {})[0], 200)
        uid, what = self.ask()
        self.assertEqual(what, "list")
        half = text.index("\n", len(text) // 2) + 1
        self.assertEqual(self.call(f"card/{uid}/0", text[:half].encode())[0], 200)
        self.assertEqual(self.call(f"card/{uid}/0", text[:half].encode())[0], 200)  # sent twice
        self.assertEqual(self.call(f"card/{uid}/1", (text[half:] + ".\n").encode())[0], 200)
        return self.get("/api/card")

    def test_list_and_fetch(self):
        t = int(time.time()) - 7200
        name, big = f"20260601/{stamp(t)}", os.urandom(5_000_000)
        d = self.listing(f"{len(big)} {name}.mp4\n900 {name}.thumbnail.jpg\n70 a/old.mp4\n5 ../../x.mp4\n5 a/notes.txt\n")
        self.assertEqual([(f["path"], f["size"], f["time"]) for f in d["files"]], [(name + ".mp4", len(big), t), ("a/old.mp4", 70, None)])
        self.assertEqual((d["files"][0]["thumb"], d["reading"], d["total"], d["used"]), (name + ".thumbnail.jpg", False, 30000, 20000))
        fetch = lambda p, **k: self.admin("/api/card/fetch", {"path": p, **k})
        self.assertEqual(fetch("../../x.mp4")[0], 404)
        self.assertFalse(fetch(name + ".thumbnail.jpg", small=True)[1]["ready"])
        self.assertFalse(fetch(name + ".mp4")[1]["ready"])
        got = 0
        while got < len(big):  # what somebody opened comes before the small pictures
            uid, what = self.ask()
            op, at, n, path = what.split(" ", 3)
            self.assertEqual((op, int(at), path), ("read", got, name + ".mp4"))
            self.assertEqual(self.call(f"card/{uid}/0", big[got:got + int(n)])[0], 200)
            got += int(n)
        self.assertTrue(fetch(name + ".mp4")[1]["ready"])
        code, body, _ = self.req("/api/card/file?path=" + name + ".mp4")
        self.assertEqual((code, body == big), (200, True))
        self.assertEqual(self.req("/api/card/file?path=" + name + ".mp4", Range="bytes=5-9")[1], big[5:10])
        uid, what = self.ask()
        self.assertTrue(what.endswith(".thumbnail.jpg"))
        self.call(f"card/{uid}/no", b"no such file")
        self.assertIn("not on the card", self.get("/api/card")["error"])
        self.assertEqual(self.ask(), ("", ""))
        saved = self.admin("/api/card/save", {"path": name + ".mp4"})[1]
        self.assertEqual(saved["file"], f"{t * 1000}.mp4")
        self.assertEqual(self.admin("/api/card/save", {"path": name + ".mp4"})[1]["file"], saved["file"])  # not twice
        self.assertEqual(self.get("/api/card")["files"][0]["clip"], saved["file"])

    def test_no_card_and_no_camera(self):
        self.admin("/api/card/refresh", {})
        self.call(f"card/{self.ask()[0]}/no", b"no card")
        self.assertIn("no SD card", self.get("/api/card")["error"])
        self.state.camera.seen = 1
        self.assertEqual(self.admin("/api/card/refresh", {})[0], 400)

    def test_a_silent_camera_does_not_block_it(self):
        self.admin("/api/card/refresh", {})
        self.assertTrue(self.state.camera.needed())
        self.state.unit.card.jobs[0]["until"] = 0
        self.assertFalse(self.state.camera.needed())
        self.assertFalse(self.get("/api/card")["reading"])


@unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
class TestRecorder(CamerasBase):
    def test_motion_is_recorded_while_live_video_is_not_shown(self):
        live, recorder = self.state.live, self.state.units.all["main"].recorder
        live.update({"url": "rtsp://192.168.7.5/x", "enabled": False})
        self.assertFalse(recorder.start("motion", 4))
        live.update({"url": "camera", "enabled": False})
        live.connect("viewer-1")
        self.assertFalse(live.wanted())
        self.assertTrue(recorder.start("motion", 4))
        self.assertTrue(until(live.wanted))
        recorder.cancel()
        self.assertTrue(until(lambda: not recorder.running))
        self.assertFalse(live.wanted())

    def test_records_live_video(self):
        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp) / "x.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=320x180:r=15", "-f", "lavfi", "-i", "sine=r=16000", "-t", "8", "-g", "15",
                            "-c:v", "libx264", "-c:a", "aac", "-f", "mp4", "-movflags", "delay_moov+default_base_moof+frag_keyframe", "-frag_duration", "400000", str(raw)], check=True)
            self.state.live.update({"url": "camera", "enabled": True})
            unit = self.state.units.all["main"]
            unit.live.stop()
            self.assertTrue(unit.recorder.start("motion", 4))
            with raw.open("rb") as fh:
                class Slow:  # as fast as a camera would
                    def read(self, n):
                        time.sleep(0.04)
                        return fh.read(n)
                self.assertTrue(until(unit.live.watched))
                unit.live.pieces.read(Slow())
            self.assertTrue(until(lambda: not unit.recorder.running, 20))
            clips = self.get("/api/clips")["clips"]
            self.assertEqual(len(clips), 1)
            out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type:format=duration", "-of", "json", str(Path(self.tmp.name) / "clips" / clips[0]["file"])],
                                 capture_output=True, check=True)
            info = json.loads(out.stdout)
            self.assertEqual(sorted(s["codec_type"] for s in info["streams"]), ["audio", "video"])
            self.assertGreater(float(info["format"]["duration"]), 3)
            self.assertFalse(unit.live.watched())


if __name__ == "__main__":
    unittest.main()
