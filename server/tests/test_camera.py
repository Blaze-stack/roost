import hashlib
import hmac
import http.client
import io
import json
import re
import secrets
import struct
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import server  # noqa: E402
from camera import AGENT, Relay, check_firmware  # noqa: E402

URL = "https://roost.example.com"


def firmware(**change) -> bytes:
    def pack():
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            z.writestr("x/FW.md5", "")
            z.writestr("x/system.bin", secrets.token_bytes(600_000))
        return b.getvalue()
    a, b = pack(), pack()
    head = bytearray(200)
    head[0x40:0x48] = b"1.19.900"
    struct.pack_into("<III", head, 0x80, len(a), len(b), change.get("magic", 0x11AB6689))
    head[0xA4], head[0xA5:0xA9] = change.get("force", 0), change.get("type", b"IN6G")
    return bytes(head) + a + b


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.start()

    def start(self, **cfg):
        conf = server.load_config()
        conf.update(data_dir=self.tmp.name, http_host="127.0.0.1", http_port=0, bird_backend="pending", **cfg)
        self.httpd, self.state = server.make_server(conf)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.state.live.stop()

    def tearDown(self):
        self.stop()
        self.tmp.cleanup()

    def req(self, path, method="GET", body=None, **headers):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=180)
        c.request(method, path, body, {k.replace("_", "-"): v for k, v in headers.items()})
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, data, r.headers

    def admin(self, path, data=None, raw=None, **headers):
        body = raw if raw is not None else None if data is None else json.dumps(data)
        code, out, _ = self.req(path, "GET" if body is None else "POST", body, **headers)
        return code, json.loads(out)

    def pair(self, **more):
        code, d = self.admin("/api/camera/setup", {"home": "192.168.7.20", "url": URL, "auto_update": "no", **more})
        self.assertEqual(code, 200, d)
        self.key = bytes.fromhex(json.loads((Path(self.tmp.name) / "camera.json").read_text())["key"])
        return d

    def sign(self, *parts):
        return hmac.new(self.key, "\n".join(map(str, parts)).encode(), hashlib.sha256).hexdigest()

    def call(self, what, body=b"{}", skew=0, nonce=None, headers=None):
        """What the camera does. Returns (status, body, the answer was signed)."""
        path, nonce = "/api/camera/" + what, nonce or secrets.token_hex(16)
        stamp, digest = int(time.time()) + skew, hashlib.sha256(body).hexdigest()
        h = {"X-Roost-Time": str(stamp), "X-Roost-Nonce": nonce, "X-Roost-Body": digest,
             "X-Roost-Sign": self.sign("request", path, stamp, nonce, digest), **(headers or {})}
        code, out, got = self.req(path, "POST", body, **h)
        return code, out, got.get("X-Roost-Sign") == self.sign("answer", nonce, code, hashlib.sha256(out).hexdigest())

    def poll(self, **info):
        code, out, signed = self.call("poll", json.dumps({"agent": "2.0", "build": "aaaaaaaaaaaa", "card": True, **info}).encode())
        self.assertEqual((code, signed), (200, True))
        return dict(line.split("=", 1) for line in out.decode().splitlines())


