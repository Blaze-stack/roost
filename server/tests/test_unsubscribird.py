#!/usr/bin/env python3
import json
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib import request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server
from test_server import FakeMqttBroker


class FakeUnsub(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        return

    def do_GET(self):
        if self.path.startswith("/healthz"):
            body = {"ok": True, "version": "0.31.0"}
        elif self.path.startswith("/api/public/day"):
            body = {
                "day": "2026-12-26",
                "counts": {"Northern Cardinal": 2, "White-crowned Sparrow": 1},
                "visits": [
                    {"trace_id": "abc123", "ts": 1, "species": "Northern Cardinal", "also": [], "clip": "/clips/abc123/x.mp4"}
                ],
            }
        else:
            self.send_response(404)
            self.end_headers()
            return
        raw = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


def start_fake():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), FakeUnsub)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return httpd


def get_json(url):
    with request.urlopen(url, timeout=5) as resp:
        return resp.status, json.loads(resp.read().decode())


class UnsubTests(unittest.TestCase):
    def setUp(self):
        self.fake = start_fake()
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = server.load_config()
        self.cfg["data_dir"] = self.tmp.name
        self.cfg["http_host"] = "127.0.0.1"
        self.cfg["http_port"] = 0
        self.cfg["mqtt_host"] = ""
        self.cfg["enable_hls"] = False
        self.cfg["admin_token"] = ""
        self.cfg["unsubscribird_url"] = f"http://127.0.0.1:{self.fake.server_address[1]}"
        self.cfg["unsubscribird_forward"] = False
        self.httpd, self.state = server.make_server(self.cfg)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.fake.shutdown()
        self.fake.server_close()
        self.tmp.cleanup()

    def test_status_visits_and_dashboard(self):
        status, body = get_json(self.base + "/api/unsubscribird/status")
        self.assertEqual(status, 200)
        self.assertTrue(body["reachable"])
        self.assertEqual(body["health"]["version"], "0.31.0")
        self.assertFalse(body["config"]["forward"])
        self.assertEqual(body["config"]["bridge_topic"], "vicohome_mqtt")
        self.assertEqual(body["visits"][0]["species"], "Northern Cardinal")
        self.assertEqual(body["link"], "")
        status, visits = get_json(self.base + "/api/unsubscribird/visits")
        self.assertEqual(visits["counts"]["Northern Cardinal"], 2)
        status, cfg = get_json(self.base + "/api/unsubscribird/config")
        self.assertFalse(cfg["forward"])
        with request.urlopen(self.base + "/", timeout=8) as resp:
            html = resp.read().decode()
        self.assertIn("Roost", html)
        self.assertIn('id="side-tabs"', html)
        self.assertIn("/static/app.js", html)
        self.assertIn("Roost", html)

    def test_forward_disabled_does_not_publish(self):
        clip = b"\x00\x00\x00\x18ftypmp42"
        req = request.Request(self.base + "/api/clip", data=clip, method="POST")
        with request.urlopen(req, timeout=5) as resp:
            body = json.loads(resp.read().decode())
        self.assertTrue(body["ok"])
        self.assertFalse(body["unsubscribird"]["forwarded"])
        self.assertIn("disabled", body["unsubscribird"]["reason"])

    def test_visit_payload_shape(self):
        rec = self.state.unsub.build_visit({
            "trace_id": "trace_1",
            "timestamp": 1798307850,
            "bird": "Unidentified",
            "clip_url": "http://example/clip.mp4",
        })
        self.assertEqual(rec["trace_id"], "trace_1")
        self.assertIn("timestamp", rec)
        self.assertIn("time", rec)
        self.assertNotIn("clip_url", rec)
        rec = self.state.unsub.build_visit({"trace_id": "trace_2", "clip_url": "/local/vicohome/trace_2.mp4"})
        self.assertEqual(rec["clip_url"], "/local/vicohome/trace_2.mp4")


class ForwardMqttTests(unittest.TestCase):
    def test_enabled_forward_publishes_bridge_topics(self):
        broker = FakeMqttBroker()
        broker.start()
        broker.ready.wait(2)
        tmp = tempfile.TemporaryDirectory()
        cfg = server.load_config()
        cfg["data_dir"] = tmp.name
        cfg["mqtt_host"] = "127.0.0.1"
        cfg["mqtt_port"] = broker.port
        cfg["unsubscribird_forward"] = True
        cfg["unsubscribird_serial"] = "serial1"
        cfg["unsubscribird_bridge_topic"] = "vicohome_mqtt"
        state = server.State(cfg)
        result = state.unsub.forward(
            {"trace_id": "visit99", "timestamp": 1798307850, "bird": "Unidentified"},
            snapshot=b"\xff\xd8\xff\xd9",
            clip_name="visit99.mp4",
        )
        self.assertTrue(result["forwarded"])
        self.assertIn("vicohome_mqtt/serial1/last", result["topics"])
        self.assertIn("vicohome_mqtt/serial1/image", result["topics"])
        again = state.unsub.forward({"trace_id": "visit99"})
        self.assertFalse(again["forwarded"])
        self.assertEqual(again["reason"], "already forwarded")
        import time
        time.sleep(0.4)
        topics = [t for t, _ in broker.messages]
        self.assertIn("vicohome_mqtt/serial1/last", topics)
        payloads = [p for t, p in broker.messages if t.endswith("/last")]
        self.assertTrue(payloads)
        rec = json.loads(payloads[0].decode())
        self.assertEqual(rec["trace_id"], "visit99")
        self.assertIn("timestamp", rec)
        tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
