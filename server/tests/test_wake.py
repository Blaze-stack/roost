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
        self.report(sleeping=True, chip=1, **more)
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

    def test_an_answer_that_worked_is_kept(self):
        c = self.connect()
        self.cam.wake.since -= 30
        self.assertTrue(self.cam.wake.connected())
        shape = self.cam.wake.shape
        for _ in range(4):  # it goes to sleep, starts, sleeps...
            c.close()
            self.assertTrue(until(lambda: not self.cam.wake.connected()))
            self.assertEqual(self.cam.wake.shape, shape)
            c = self.connect()
        log = json.loads(self.req("/api/camera/wake-log")[1])["log"]
        self.assertIn("chip hung up", " ".join(e["what"] for e in log))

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
        self.assertEqual(ways, ["1", "3", "4"])
        self.assertIn("did not connect", self.cam.sleep_state()["why"])
        self.assertNotIn("sleep", self.report())

    def test_sleeps_only_when_nobody_needs_it(self):
        self.connect()
        self.assertIn("chip", self.report())  # connected from before, but the agent does not know the address yet
        self.assertNotIn("sleep", self.report(chip=1))  # just started
        self.settle()
        self.assertEqual(self.report(chip=1)["sleep"], str(camera.FIRST_ALARM))
        self.state.live.update({"url": "camera", "enabled": True})
        self.state.live.connect("viewer-1")
        self.assertNotIn("sleep", self.report(chip=1))
        self.state.live.disconnect("viewer-1")
        self.settle()
        self.cam.press("light 1")
        self.assertNotIn("sleep", self.report(chip=1))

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
        self.assertIn("sleep", self.report(chip=1))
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
        self.assertEqual(self.report()["saver"], "2")
        self.settle()
        self.assertEqual(self.report(chip=1)["sleep"], str(camera.ALARM))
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
        self.assertNotIn("sleep", self.report(chip=1))
        self.assertIn("stays awake", self.cam.sleep_state()["why"])
        self.assertEqual(self.admin("/api/camera/retry-sleep", {})[0], 200)
        self.settle()
        self.assertIn("sleep", self.report(chip=1))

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
        self.assertEqual(self.report()["chip"], "1")  # it was away and is at home now
        self.assertNotIn("sleep", self.report(chip=1))
        self.connect()
        self.cam.busy -= 100
        self.assertIn("sleep", self.report(chip=1))

    def test_it_went_to_sleep_without_telling(self):
        c = self.connect()
        self.report(sleeping=False, chip=1)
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
        got = self.report(chip=1)
        self.assertNotIn("sleep", got)
        self.assertEqual(got["saver"], "0")
        self.assertTrue(self.admin("/api/ha/command", {"command": "sleep_now"})[1]["applied_to_camera"])  # once, by hand
        self.assertIn("sleep", self.report(chip=1))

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
        self.assertEqual(self.rest(wake=6)["sleep"], str(60 * camera.LOOK_IN[0]))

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
        self.assertAlmostEqual(seconds(), camera.LINGER[0], delta=2)
        self.rest(started=True, wake=0)
        self.cam.press("light 1")  # somebody is using it
        self.cam.recorded()
        self.assertGreater(seconds(), 40)
        self.rest(started=True, wake=5)  # a button on the camera
        self.cam.recorded()
        self.assertGreater(seconds(), 40)

    def test_a_late_word_about_its_sleep_does_not_count_as_a_start(self):
        """Right after it woke up, the camera may still say that it sleeps, from before."""
        self.report(started=True, wake=0, sleeping=True, uptime=2)
        self.report(sleeping=False, uptime=4)
        self.cam.recorded()
        self.assertGreater(time.time() - self.cam.busy, camera.SETTLE - camera.LINGER[0] - 1)
        self.report(sleeping=True, uptime=300)  # but when it changes its mind later, somebody or something is there
        self.report(sleeping=False, uptime=302)
        self.assertLess(time.time() - self.cam.busy, 2)

    NIGHT = {"dark": False, "can_rest": True}

    def night(self, hours=8.0, **more):
        self.admin("/api/camera/setup", {"night": {"on": True, **more}})
        ends = time.time() + hours * 3600
        self.cam.night_ends = lambda now: ends if self.cam.saved["night"]["on"] and now < ends else 0.0

    def ask(self, **more):
        self.cam.called({**self.READY, **self.NIGHT, **more}, False)
        return dict(line.partition("=")[::2] for line in self.cam.orders(False).decode().splitlines())

    def test_it_sleeps_through(self):
        self.cam._prove(way=camera.HOME_WAYS[0], proven=True, seconds=8)
        self.assertEqual(self.ask()["dark"], "0")
        self.night()
        got = self.ask()
        self.assertEqual((got["dark"], "sleep" in got), ("1", False))  # somebody may just have looked
        self.settle()
        got = self.ask()
        self.assertEqual((got["dark"], got["alone"], "chip" in got), ("1", "1", False))
        self.assertAlmostEqual(int(got["sleep"]), camera.NIGHT_LOOK, delta=3)
        self.ask(sleeping=True)
        self.cam.seen -= 2 * 3600
        state = self.cam.sleep_state()
        self.assertEqual((state["state"], self.cam.asleep()), ("asleep", True))
        self.assertIn("sleeps through", state["why"])
        self.cam.tick()  # nothing is sent to it
        self.assertIsNone(self.cam.waking)
        got = self.ask(started=True, wake=6)  # it looks in: still night
        self.assertEqual(got["dark"], "1")
        self.cam.busy -= 16
        self.assertIn("sleep", self.ask(wake=6))
        self.admin("/api/camera/setup", {"night": {"on": False}})
        got = self.ask(wake=6)
        self.assertEqual((got["dark"], self.cam.alone()), ("0", False))
        self.assertTrue(self.cam.sleep_state()["proven"])

    def test_the_last_part_of_the_night(self):
        self.night(hours=0.5)
        self.ask()
        self.settle()
        self.assertAlmostEqual(int(self.ask()["sleep"]), 1800, delta=5)

    def test_connect_may_wake_it_at_night(self):
        self.cam._prove(way=camera.HOME_WAYS[0], proven=True, seconds=8)
        self.night(connect=True)
        self.connect()
        self.ask(chip=camera.HOME_WAYS[0])
        self.settle()
        got = self.ask(chip=camera.HOME_WAYS[0])
        self.assertEqual((got["dark"], got.get("alone"), got["sleep"]), ("1", None, str(camera.ALARM)))

    def test_older_camera_software_has_no_night(self):
        self.night()
        self.settle()
        got = self.report()
        self.assertNotIn("dark", self.cam.info)
        self.assertNotIn(b"dark=1", self.cam.orders(False))
        self.assertIn("Update the camera software", self.cam.sleep_state()["why"])

    def test_motion_at_night_is_not_recorded(self):
        self.night()
        self.ask()
        before = len(self.state.events)
        self.state.motion(self.state.unit, woke=False, report={})
        self.assertEqual(len(self.state.events), before)

    def test_the_status_light(self):
        self.assertNotIn("lamp", self.ask())
        self.admin("/api/camera/setup", {"lamp": "off"})
        self.assertEqual(self.ask()["lamp"], "0")
        self.admin("/api/camera/setup", {"lamp": "on"})
        self.assertEqual(self.ask()["lamp"], "1")
        self.assertEqual(self.admin("/api/camera/setup", {"lamp": "blue"})[0], 400)

    def test_which_hours_are_night(self):
        from datetime import datetime
        from zoneinfo import ZoneInfo
        import night
        tz = ZoneInfo("America/Chicago")
        at = lambda text: datetime.fromisoformat(text).replace(tzinfo=tz).timestamp()
        end = lambda plan, text, place=None: (lambda t: t and datetime.fromtimestamp(t, tz).strftime("%d %H:%M"))(night.ends(night.clean({"on": True, **plan}), at(text), tz, place))
        self.assertEqual([end({}, f"2026-12-27T{t}") for t in ("19:59", "20:00", "23:30")] + [end({}, f"2026-12-28T{t}") for t in ("00:10", "06:29", "06:30")], [0, "28 06:30", "28 06:30", "28 06:30", "28 06:30", 0])
        self.assertEqual([end({"from": "11:00", "to": "13:00"}, f"2026-12-27T{t}") for t in ("10:59", "12:00", "13:00")], [0, "27 13:00", 0])
        here = {"lat": 37.2, "lon": -93.3}  # the sun rises at 7:26 and sets at 17:03
        self.assertEqual([end({"mode": "sun"}, f"2026-12-27T{t}", here) for t in ("06:50", "07:10", "17:10", "17:40", "23:00")], ["27 07:06", 0, 0, "28 07:07", "28 07:07"])
        for bad in ({"from": "25:00"}, {"mode": "moon"}, {"on": 1}, {"x": 1}, {"from": "06:30"}):
            self.assertRaises(ValueError, night.clean, bad)

    def test_how_long_is_a_choice(self):
        self.cam.setup({"linger": 15, "look_in": 60})
        self.rest(started=True, wake=0)
        self.cam.recorded()
        self.assertAlmostEqual(camera.SETTLE - (time.time() - self.cam.busy), 15, delta=2)
        self.cam._prove(way=camera.WEB_WAYS[0], alone=True, proven=True)
        self.cam.busy -= 100
        self.assertEqual(self.rest()["sleep"], "3600")
        self.assertIn("every 60 minutes", self.cam.sleep_state()["why"])
        self.assertEqual((self.cam.describe()["linger"], self.cam.describe()["look_in"]), (15, 60))
        for bad in ({"linger": 7}, {"look_in": "15"}, {"look_in": True}):
            self.assertRaises(ValueError, self.cam.setup, bad)

    def test_one_call_is_enough_when_it_answers(self):
        c = self.connect()
        self.cam._prove(way=camera.HOME_WAYS[0], proven=True, seconds=8)
        self.fall_asleep()
        self.cam.press("light 1")
        self.cam.tick()
        self.assertEqual(c.hear()["method"], "WAKE_UP")
        c.say({"method": "STATUS_CHANGE", "status": "normal"})
        self.assertEqual(c.hear()["method"], "STATUS_CHANGE_RESPONSE")
        self.cam.waking = (self.cam.waking[0] - 6, 1)
        self.cam.wake.told = time.time()
        self.cam.tick()
        self.assertEqual(self.cam.waking[1], 1)
        self.cam.wake.told -= 20  # nothing came of it
        self.cam.waking = (self.cam.waking[0] - 20, 1)
        self.cam.tick()
        self.assertEqual(self.cam.waking[1], 2)

    def test_an_address_that_worked_is_kept(self):
        way = camera.HOME_WAYS[1]

        def rest(**more):
            self.cam.called({**self.READY, **more}, False)
            return dict(line.partition("=")[::2] for line in self.cam.orders(False).decode().splitlines())
        self.cam._prove(way=way, proven=True, seconds=8)
        rest(started=True, wake=0, can_rest=True)
        self.assertEqual(self.cam.chip[0], way)
        self.cam.chip = (way, time.time() - 60)
        self.cam.busy -= 60
        rest(can_rest=True, chip=way)
        orders = rest(can_rest=True, chip=way)
        self.assertNotIn("chip", orders)
        self.assertEqual((orders["alone"], orders["sleep"]), ("1", str(60 * camera.LOOK_IN[0])))  # it sleeps, but only wakes by itself
        self.assertEqual(orders["saver"], str(way + 1))  # with "a" it would look for Roost on the web first
        rest(started=True, wake=0, can_rest=True)  # and the next time is another chance
        self.assertEqual(self.cam.chip[0], way)

    def test_the_agent_starts_again(self):
        """After an update of the agent the address is sent again, however long ago the chip got it."""
        def rest(**more):
            self.cam.called({**self.READY, "can_rest": True, **more}, False)
            return self.cam.orders(False)
        self.cam._prove(way=camera.HOME_WAYS[0], proven=True, seconds=8)
        self.assertIn(b"chip=", rest(started=True, wake=0))
        self.cam.chip = (camera.HOME_WAYS[0], time.time() - 60)
        self.assertIn(b"chip=", rest(started=True, wake=24))
        self.assertFalse(self.cam.alone())

    def test_what_is_known_about_home_survives_a_stay_away(self):
        self.cam._prove(way=camera.HOME_WAYS[0], proven=True, seconds=8)
        self.cam.info, self.cam.via = {}, "home"
        self.cam._prove(way=camera.HOME_WAYS[0], proven=True, seconds=8)
        self.rest(started=True, wake=0)
        self.cam._prove(way=camera.WEB_WAYS[0], alone=True, proven=True)
        self.assertEqual(self.rest()["saver"], str(camera.HOME_WAYS[0] + 1))  # look at home first the next time
        for _ in range(3):
            got = self.rest(started=True, wake=0)
        self.assertEqual(got["saver"], "a")  # it has really moved
        self.cam.called({**self.READY, "can_rest": True, "started": True, "wake": 0}, False)
        self.assertTrue(self.cam.sleep_state()["proven"])
        self.assertFalse(self.cam.alone())

    def test_a_recording_by_roost_does_not_keep_it_awake(self):
        def seconds():
            return camera.SETTLE - (time.time() - self.cam.busy)
        self.cam.watched, self.cam.people = lambda: True, lambda: False
        self.cam.busy = time.time() - 60
        self.cam.tick()
        self.assertGreater(seconds(), 40)
        self.cam.recorded()
        self.assertAlmostEqual(seconds(), camera.LINGER[0], delta=2)
        self.cam.people = lambda: True  # somebody looks too
        self.cam.tick()
        self.cam.people = lambda: False
        self.cam.tick()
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
        self.cam.last_update = {"result": "finished", "ended": int(time.time())}
        self.report(started=True, wake=24)
        self.assertEqual([e for e in self.state.events if e["event"] == "camera_started"][-1]["why"], "its software was updated")

    def test_what_the_chip_says_about_power(self):
        self.assertEqual(self.admin("/api/power/raw")[1]["answers"], [])
        self.report()
        self.assertIn(b"probe=1", self.cam.orders(False))
        self.report(probe="usb.pin.vol:2:1027", millivolts=3700, charge_mv=5000)
        self.assertEqual([(a["raw"], a["mv"], a["in_mv"]) for a in self.admin("/api/power/raw")[1]["answers"]], [("usb.pin.vol:2:1027", 3700, 5000)])


if __name__ == "__main__":
    unittest.main()