class TestSetup(Base):
    def test_card_files(self):
        self.pair(install="no", live_quality="high")
        code, body, head = self.req("/api/camera/card.zip")
        self.assertEqual(code, 200)
        self.assertIn("attachment", head["Content-Disposition"])
        with zipfile.ZipFile(io.BytesIO(body)) as z:
            names = set(z.namelist())
            conf = z.read("roost/roost.conf").decode()
            for n in names:
                if n.endswith(".sh"):
                    self.assertNotIn(b"\r", z.read(n))
        self.assertLessEqual({"debug.sh", "hardware_test.conf", "roost/roost-agent", "roost/start.sh", "roost/app.sh"}, names)
        got = dict(re.findall(r"(?m)^(\w+)=(.*)\r$", conf))
        self.assertEqual((got["server"], got["port"], got["url"], got["key"], got["install"], got["live_quality"]),
                         ("192.168.7.20", "8787", URL, self.key.hex(), "no", "high"))

    def test_nothing_before_pairing(self):
        self.assertEqual(self.req("/api/camera/card.zip")[0], 400)
        self.key = b"\0" * 32
        self.assertEqual(self.call("poll")[0], 401)

    def test_refuses_bad_settings(self):
        for d in ({}, {"home": "", "url": ""}, {"home": "roost.local"}, {"home": "1.2.3.999"}, {"url": "http://a.example.com"},
                  {"url": "https://a.example.com/x"}, {"url": "https://a b.example.com"}, {"url": URL, "key": "00"},
                  {"url": URL, "install": "remove"}, {"url": URL + "\nkey=1"}, []):
            self.assertEqual(self.admin("/api/camera/setup", d)[0], 400, d)

    def test_key_is_private_and_survives_a_restart(self):
        self.pair()
        first = self.key
        self.pair()
        self.assertEqual(self.key, first)
        self.assertNotIn(first.hex(), json.dumps(self.admin("/api/camera")[1]))
        path = Path(self.tmp.name) / "camera.json"
        if sys.platform != "win32":
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.stop()
        self.start()
        self.poll()
        self.pair(new_key=True)
        self.assertNotEqual(self.key, first)

    def test_only_admins(self):
        self.pair()
        self.stop()
        self.start(admin_token="t0ken")
        auth = {"Authorization": "Bearer t0ken"}
        share = self.admin("/api/shares", {"name": "x", "role": "operator"}, **auth)[1]["share"]["token"]
        for path, body in (("/api/camera", None), ("/api/camera/card.zip", None), ("/api/camera/setup", "{}"),
                           ("/api/camera/restart", "{}"), ("/api/camera/update", "{}"), ("/api/camera/firmware", "x")):
            method = "GET" if body is None else "POST"
            self.assertEqual(self.req(path, method, body)[0], 401, path)
            self.assertEqual(self.req(path, method, body, Authorization="Bearer " + share)[0], 403, path)
        self.assertEqual(self.req("/api/camera", **auth)[0], 200)
        self.poll()  # the camera's key is enough for the camera


