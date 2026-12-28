"""Alerts: which birds are worth one, quiet hours, and what a webhook gets."""
import hashlib
import hmac
import http.server
import json
import sys
import threading
import time
import unittest
from unittest import mock
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_empties import EmptiesBase  # noqa: E402 (also finds the server's modules)
from test_camera import Base  # noqa: E402
from birds_api import _atomic_write_json as write  # noqa: E402
import alerts  # noqa: E402

JAY, WREN = "Blue Jay", "Carolina Wren"


class Receiver:
    def __init__(self):
        self.got, self.answers = [], []
        me = self

        class H(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                me.got.append((dict(self.headers), self.rfile.read(int(self.headers["Content-Length"]))))
                self.send_response(me.answers.pop(0) if me.answers else 200)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *a):
                pass
        self.http = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.http.server_port}/hook/very-secret-key"
        threading.Thread(target=self.http.serve_forever, daemon=True).start()

    def close(self):
        self.http.shutdown()
        self.http.server_close()


class TestAlerts(EmptiesBase):
    def setUp(self):
        super().setUp()
        self.there = Receiver()
        self.addCleanup(self.there.close)
        self.a = alerts.Alerts(self.data, self.db, lambda: "https://roost.example.com", lambda key: "Bird Feeder")

    def seen(self, species, age=0.0, **more):
        return self.db.get(self.visit(age, species=species, guess=0.9, **more))

    def hook(self, **more):
        self.a.save({"webhooks": [{"url": self.there.url, "events": ["bird", "new_species", "motion"], "format": "json", **more}]}, write)
        return self.a.values["webhooks"][0]

    def wait(self, n=1):
        self.a.jobs.join()
        self.assertEqual(len(self.there.got), n)
        return self.there.got

    def test_which_birds(self):
        pick = lambda p, **more: self.a.save({"birds": {"pick": p, **more}}, write)
        for i in range(6):
            self.seen(JAY, 2 * 86400 + i * 200)
        jay = self.seen(JAY, 1)
        self.assertTrue(self.a.bird(jay))
        pick("new")
        self.assertFalse(self.a.bird(jay))
        self.assertTrue(self.a.bird(self.seen(WREN, 2)))
        pick("rare")
        self.assertFalse(self.a.bird(jay))
        self.assertTrue(self.a.bird(self.db.get(jay["id"]) | {"species": WREN}))
        pick("daily")
        self.assertTrue(self.a.bird(jay))
        self.assertFalse(self.a.bird(self.seen(JAY, 3)))
        pick("chosen", species=["carolina wren"])
        self.assertFalse(self.a.bird(jay))
        self.assertTrue(self.a.bird({**jay, "also": [{"species": WREN, "count": 1}]}))
        self.assertRaises(ValueError, pick, "some")
        self.assertFalse(self.a.bird(self.seen(WREN, 86400)))  # an old recording

    def test_quiet_hours(self):
        at = lambda h: datetime.now(self.db.tz).replace(hour=h, minute=30).timestamp()
        self.a.save({"quiet": {"on": True, "from": "21:00", "to": "07:00"}}, write)
        self.assertEqual([self.a.quiet_now(at(h)) for h in (20, 21, 23, 3, 6, 7, 12)], [False, True, True, True, True, False, False])
        self.a.save({"quiet": {"from": "12:00", "to": "14:00"}}, write)
        self.assertEqual([self.a.quiet_now(at(h)) for h in (11, 12, 13, 14)], [False, True, True, False])
        self.hook(events=["bird", "battery"])
        self.assertEqual((self.a.send("bird", {}, at(13)), self.a.send("battery", {}, at(13))), (0, 1))
        self.assertRaises(ValueError, self.a.save, {"quiet": {"from": "25:00"}}, write)

    def test_json_with_signature(self):
        self.hook(secret="s3cret")
        visit = self.seen(JAY)
        (self.data / "snapshots").mkdir(exist_ok=True)
        (self.data / visit["snapshot_path"]).write_bytes(b"\xff\xd8picture")
        self.a.bird(visit)
        head, body = self.wait()[0]  # one alert, although it is both a bird and a new kind
        self.assertEqual(head["X-Roost-Signature"], "sha256=" + hmac.new(b"s3cret", body, hashlib.sha256).hexdigest())
        data = json.loads(body)
        self.assertEqual((data["event"], data["species"], data["link"]), ("new_species", JAY, "https://roost.example.com/#/birds"))
        self.assertTrue(data["picture"].startswith("data:image/jpeg;base64,"))
        self.assertNotIn("_picture", data)

    def test_other_services(self):
        visit = {**self.seen(JAY), "also": [{"species": WREN, "count": 2}]}
        (self.data / "snapshots").mkdir(exist_ok=True)
        (self.data / visit["snapshot_path"]).write_bytes(b"\xff\xd8picture")
        for kind in ("discord", "slack", "ntfy"):
            self.hook(format=kind, events=["bird"])
            self.a.bird(visit)
            self.a.jobs.join()
        discord, slack, ntfy = self.wait(3)
        self.assertIn(b"\xff\xd8picture", discord[1])
        self.assertIn("Blue Jay + Carolina Wren ×2", json.loads(discord[1].split(b"\r\n\r\n")[1].split(b"\r\n")[0])["embeds"][0]["title"])
        self.assertIn("*Blue Jay + Carolina Wren ×2*", json.loads(slack[1])["text"])
        self.assertEqual((ntfy[1], ntfy[0]["Filename"]), (b"\xff\xd8picture", "bird.jpg"))

    def test_tries_again(self):
        alerts.TRIES, was = (0, 0, 0), alerts.TRIES
        self.addCleanup(setattr, alerts, "TRIES", was)
        hook = self.hook()
        self.there.answers = [500, 200]
        self.a._deliver(hook, "motion", {"title": "x", "message": ""}, time.time(), alerts.TRIES)
        self.assertEqual((len(self.there.got), self.a.results[hook["id"]]["ok"]), (2, True))
        self.there.answers = [404, 200]
        self.a._deliver(hook, "motion", {"title": "x", "message": ""}, time.time(), alerts.TRIES)
        self.assertEqual((len(self.there.got), self.a.results[hook["id"]]["ok"]), (3, False))

    def test_the_address_is_not_shown_and_not_lost(self):
        hook = self.hook(secret="s3cret")
        shown = self.a.describe()["webhooks"][0]
        self.assertNotIn("secret-key", json.dumps(shown))
        self.assertTrue(shown["has_secret"])
        self.a.save({"webhooks": [{"id": hook["id"], "url": shown["url"], "name": "Porch"}]}, write)
        again = alerts.Alerts(self.data, self.db).values["webhooks"][0]
        self.assertEqual((again["url"], again["name"], again["secret"]), (self.there.url, "Porch", "s3cret"))
        for bad in ("ftp://x/y", "https://", "javascript:alert(1)", "https://a b/"):
            self.assertRaises(ValueError, self.a.save, {"webhooks": [{"url": bad}]}, write)


