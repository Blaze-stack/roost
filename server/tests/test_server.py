#!/usr/bin/env python3
import importlib.util
import json
import socket
import struct
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from urllib import request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server


def http_json(url, data=None, method=None):
    body = None if data is None else json.dumps(data).encode()
    req = request.Request(url, data=body, method=method or ("POST" if body else "GET"))
    if body is not None:
        req.add_header("Content-Type", "application/json")
    with request.urlopen(req, timeout=5) as resp:
        return resp.status, json.loads(resp.read().decode())


class FakeMqttBroker(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(1)
        self.port = self.sock.getsockname()[1]
        self.messages = []
        self.ready = threading.Event()

    def run(self):
        self.ready.set()
        conn, _ = self.sock.accept()
        conn.settimeout(3)
        try:
            # CONNECT
            self._read_packet(conn)
            conn.sendall(bytes([0x20, 0x02, 0x00, 0x00]))
            deadline = time.time() + 3
            while time.time() < deadline:
                pkt = self._read_packet(conn)
                if not pkt:
                    break
                if pkt[0] >> 4 == 3:
                    topic, payload = self._parse_publish(pkt)
                    self.messages.append((topic, payload))
        except Exception:
            pass
        finally:
            conn.close()

    def _read_packet(self, conn):
        hdr = conn.recv(1)
        if not hdr:
            return b""
        multiplier = 1
        length = 0
        while True:
            b = conn.recv(1)
            if not b:
                return b""
            length += (b[0] & 127) * multiplier
            if not (b[0] & 128):
                break
            multiplier *= 128
        body = b""
        while len(body) < length:
            chunk = conn.recv(length - len(body))
            if not chunk:
                break
            body += chunk
        rl = bytearray()
        n = length
        while True:
            byte = n % 128
            n //= 128
            if n:
                byte |= 0x80
            rl.append(byte)
            if not n:
                break
        return hdr + bytes(rl) + body

    def _parse_publish(self, pkt):
        # skip fixed header + remaining length
        i = 1
        while pkt[i] & 128:
            i += 1
        i += 1
        tlen = struct.unpack("!H", pkt[i:i+2])[0]
        i += 2
        topic = pkt[i:i+tlen].decode()
        payload = pkt[i+tlen:]
        return topic, payload


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = server.load_config()
        self.cfg["data_dir"] = self.tmp.name
        self.cfg["http_host"] = "127.0.0.1"
        self.cfg["http_port"] = 0
        self.cfg["mqtt_host"] = ""
        self.cfg["enable_hls"] = False
        self.httpd, self.state = server.make_server(self.cfg)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.tmp.cleanup()

    def test_health_and_dashboard(self):
        status, body = http_json(self.base + "/healthz")
        self.assertEqual(status, 200)
        self.assertTrue(body["ok"])
        with request.urlopen(self.base + "/", timeout=5) as resp:
            html = resp.read().decode()
        self.assertIn("Roost", html)

    def test_pir_battery_event(self):
        status, body = http_json(self.base + "/api/events", {
            "event": "pir",
            "battery": 42,
            "charging": True,
            "rssi": -61,
            "wakeup": "pir",
        })
        self.assertEqual(status, 200)
        self.assertTrue(body["status"]["motion"])
        self.assertEqual(body["status"]["battery"], 42)
        self.assertEqual(body["status"]["rssi"], -61)
        status, body = http_json(self.base + "/api/status")
        self.assertEqual(body["status"]["charging"], True)
        kinds = [e["event"] for e in body["events"]]
        self.assertIn("pir", kinds)
        # A new visit is logged too. The alert comes when the bird has its name, unless there is no classifier.
        self.assertEqual(kinds[-1], "bird_visit")
        self.assertEqual(body["events"][-1]["alert"], None if Path(server.__file__).with_name("models").joinpath("birds.tflite").is_file() and importlib.util.find_spec("numpy") else "birds")

    def test_snapshot_upload_and_fetch(self):
        jpeg = b"\xff\xd8\xff\xd9"
        req = request.Request(self.base + "/api/snapshot", data=jpeg, method="POST")
        with request.urlopen(req, timeout=5) as resp:
            body = json.loads(resp.read().decode())
        self.assertTrue(body["ok"])
        with request.urlopen(self.base + "/snapshot.jpg", timeout=5) as resp:
            self.assertEqual(resp.read(), jpeg)

    def test_bad_json(self):
        req = request.Request(self.base + "/api/events", data=b"{", method="POST")
        try:
            request.urlopen(req, timeout=5)
            self.fail("expected error")
        except Exception as exc:
            self.assertIn("400", str(exc))


class MqttTests(unittest.TestCase):
    def test_discovery_publish(self):
        broker = FakeMqttBroker()
        broker.start()
        broker.ready.wait(2)
        tmp = tempfile.TemporaryDirectory()
        cfg = server.load_config()
        cfg["data_dir"] = tmp.name
        cfg["mqtt_host"] = "127.0.0.1"
        cfg["mqtt_port"] = broker.port
        cfg["camera_name"] = "birdfeeder"
        state = server.State(cfg)
        n = state.publish_discovery()
        state.record_event({"event": "pir", "battery": 15, "charging": True, "rssi": -55})
        time.sleep(0.4)
        topics = [t for t, _ in broker.messages]
        self.assertGreaterEqual(n, 5)
        self.assertTrue(any(t.startswith("homeassistant/") and t.endswith("/config") for t in topics))
        self.assertTrue(any(t.endswith("/battery") for t in topics))
        tmp.cleanup()


class ConfigTests(unittest.TestCase):
    def test_yaml_and_env(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "config.yaml"
            p.write_text("http_port: 9000\ncamera_name: feeder\nenable_hls: false\n", encoding="utf-8")
            cfg = server.load_config(str(p))
            self.assertEqual(cfg["http_port"], 9000)
            self.assertEqual(cfg["camera_name"], "feeder")
            self.assertFalse(cfg["enable_hls"])


if __name__ == "__main__":
    unittest.main()