class TestCalls(Base):
    def setUp(self):
        super().setUp()
        self.pair()

    def test_replay_change_and_wrong_key(self):
        nonce = secrets.token_hex(16)
        self.assertEqual(self.call("poll", nonce=nonce)[0], 200)
        self.assertEqual(self.call("poll", nonce=nonce)[0], 401)
        self.assertEqual(self.call("poll", headers={"X-Roost-Time": str(int(time.time()) + 1)})[0], 401)
        self.assertEqual(self.call("poll", headers={"X-Roost-Body": "0" * 64})[0], 401)
        self.assertEqual(self.call("poll", headers={"X-Roost-Sign": "é" * 32})[0], 401)
        self.key = bytes(32)
        code, _, signed = self.call("poll")
        self.assertEqual((code, signed), (401, False))

    def test_wrong_clock_gets_the_time_signed(self):
        code, body, signed = self.call("poll", skew=-50000)
        self.assertEqual((code, signed), (409, True))
        self.assertAlmostEqual(int(body.decode().strip()[5:]), time.time(), delta=5)

    def test_tunnel_follows_remote_access(self):
        cf = {"Cf-Ray": "1", "Cf-Connecting-Ip": "203.0.113.5"}
        self.assertEqual(self.call("poll", headers=cf)[0], 403)
        self.admin("/api/remote", {"enabled": True, "url": URL, "password": "a long password"})
        self.assertEqual(self.call("poll", b'{"agent":"2.0"}', headers=cf)[0], 200)
        self.assertEqual(self.admin("/api/camera", Authorization="Bearer a long password")[1]["via"], "tunnel")

    def test_status_and_events(self):
        self.assertFalse(self.admin("/api/camera")[1]["online"])
        self.poll(started=True, wake=0, rssi=-61, ip="192.168.7.50")
        for _ in range(5):
            self.poll()
        st = self.admin("/api/status")[1]["status"]
        self.assertTrue(st["online"])
        self.assertEqual(st["rssi"], -61)
        kinds = [e["event"] for e in self.admin("/api/events")[1]["events"]]
        self.assertEqual(kinds.count("pir_wake"), 1)
        self.assertLessEqual(len(kinds), 2)

    def test_card_with_a_wifi(self):
        import io
        import zipfile
        body = json.dumps({"wifi_name": "Bird=Netz ü", "wifi_password": "p#ss; wort"}).encode()
        status, out, _ = self.req("/api/camera/card.zip", "POST", body)
        self.assertEqual(status, 200)
        conf = zipfile.ZipFile(io.BytesIO(out)).read("roost/roost.conf").decode()
        self.assertIn("wifi_name=" + "Bird=Netz ü".encode().hex() + "\r\n", conf)
        self.assertIn("wifi_password=" + b"p#ss; wort".hex() + "\r\n", conf)
        self.assertNotIn(b"p#ss; wort".hex(), json.dumps(self.state.camera.saved))  # it is not kept
        self.assertIn(b"wifi_name=\r\n", zipfile.ZipFile(io.BytesIO(self.req("/api/camera/card.zip")[1])).read("roost/roost.conf"))
        for bad in ({"wifi_name": "x" * 33}, {"wifi_name": "x", "wifi_password": "short"}, {"wifi_name": "a\nb"}):
            self.assertEqual(self.req("/api/camera/card.zip", "POST", json.dumps(bad).encode())[0], 400)

    def test_clips(self):
        clip = b"\0\0\0\x18ftypisom" + bytes(12) + b"\0\0\3\xe8mdat" + b"x" * 992 + b"\0\0\0\x10moov" + bytes(8)
        self.assertEqual(self.call("clip", clip)[0], 200)
        self.assertEqual(self.call("clip", b"not a movie at all")[0], 400)
        files = list((Path(self.tmp.name) / "clips").glob("*.mp4"))
        self.assertEqual([f.read_bytes() for f in files], [clip])
        self.call("poll", json.dumps({"agent": "3.5", "wake": 0, "started": True}).encode())
        self.state.camera.busy = self.state.camera.roused = time.time() - 9
        self.assertEqual(self.call(time.strftime("clip/%Y-%m-%dT%H-%M-%S+00-00.mp4", time.gmtime(time.time() - 9)), clip + b"\0")[0], 200)
        self.assertGreater(time.time() - self.state.camera.busy, 35)  # it can sleep soon

    def test_odd_reports_do_no_harm(self):
        for body in (b"", b"[]", b"\xff", b"nope"):
            self.assertEqual(self.call("poll", body)[0], 400)
        self.poll(rssi="<b>", uptime=True, agent="x" * 5000, extra={"a": 1})
        info = self.admin("/api/camera")[1]["info"]
        self.assertNotIn("rssi", info)
        self.assertNotIn("extra", info)
        self.assertEqual(len(info["agent"]), 120)

    def test_restart_is_sent_once(self):
        self.assertEqual(self.admin("/api/camera/restart", {})[0], 400)  # not connected yet
        self.poll()
        self.assertEqual(self.admin("/api/camera/restart", {})[0], 200)
        self.assertEqual(self.poll().get("command"), "restart")
        self.assertNotIn("command", self.poll())


