"""The connection the camera's Wi-Fi chip holds while the camera sleeps, and the decisions around it."""
import json
import os
import shutil
import socket
import ssl
import struct
import sys
import time
import unittest
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent.parent)]

import camera  # noqa: E402
import server  # noqa: E402
from test_camera import Base  # noqa: E402


class Chip:
    """A minimal client that speaks like the chip."""

    def __init__(self, port, token, secure=False, path="/roost-wake", headers=""):
        self.s = socket.create_connection(("127.0.0.1", port), 10)
        if secure:
            c = ssl.create_default_context()
            c.check_hostname, c.verify_mode = False, ssl.CERT_NONE
            self.s = c.wrap_socket(self.s)
        self.s.sendall((f"GET {path} HTTP/1.1\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nHost: x\r\n{headers}"
                        "Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        self.f = self.s.makefile("rb")
        self.status = self.f.readline()
        self.head = b""
        while (line := self.f.readline()).strip():
            self.head += line
        if b" 101 " in self.status:
            self.say({"method": "AUTH", "status": "normal", "accessToken": token, "id": "roost-1"})

    def say(self, data):
        b, k = json.dumps(data).encode(), os.urandom(4)
        size = bytes([128 | len(b)]) if len(b) < 126 else bytes([254]) + struct.pack(">H", len(b))
        self.s.sendall(b"\x81" + size + k + bytes(x ^ k[i & 3] for i, x in enumerate(b)))

    def hear(self, wait=5):
        self.s.settimeout(wait)
        head = self.f.read(2)
        if len(head) < 2:
            return None
        n = head[1] & 127
        if n == 126:
            n = struct.unpack(">H", self.f.read(2))[0]
        body = self.f.read(n)
        return json.loads(body) if head[0] & 15 == 1 else head[0] & 15

    def close(self):
        self.f.close()
        self.s.close()


def until(f, wait=5):
    end = time.time() + wait
    while time.time() < end:
        if f():
            return True
        time.sleep(0.02)
    return False


class WakeBase(Base):
    READY = {"agent": "3.0", "can_sleep": True, "sleeping": False, "controls": True, "battery": 80}

    def setUp(self):
        super().setUp()
        self.pair()
        self.cam = self.state.camera
        self.chips = []

    def tearDown(self):
        for c in self.chips:
            c.close()
        super().tearDown()

    def chip(self, token=None, **more):
        c = Chip(self.port, self.cam.wake_token() if token is None else token, **more)
        self.chips.append(c)
        return c

    def connect(self):
        c = self.chip()
        self.assertEqual(c.hear()["method"], "AUTH_RESPONSE")
        self.assertTrue(until(self.cam.wake.connected))
        return c

    def report(self, **more):
        return self.poll(**{**self.READY, **more})

    def fall_asleep(self, **more):
        self.report(sleeping=True, chip=0, **more)
        self.cam.seen -= 20


class TestConnection(WakeBase):
    def test_handshake_and_wake(self):
        c = self.connect()
        self.assertIn(b"s3pPLMBiTxaQ9kYGzzhZRbK+xOo=", c.head)
        self.assertTrue(self.cam.wake.wake())
        self.assertEqual(c.hear()["method"], "WAKE_UP")
        c.say({"method": "KEEP_ALIVE", "reply": 1})
        self.assertEqual(c.hear()["method"], "KEEP_ALIVE_RESPONSE")
        c.s.sendall(b"\x89\x80abcd")  # a ping
        self.assertEqual(c.hear(), 10)

    def test_only_this_camera(self):
        c = self.chip(token="0" * 32)
        self.assertIsNone(c.hear())
        self.assertFalse(self.cam.wake.connected())

    def test_not_through_the_tunnel_and_not_without_a_camera(self):
        self.assertIn(b" 40", self.chip(headers="Cf-Ray: 1\r\nCf-Connecting-Ip: 203.0.113.9\r\n").status)
        self.assertEqual(self.req("/roost-wake")[0], 400)

    def test_the_newest_connection_wins(self):
        a, b = self.connect(), self.connect()
        self.assertIsNone(a.hear())
        self.cam.wake.wake()
        self.assertEqual(b.hear()["method"], "WAKE_UP")

    def test_another_answer_when_the_chip_hangs_up(self):
        shapes = []
        for _ in range(3):
            c = self.chip()
            shapes.append(json.dumps(sorted(c.hear())))
            c.close()
            self.assertTrue(until(lambda: not self.cam.wake.connected()))
        self.assertEqual(len(set(shapes)), 3)

    @unittest.skipUnless(shutil.which("openssl"), "needs openssl")
    def test_a_port_for_the_chip_alone(self):
        free = socket.create_server(("127.0.0.1", 0))
        port = free.getsockname()[1]
        free.close()
        extra = server._listen_for_chips({"http_host": "127.0.0.1", "http_port": port - 1}, self.httpd.sniffer)
        self.addCleanup(extra.server_close)
        self.addCleanup(extra.shutdown)
        chip = Chip(port, self.state.camera.wake.token())
        self.assertEqual(chip.hear()["method"], "AUTH_RESPONSE")
        self.assertTrue(until(self.state.camera.wake.connected))
        chip.close()
        self.port = port
        for method, path in (("GET", "/"), ("GET", "/api/status"), ("POST", "/api/camera/poll"), ("PUT", "/api/settings")):
            self.assertEqual(self.req(path, method, "x" if method != "GET" else None)[0], 404, path)
        self.assertIsNone(server._listen_for_chips({"http_host": "127.0.0.1", "http_port": port - 1}, self.httpd.sniffer))

    def test_encrypted_on_the_same_port(self):
        c = self.chip(secure=True)
        self.assertEqual(c.hear()["method"], "AUTH_RESPONSE")
        self.cam.wake.wake()
        self.assertEqual(c.hear()["method"], "WAKE_UP")
        self.assertEqual(self.req("/api/status")[0], 200)  # plain still works
        self.assertEqual((Path(self.tmp.name) / "wake.pem").stat().st_mode & 0o77, 0)


class TestSleep(WakeBase):
    def settle(self):
        self.cam.busy -= 100

    def test_an_older_agent_gets_no_new_orders(self):
        got = self.poll(agent="2.1", controls=True)
        self.assertNotIn("sleep", got)
        self.assertNotIn("chip", got)

    def test_the_address_is_tried_in_different_ways(self):
        ways = []
        for _ in range(12):
            got = self.report()
            if "chip" in got:
                ways.append(got["chip"])
            if self.cam.chip:
                self.cam.chip = (self.cam.chip[0], self.cam.chip[1] - 30)
        self.assertEqual(ways, ["0", "1", "2", "3", "4"])
        self.assertIn("did not connect", self.cam.sleep_state()["why"])
        self.assertNotIn("sleep", self.report())

    def test_sleeps_only_when_nobody_needs_it(self):
        self.connect()
        self.assertIn("chip", self.report())  # connected from before, but the agent does not know the address yet
        self.assertNotIn("sleep", self.report(chip=0))  # just started
        self.settle()
        self.assertEqual(self.report(chip=0)["sleep"], str(camera.FIRST_ALARM))
        self.state.live.update({"url": "camera", "enabled": True})
        self.state.live.connect("viewer-1")
        self.assertNotIn("sleep", self.report(chip=0))
        self.state.live.disconnect("viewer-1")
        self.settle()
        self.cam.press("light 1")
        self.assertNotIn("sleep", self.report(chip=0))

    def test_roost_restarts_while_the_camera_sleeps(self):
        self.cam._prove(proven=True, way=0, seconds=5)
        c = self.connect()
        self.assertFalse(self.cam.asleep())  # it may still say hello itself
        self.cam.wake.since -= 20
        self.assertTrue(self.cam.asleep() and self.cam.controls() and self.cam.describe()["online"])
        self.cam.tick()
        self.assertRaises((TimeoutError, OSError), c.hear, 1)
        c = self.connect()
        self.cam.wake.since -= 20
        self.cam.press("siren")
        self.cam.tick()
        self.assertEqual(c.hear()["method"], "WAKE_UP")

    def test_it_may_be_gone_before_it_says_so(self):
        self.report()
        self.connect()
        self.settle()
        self.assertIn("sleep", self.report(chip=0))
        self.cam.seen -= 20
        self.assertTrue(self.cam.asleep())

    def test_first_sleep_is_a_test(self):
        self.report()
        c = self.connect()
        self.fall_asleep()
        self.assertEqual(self.cam.sleep_state()["state"], "asleep")
        self.assertTrue(self.cam.describe()["online"])
        self.cam.tick()
        self.cam.asleep_since -= 20
        self.cam.tick()
        self.assertEqual(c.hear()["method"], "WAKE_UP")
        self.report(started=True, wake=1)
        self.assertTrue(self.cam.sleep_state()["proven"])
        self.assertEqual(self.report()["saver"], "1")
        self.settle()
        self.assertEqual(self.report(chip=0)["sleep"], str(camera.ALARM))
        self.fall_asleep()  # from now on it is left alone
        self.cam.tick()
        self.cam.asleep_since -= 500
        self.cam.tick()
        self.assertRaises((TimeoutError, OSError), c.hear, 1.5)

    def test_a_camera_that_does_not_wake_stays_awake_later(self):
        self.report()
        self.connect()
        self.fall_asleep()
        self.cam.tick()
        self.cam.asleep_since -= 20
        self.cam.tick()
        self.cam.waking = (self.cam.waking[0] - 100, 5)
        self.cam.tick()
        self.report(started=True, wake=9)
        self.settle()
        self.assertNotIn("sleep", self.report(chip=0))
        self.assertIn("stays awake", self.cam.sleep_state()["why"])
        self.assertEqual(self.admin("/api/camera/retry-sleep", {})[0], 200)
        self.settle()
        self.assertIn("sleep", self.report(chip=0))

    def test_motion_does_not_count_as_waking_by_us(self):
        self.report()
        self.connect()
        self.fall_asleep()
        self.cam.tick()
        self.cam.asleep_since -= 20
        self.cam.tick()
        self.report(started=True, wake=0)
        self.assertFalse(self.cam.sleep_state()["proven"])
        self.assertFalse(self.cam.sleep_state()["failed"])

    def test_an_old_connection_does_not_count_for_a_new_address(self):
        self.connect()
        self.cam._prove(proven=True, way=5, seconds=5)
        self.cam.linked_way = 5
        self.cam.busy -= 100
        self.assertEqual(self.report()["chip"], "0")  # it was away and is at home now
        self.assertNotIn("sleep", self.report(chip=0))
        self.connect()
        self.cam.busy -= 100
        self.assertIn("sleep", self.report(chip=0))

    def test_it_went_to_sleep_without_telling(self):
        c = self.connect()
        self.report(sleeping=False, chip=0)
        self.cam.seen -= 30
        self.assertFalse(self.cam.asleep())
        self.cam.seen -= 40
        self.assertTrue(self.cam.asleep())
        c.close()
        self.assertTrue(until(lambda: not self.cam.asleep()))

    def test_a_button_wakes_it(self):
        self.report()
        c = self.connect()
        self.cam._prove(proven=True, way=0, seconds=5)
        self.fall_asleep()
        self.cam.tick()
        self.assertTrue(self.admin("/api/ha/command", {"command": "audible_alarm"})[1]["applied_to_camera"])
        self.cam.tick()
        self.assertEqual(c.hear()["method"], "WAKE_UP")
        self.assertIn("siren", self.report(started=True, wake=1)["do"])

    def test_switched_off(self):
        self.connect()
        self.admin("/api/settings", {"power": {"batterySaver": "never"}})
        self.settle()
        got = self.report(chip=0)
        self.assertNotIn("sleep", got)
        self.assertEqual(got["saver"], "0")
        self.assertTrue(self.admin("/api/ha/command", {"command": "sleep_now"})[1]["applied_to_camera"])  # once, by hand
        self.assertIn("sleep", self.report(chip=0))

    def test_away_from_home(self):
        self.report(can_sleep=False)
        self.cam.via = "tunnel"
        self.assertIn("home network", self.cam.sleep_state()["why"])

    # ---- when the chip cannot get through, it sleeps without a connection and wakes by itself

    def rest(self, **more):
        """A report through Cloudflare, whose answers are too long for the chip."""
        self.cam.called({**self.READY, "can_rest": True, "agent": "3.3", **more}, True, True)
        self.cam.info.setdefault("chip", 0)
        return dict(line.partition("=")[::2] for line in self.cam.orders(False).decode().splitlines())

    def test_the_chip_never_gets_an_address_it_cannot_use(self):
        got = self.rest()
        self.assertEqual((got["saver"], "chip" in got, "sleep" in got), ("0", False, False))
        self.settle()
        got = self.rest()
        self.assertEqual((got["alone"], got["sleep"], "chip" in got), ("1", str(camera.FIRST_REST), False))
        self.rest(sleeping=True)
        self.cam.seen -= 20
        state = self.cam.sleep_state()
        self.assertEqual((state["state"], state["alone"], state["failed"]), ("asleep", True, False))
        self.cam.tick()  # there is nothing to send a WAKE_UP to
        self.assertEqual(self.cam.sleep_state()["state"], "asleep")
        self.rest(started=True, wake=6)
        self.assertTrue(self.cam.sleep_state()["proven"])
        self.assertEqual(self.rest(wake=6)["saver"], "a")
        self.cam.busy -= 16  # woken by its timer and nothing to do: back to sleep soon
        self.assertEqual(self.rest(wake=6)["sleep"], str(camera.REST))

    def test_it_stays_awake_when_it_did_not_come_back(self):
        self.rest()
        self.settle()
        self.rest(sleeping=True)
        self.cam.asleep_since -= camera.FIRST_REST + 600
        self.rest(started=True, wake=8)
        self.settle()
        self.assertNotIn("sleep", self.rest())
        self.assertTrue(self.cam.sleep_state()["failed"])

    def test_coming_home_while_trying_starts_over(self):
        self.cam.called({**self.READY, "can_rest": True}, True, False)
        self.assertIn(b"chip=", self.cam.orders(False))
        self.cam.chip = (camera.WEB_WAYS[-1], time.time() - 60)
        self.cam.called({**self.READY, "can_rest": True}, False, False)
        self.assertIn(f"chip={camera.HOME_WAYS[0]}\n".encode(), self.cam.orders(False))
        self.assertFalse(self.cam.alone())

    def test_it_sleeps_soon_after_its_recording_has_arrived(self):
        def seconds():
            return camera.SETTLE - (time.time() - self.cam.busy)
        self.rest(started=True, wake=0)
        self.assertGreater(seconds(), 40)
        self.cam.recorded()
        self.assertAlmostEqual(seconds(), camera.RECORDED, delta=2)
        self.rest(started=True, wake=0)
        self.cam.press("light 1")  # somebody is using it
        self.cam.recorded()
        self.assertGreater(seconds(), 40)
        self.rest(started=True, wake=5)  # a button on the camera
        self.cam.recorded()
        self.assertGreater(seconds(), 40)

    def test_coming_home_after_giving_up_starts_over(self):
        self.cam.called({**self.READY, "can_rest": False}, True, False)
        self.cam.orders(False)
        for _ in camera.WEB_WAYS:
            self.cam.chip = (self.cam.chip[0], time.time() - 60)
            self.cam.called({**self.READY, "can_rest": False}, True, False)
            self.cam.orders(False)
            if self.cam.chip_given_up:
                break
        self.assertTrue(self.cam.chip_given_up)
        self.assertNotIn(b"chip=", self.cam.orders(False))
        self.cam.called({**self.READY, "can_rest": False}, False, False)
        self.assertIn(f"chip={camera.HOME_WAYS[0]}\n".encode(), self.cam.orders(False))

    def test_an_older_agent_away_is_not_asked_to_sleep_alone(self):
        self.rest(can_rest=False)
        self.settle()
        self.assertNotIn("alone", self.rest(can_rest=False))

    def test_the_network_cannot_open_its_video(self):
        self.assertEqual(self.report()["lan"], "0")
        self.cam.setup({"lan_feed": "yes"})
        self.assertEqual(self.report()["lan"], "1")
        self.assertRaises(ValueError, self.cam.setup, {"lan_feed": "maybe"})
        self.cam.setup({"lan_feed": "no"})
        self.state.live.update({"url": "rtsp://192.168.7.5/MainStream", "enabled": True})  # Roost fetches it itself
        self.assertEqual(self.report()["lan"], "1")

    def test_a_new_address_reaches_the_camera(self):
        home = self.cam.saved["home"]
        self.assertEqual(self.report()["home"], home)
        self.cam.setup({"direct": "192.168.7.9"})
        self.assertEqual((self.report()["home"], self.cam.describe()["direct"], self.cam.describe()["home"]), ("192.168.7.9:8787", "192.168.7.9:8787", home))
        self.assertIn(f"server={home.split(':')[0]}", self.cam.conf("x", home, "").replace("\r", ""))
        self.assertRaises(ValueError, self.cam.setup, {"direct": "roost.example.com"})
        self.cam.setup({"direct": ""})
        self.assertEqual(self.report()["home"], home)

    def test_the_motion_sensor_follows_its_switch(self):
        self.assertEqual(self.report()["pir"], "1")
        self.admin("/api/settings", {"pir": {"pirSensor": False}})
        self.assertEqual(self.report()["pir"], "0")

    def test_why_it_started_is_noted(self):
        self.report(started=True, wake=9, millivolts=3712)
        event = [e for e in self.state.events if e["event"] == "camera_started"][-1]
        self.assertEqual((event["why"], event["millivolts"]), ("it had stopped responding", 3712))


if __name__ == "__main__":
    unittest.main()