class TestServer(Base):
    def test_the_page_and_the_camera(self):
        there = Receiver()
        self.addCleanup(there.close)
        self.pair()
        got = self.admin("/api/alerts", {"webhooks": [{"url": there.url, "events": ["camera", "battery"]}]})[1]
        hook = got["webhooks"][0]["id"]
        self.assertTrue(self.admin("/api/alerts/test", {"id": hook})[1]["ok"])
        self.assertEqual(self.admin("/api/alerts", {"webhooks": [{"url": "nowhere"}]})[0], 400)
        self.state.camera.called({"agent": "3.5"}, False)
        self.state.watch_cameras()
        self.state.camera.seen -= 7200
        self.state.watch_cameras()
        self.state.watch_cameras()
        self.state.camera.called({"agent": "3.5"}, False)
        self.state.watch_cameras()
        self.state.alerts.jobs.join()
        self.assertEqual([json.loads(b)["title"] for _, b in there.got], ["Hello from Roost", "Bird Feeder is gone", "Bird Feeder is back"])


class TestDisk(Base):
    def test_a_full_disk_is_told_once(self):
        from types import SimpleNamespace
        sent = []
        self.state.alerts.send = lambda event, about, *a, **k: sent.append(event)
        with mock.patch("server.shutil.disk_usage", side_effect=[SimpleNamespace(free=int(gb * 1e9)) for gb in (9, 1.5, 1.4, 3, 1.5, 9, 1)]):
            for _ in range(7):
                self.state.watch_disk()
        self.assertEqual(sent, ["disk", "disk"])
        self.assertEqual([e["free_mb"] for e in self.state.events if e["event"] == "disk_low"], [1430, 953])


if __name__ == "__main__":
    unittest.main()