class TestUpdates(Base):
    def test_by_itself(self):
        self.pair(auto_update="yes")
        uid = self.poll()["update"].split(":")[0]
        self.assertTrue(self.poll(update=f"{uid} downloading")["update"].startswith(uid))
        self.assertNotIn("update", self.poll(update=f"{uid} failed: the new version could not reach Roost"))
        self.assertNotIn("update", self.poll())  # this one is not forced on it again
        self.state.camera.remember(refused="")
        self.assertIn("update", self.poll())
        self.assertNotIn("update", self.poll(build=self.state.camera.agent_build, update="x finished") if self.state.camera._end_update("finished") is None else {})
        self.assertNotIn("update", self.poll(build=self.state.camera.agent_build))

    def setUp(self):
        super().setUp()
        self.pair()
        self.poll()

    def fetch(self, order):
        uid, _, size, sha = order.split(":")
        got = b""
        while len(got) < int(size):
            code, part, signed = self.call("part", f"{uid} {len(got)} 131072".encode())
            self.assertEqual((code, signed), (200, True))
            got += part
        self.assertEqual(hashlib.sha256(got).hexdigest(), sha)
        return uid, got

    def test_agent(self):
        self.assertTrue(self.admin("/api/camera")[1]["new_version"])
        self.assertNotIn("update", self.poll())
        self.assertEqual(self.admin("/api/camera/update", {})[0], 200)
        self.assertEqual(self.admin("/api/camera/update", {})[0], 400)
        uid, got = self.fetch(self.poll()["update"])
        self.assertEqual(got, AGENT.read_bytes())
        build = hashlib.sha256(got).hexdigest()[:12]
        self.assertNotIn("update", self.poll(update=uid + " finished", build=build))
        d = self.admin("/api/camera")[1]
        self.assertEqual((d["update"], d["last_update"]["result"], d["new_version"]), (None, "finished", False))
        self.assertEqual(self.admin("/api/camera/update", {})[0], 400)

    def test_failure_and_cancel(self):
        self.admin("/api/camera/update", {})
        uid = self.poll()["update"].split(":")[0]
        self.poll(update=uid + " failed: no room to save it")
        self.assertIn("no room", self.admin("/api/camera")[1]["last_update"]["result"])
        self.admin("/api/camera/update", {})
        self.assertEqual(self.admin("/api/camera/cancel", {})[0], 200)
        self.assertNotIn("update", self.poll())
        self.assertEqual(self.call("part", f"{uid} 0 10".encode())[0], 404)

    def test_firmware(self):
        fw = firmware()
        self.poll(card=False)
        with self.assertRaisesRegex(ValueError, "SD card"):
            self.state.camera.update_firmware(fw)
        self.poll()
        self.state.camera.update_firmware(fw)
        uid, got = self.fetch(self.poll()["update"])
        self.assertEqual(got, fw)
        self.poll(update=uid + " installing")
        self.assertNotIn("update", self.poll())
        self.assertEqual(self.admin("/api/camera/cancel", {})[0], 400)
        self.state.camera.update["installing"] -= 3600
        self.assertIn("has not come back", self.admin("/api/camera")[1]["last_update"]["result"])
        self.assertFalse(self.state.camera.fw_path.exists())

    def test_firmware_checks(self):
        self.assertEqual(check_firmware(firmware()), "1.19.900")
        good = firmware()
        for bad, why in ((b"x" * 2_000_000, "not a camera firmware"), (good[:-1], "damaged"), (firmware(type=b"XXXX"), "different camera"),
                         (firmware(force=1), "every part"), (firmware(magic=1), "not a camera firmware"), (b"", "not a camera firmware")):
            with self.assertRaisesRegex(ValueError, why):
                check_firmware(bad)


