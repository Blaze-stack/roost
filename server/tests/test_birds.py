#!/usr/bin/env python3
import json
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock
from pathlib import Path
from urllib import request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server
from bird_id import BirdIdentifier
from db import VisitDB

JPEG = bytes.fromhex(
    "ffd8ffe000104a46494600010100000100010000"
    "ffdb004300080606070605080707070909080a0c140d0c0b0b0c191213"
    "0f141d1a1f1e1d1a1c1c20242e2720222c231c1c2837292c30313434341f"
    "27393d38323c2e333432ffc0000b080001000101011100ffc40014100100"
    "00000000000000000000000000000000ffda0008010100003f00d2cf20ffd9"
)


def call(url, data=None, method=None, headers=None, raw=False):
    body = data if raw else (None if data is None else json.dumps(data).encode())
    req = request.Request(url, data=body, method=method or ("POST" if body is not None else "GET"))
    if headers:
        for k, v in headers.items():
            req.add_header(k, v)
    elif body is not None and not raw:
        req.add_header("Content-Type", "application/json")
    with request.urlopen(req, timeout=5) as resp:
        payload = resp.read()
        ctype = resp.headers.get("Content-Type", "")
        if "json" in ctype:
            return resp.status, json.loads(payload.decode())
        return resp.status, payload


class BirdLogTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        cfg = server.load_config()
        cfg["data_dir"] = self.tmp.name
        cfg["http_host"] = "127.0.0.1"
        cfg["http_port"] = 0
        cfg["mqtt_host"] = ""
        cfg["bird_backend"] = "pending"
        cfg["unsubscribird_url"] = ""
        cfg["unsubscribird_forward"] = False
        self.httpd, self.state = server.make_server(cfg)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.tmp.cleanup()

    @mock.patch("bird_look.available", return_value=False)
    def test_pending_backend_does_not_crash(self, _without):
        ident = BirdIdentifier({"bird_backend": "auto"})
        result = ident.identify(JPEG)
        self.assertEqual(result["status"], "pending")
        self.assertIsNone(result["species"])
        status = ident.status()
        self.assertEqual(status["active"], "pending")
        self.assertIn("pending", status["supports"])

    def test_snapshot_creates_visit_and_correction(self):
        status, body = call(self.base + "/api/snapshot", JPEG, raw=True, headers={"Content-Type": "image/jpeg"})
        self.assertEqual(status, 200)
        self.assertTrue(body["visit"]["id"])
        visit_id = body["visit"]["id"]
        deadline = time.time() + 3
        visit = None
        while time.time() < deadline:
            _, got = call(self.base + f"/api/birds/visits/{visit_id}")
            visit = got["visit"]
            if visit["status"] != "pending" or visit["backend"]:
                break
            time.sleep(0.05)
        self.assertEqual(visit["status"], "pending")
        self.assertTrue(visit["snapshot_path"].startswith("snapshots/"))

        status, patched = call(
            self.base + f"/api/birds/visits/{visit_id}",
            {"species": "Northern Cardinal", "verified": True, "notes": "male"},
            method="PATCH",
        )
        self.assertEqual(status, 200)
        self.assertEqual(patched["visit"]["species"], "Northern Cardinal")
        self.assertTrue(patched["visit"]["verified"])
        self.assertEqual(patched["visit"]["notes"], "male")

        _, summary = call(self.base + "/api/birds/summary")
        names = [row["species"] for row in summary["today"]["species"]]
        self.assertIn("Northern Cardinal", names)
        self.assertEqual(summary["classifier"]["active"], "pending")

        _, species = call(self.base + "/api/birds/species")
        self.assertTrue(any(row["species"] == "Northern Cardinal" for row in species["observed"]))

        status, empty = call(
            self.base + f"/api/birds/visits/{visit_id}",
            {"empty": True},
            method="PATCH",
        )
        self.assertTrue(empty["visit"]["empty"])
        _, summary = call(self.base + "/api/birds/summary")
        names = [row["species"] for row in summary["all_time"]["species"]]
        self.assertNotIn("Northern Cardinal", names)

    def test_motion_event_creates_visit(self):
        status, body = call(self.base + "/api/event", {"event": "bird", "camera": "birdfeeder"})
        self.assertEqual(status, 200)
        self.assertIsNotNone(body["visit"])
        _, visits = call(self.base + "/api/birds/visits")
        self.assertGreaterEqual(len(visits["visits"]), 1)

    def test_identify_upload_pending(self):
        status, body = call(
            self.base + "/api/birds/identify",
            JPEG,
            raw=True,
            headers={"Content-Type": "image/jpeg"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(body["result"]["status"], "pending")

    def test_clip_creates_visit(self):
        status, body = call(self.base + "/api/clip", b"not-a-real-mp4", raw=True, headers={"Content-Type": "video/mp4"})
        self.assertEqual(status, 200)
        self.assertTrue(body["visit"]["clip_path"].startswith("clips/"))

    def test_dashboard_is_roost(self):
        status, html = call(self.base + "/")
        self.assertEqual(status, 200)
        text = html.decode()
        self.assertIn("Roost", text)
        self.assertIn('id="side-tabs"', text)
        self.assertIn('id="bottomnav"', text)
        self.assertIn("/static/app.js", text)
        db = Path(self.tmp.name) / "roost.sqlite3"
        self.assertTrue(db.is_file())


class DbUnitTests(unittest.TestCase):
    def test_summary_windows(self):
        tmp = tempfile.TemporaryDirectory()
        db = VisitDB(Path(tmp.name) / "roost.sqlite3", "UTC")
        db.create_visit(camera="feeder", species="Blue Jay", status="identified", source="test")
        summary = db.summary()
        self.assertEqual(summary["all_time"]["species"][0]["species"], "Blue Jay")
        tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