class TestControls(Base):
    def setUp(self):
        super().setUp()
        self.pair()

    def order(self, **info):
        return self.poll(**{"controls": True, "agent": "2.1", **info}).get("do", "")

    def press(self, command, value=None):
        return self.admin("/api/ha/command", {"command": command, "value": value})[1]

    def status(self):
        return self.admin("/api/status")[1]["status"]

    def test_buttons_need_a_camera_that_can(self):
        self.assertFalse(self.press("white_light", True)["applied_to_camera"])
        self.poll()  # connected, but an older version
        self.assertFalse(self.press("audible_alarm")["applied_to_camera"])
        self.assertFalse(self.status()["controls"])
        self.assertEqual(self.order(), "")  # and nothing goes off later
        self.assertTrue(self.status()["controls"])

    def test_light(self):
        self.order()
        self.assertTrue(self.press("white_light", True)["applied_to_camera"])
        self.assertTrue(self.status()["light"])
        uid, what = self.order().split(" ", 1)
        self.assertEqual(what, "light 1")
        self.assertEqual(self.order(), f"{uid} light 1")  # repeated until the camera has answered
        self.assertEqual(self.order(done=f"{uid} ok", light=True), "")
        self.assertTrue(self.status()["light"])
        self.assertEqual(self.admin("/api/settings")[1]["settings"]["image"]["whiteLight"], 1)
        self.order(light=False)  # it went off by itself
        self.assertFalse(self.status()["light"])
        self.press("white_light", True), self.press("white_light", False)
        self.assertEqual(self.order().split(" ", 1)[1], "light 0")  # only the last press counts

    def test_siren_is_not_late(self):
        self.order()
        self.press("audible_alarm")
        self.state.camera.buttons[0]["until"] -= 60
        self.assertEqual(self.order(), "")
        self.press("audible_alarm")
        uid = self.order().split()[0]
        self.order(done=f"{uid} failed: the camera program refused it")
        self.assertIn("refused", self.status()["control_error"])

    def test_the_cameras_program_is_still_starting(self):
        self.order()
        self.press("audible_alarm")
        uid = self.order().split()[0]
        again = self.order(done=f"{uid} failed: the camera program does not answer", uptime=6)
        self.assertEqual((again.split()[1], again.split()[0] != uid, self.status()["control_error"]), ("siren", True, ""))
        self.order(done=f"{again.split()[0]} ok", uptime=9)
        self.admin("/api/settings", {"pir": {"pirCooldown": "300s"}})
        uid = self.order(uptime=6).split()[0]
        self.assertEqual(self.order(done=f"{uid} failed: the camera program does not answer", uptime=6), "")
        cam = self.state.camera
        self.assertTrue(0 < cam.retry_settings - time.time() < 7)
        self.assertEqual(cam.describe()["control_error"], "")
        cam.retry_settings = 0
        uid, what = self.order(uptime=12).split(" ", 1)
        self.assertEqual(what, "set coolDownEnable=1,coolDownSec=300,sdRecordCooldownEnable=1,sdRecordCooldownSec=300")
        self.order(done=f"{uid} failed: the camera program does not answer", uptime=90)
        self.assertGreater(cam.retry_settings - time.time(), 200)

    def test_settings(self):
        self.order()
        self.admin("/api/settings", {"pir": {"pirSensitivity": "low", "pirRecordTime": "15s"}})
        uid, what = self.order().split(" ", 1)
        self.assertEqual(what, "set detectPushRecPeriod=15000,detectSensitivity=200")
        out = self.poll(controls=True, done=f"{uid} ok")
        self.assertEqual((out.get("command"), out.get("do")), ("restart", None))
        self.assertNotIn("command", self.poll(controls=True, done=f"{uid} ok"))
        self.admin("/api/settings", {"pir": {"pirSensitivity": "low"}, "notifications": {"motion": False}})
        self.assertEqual(self.order(), "")  # nothing new
        self.admin("/api/settings", {"image": {"nightVisionMode": 1}})
        out = self.poll(controls=True, done=self.order().split()[0] + " ok")
        self.assertNotIn("command", out)  # counts at once

    def test_settings_wait_for_the_camera(self):
        self.admin("/api/settings", {"audio": {"alarmVolume": 30}})
        self.stop()
        self.start()
        self.assertEqual(self.order().split(" ", 1)[1], "set audioAlarmvol=30")

    def test_live_video_is_told_to_ask(self):
        self.order()
        self.assertNotIn(b"poll=1", self.call("live/00112233/0", b"v=0")[1])
        self.press("white_light", True)
        self.assertIn(b"poll=1", self.call("live/00112233/1", b"")[1])

    def test_every_value_is_a_plain_number(self):
        from native_features import default_settings
        self.order()
        d = default_settings()
        d.pop("notifications"), d.pop("sleep")
        self.assertEqual(self.admin("/api/settings", d)[0], 200)
        while "set " not in (order := self.order()):
            self.order(done=order.split()[0] + " ok")
        self.assertRegex(order, r"^[0-9a-f]{8} set ([A-Za-z]+=\d+,)*[A-Za-z]+=\d+$")
        self.assertLess(len(order), 1100)


class TestRelay(unittest.TestCase):
    """The camera's RTP in, a transport stream out. What ffmpeg makes of it is covered by firmware/agent/test/e2e.py."""

    SDP = b"m=video 0 RTP/AVP 96\r\na=rtpmap:96 H264/90000\r\na=fmtp:96 sprop-parameter-sets=Z00AKA==,aO48gA==\r\n"

    def rtp(self, seq, stamp, nal, marker=True):
        p = struct.pack(">BBHII", 0x80, 96 | marker << 7, seq & 65535, stamp, 1) + nal
        return b"$\0" + struct.pack(">H", len(p)) + p

    def run_relay(self, chunks):
        out = []
        r = Relay()
        r.attach(out.append)
        r.feed("aa", 0, self.SDP)
        for n, c in chunks:
            r.feed("aa", n, c)
        return b"".join(out)

    def test_waits_for_a_key_frame_and_adds_parameter_sets(self):
        ts = self.run_relay([(1, self.rtp(1, 0, b"\x41early")), (2, self.rtp(2, 6000, b"\x65key")), (3, self.rtp(3, 12000, b"\x41next"))])
        self.assertEqual(len(ts) % 188, 0)
        self.assertTrue(all(ts[i] == 0x47 for i in range(0, len(ts), 188)))
        self.assertNotIn(b"early", ts)
        self.assertIn(b"\0\0\0\1\x67\x4d\x00\x28\0\0\0\1\x68\xee\x3c\x80\0\0\0\1\x65key", ts)
        self.assertIn(b"next", ts)

    def test_everything_of_a_frame_in_one_unit(self):
        """The camera cuts up the whole frame, parameter sets and start codes included, as if it were one unit."""
        frame = b"\x67\x4d\0\x28new\0\0\0\1\x68\xeeset\0\0\0\1\x65" + bytes(range(1, 256)) * 12
        cut = [frame[1:][i:i + 1380] for i in range(0, len(frame) - 1, 1380)]
        data = b"".join(self.rtp(i, 0, bytes([0x7C, (0x80 if i == 0 else 0) | (0x40 if i == len(cut) - 1 else 0) | 7]) + c, i == len(cut) - 1)
                        for i, c in enumerate(cut))
        out = []
        r = Relay()
        r.attach(out.append)
        r.feed("aa", 0, self.SDP)
        r.feed("aa", 1, data + self.rtp(len(cut), 6000, b"\x41next"))
        self.assertTrue(r.describe()["key_frame"])
        ts = b"".join(out)
        self.assertIn(b"\0\0\0\1\x67\x4d\0\x28new\0\0\0\1\x68\xeeset\0\0\0\1\x65\1\2\3", ts)
        self.assertNotIn(b"\x68\xee\x3c\x80", ts)  # its own sets, not the older ones
        self.assertIn(b"next", ts)

    def test_split_anywhere(self):
        data = b"".join(self.rtp(i, i * 6000, (b"\x65" if i == 0 else b"\x41") + bytes([i]) * 50) for i in range(9))
        whole = self.run_relay([(1, data)])
        self.assertEqual(whole, self.run_relay([(i + 1, data[i:i + 1]) for i in range(len(data))]))

    def test_gap_skips_to_the_next_key_frame(self):
        a, b, c = self.rtp(0, 0, b"\x65one"), self.rtp(5, 30000, b"\x41broken"), self.rtp(6, 36000, b"\x65two")
        ts = self.run_relay([(1, a), (3, b), (4, c)])
        self.assertNotIn(b"broken", ts)
        self.assertIn(b"two", ts)

    def sound(self, us, data=b"\xff\xf1aac-frame"):
        p = struct.pack(">Q", us) + data
        return b"$\2" + struct.pack(">H", len(p)) + p

    def pts(self, ts, pid):
        out = []
        for i in range(0, len(ts), 188):
            p = ts[i:i + 188]
            if (p[1] << 8 | p[2]) & 0x5FFF == 0x4000 | pid:
                at = 4 + (1 + p[4] if p[3] & 32 else 0)
                b = p[at + 9:at + 14]
                out.append((b[0] >> 1 & 7) << 30 | b[1] << 22 | b[2] >> 1 << 15 | b[3] << 7 | b[4] >> 1)
        return out

    def test_sound(self):
        sdp, self.SDP = self.SDP, self.SDP + b"a=roost-sound:aac\r\n"
        try:
            # same clock: video at 1 s of the camera's time, sound 40 ms later
            ts = self.run_relay([(1, self.rtp(1, 90000, b"\x65key")), (2, self.sound(1_040_000)), (3, self.rtp(2, 96000, b"\x41next") + self.sound(1_104_000))])
            self.assertIn(b"\x1b\xe1\0\xf0\0\x0f\xe1\1\xf0\0", ts)  # both are announced
            self.assertEqual(self.pts(ts, 0x100), [90000, 96000])
            self.assertEqual(self.pts(ts, 0x101), [93600, 99360])
            # other clocks: put where it arrived
            ts = self.run_relay([(1, self.rtp(1, 90000, b"\x65key") + self.sound(77_000_000) + self.sound(77_064_000))])
            self.assertEqual(self.pts(ts, 0x101), [90000, 95760])
            # announced but never sent: the video does not wait forever, and no sound is promised
            ts = self.run_relay([(1, b"".join(self.rtp(i, i * 6000, b"\x65key") for i in range(40)))])
            self.assertEqual(len(self.pts(ts, 0x100)), 40)
            self.assertNotIn(b"\x0f\xe1\1", ts)
        finally:
            self.SDP = sdp

    def test_a_new_session_ends_the_stream(self):
        out = []
        r = Relay()
        r.attach(out.append)
        r.feed("aa", 0, self.SDP)
        r.feed("aa", 1, self.rtp(1, 0, b"\x65key"))
        r.feed("bb", 0, self.SDP)
        self.assertIsNone(out[-1])

    def test_garbage(self):
        for blob in (b"$\2\0\x14" + b"\xff" * 20, b"$\0\0\0" * 50, b"\0" * 999, secrets.token_bytes(5000), b"$\0\xff\xff", b"$\0\0\x0d" + b"\xbf" * 13):
            self.run_relay([(1, blob), (2, blob)])


class TestFiles(unittest.TestCase):
    def test_scripts_use_only_what_the_camera_has(self):
        for name in ("debug.sh", "roost/start.sh", "roost/app.sh"):
            text = "\n".join(line.split(" #")[0] for line in (AGENT.parents[1] / name).read_text().splitlines() if not line.lstrip().startswith("#"))
            self.assertIsNone(re.search(r"(^|[|;&(]\s*)(sed|awk|cut|head|tail|find|tr|wget|nc|curl|basename|dirname)\b", text, re.M), name)

    def test_agent_is_a_camera_program(self):
        head = AGENT.read_bytes()[:20]
        self.assertEqual((head[:6], head[18:20]), (b"\x7fELF\x01\x01", b"\x08\x00"))


if __name__ == "__main__":
    unittest.main()
