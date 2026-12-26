#!/usr/bin/env python3
"""Tests for Roost's Home Assistant API bridge."""
import json
import py_compile
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

SERVER_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVER_DIR))

import importlib.util  # noqa: E402

_spec = importlib.util.spec_from_file_location("roost_server", SERVER_DIR / "server.py")
server = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(server)
from db import VisitDB  # noqa: E402
from ha_api import HomeAssistantBridge, build_ha_discovery_payloads  # noqa: E402

COMPONENT_DIR = SERVER_DIR.parent / "homeassistant" / "custom_components" / "roost"


def decode(result):
    code, ctype, body = result
    return code, ctype, json.loads(body.decode("utf-8"))


class FakeMqtt:
    def __init__(self, enabled=True):
        self.enabled = enabled
        self.published = []

    def publish(self, topic, payload, retain=False):
        self.published.append((topic, payload, retain))
        return True


class WebhookReceiver(BaseHTTPRequestHandler):
    received = []

    def log_message(self, *args):
        return

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n)
        WebhookReceiver.received.append({
            "path": self.path,
            "auth": self.headers.get("Authorization"),
            "body": json.loads(body.decode()),
        })
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"{}")


class HAApiTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name)
        cfg = dict(server.DEFAULTS)
        cfg.update({
            "data_dir": str(self.data),
            "camera_name": "birdfeeder",
            "mqtt_prefix": "roost",
            "discovery_prefix": "homeassistant",
            "mqtt_host": "",
        })
        self.state = server.State(cfg)
        self.state.mqtt = FakeMqtt(enabled=False)
        self.db = self.state.db
        self.bridge = HomeAssistantBridge(self.state, self.db, self.state.cfg, self.data)

    def tearDown(self):
        self.tmp.cleanup()

    # ------------------------------------------------------------- state
    def test_state_payload_shape(self):
        self.state.record_event({
            "event": "status", "batteryLevel": 77, "isCharging": 1, "chargingMode": 2,
            "isSolar": True, "solar_voltage": 5.2, "rssi": -61,
            "sdCard": {"total": 30000, "used": 1000, "free": 29000},
        })
        self.db.create_visit(species="Northern Cardinal", confidence=0.9, snapshot_path="snapshots/a.jpg", status="identified")
        self.db.create_visit(species="Blue Jay", confidence=0.5, status="pending")
        code, ctype, data = decode(self.bridge.handle("GET", "/api/ha/state"))
        self.assertEqual(code, 200)
        self.assertEqual(ctype, "application/json")
        cam = data["camera"]
        for key in ("name", "online", "battery_level", "is_charging", "charging_mode", "is_solar",
                    "solar_voltage", "wifi_rssi", "dormancy_active", "sd_used_mb", "sd_free_mb",
                    "sd_total_mb", "last_seen", "rtsp_url", "hls_url", "snapshot_url"):
            self.assertIn(key, cam)
        self.assertEqual(cam["name"], "birdfeeder")
        self.assertTrue(cam["online"])
        self.assertEqual(cam["battery_level"], 77)
        self.assertTrue(cam["is_charging"])
        self.assertTrue(cam["is_solar"])
        self.assertEqual(cam["solar_voltage"], 5.2)
        self.assertEqual(cam["wifi_rssi"], -61)
        self.assertEqual(cam["sd_free_mb"], 29000)
        self.assertEqual(cam["snapshot_url"], "/snapshot/latest.jpg")
        settings = data["settings"]
        for key in ("sleep", "power", "pir", "audio", "image", "applied_to_camera"):
            self.assertIn(key, settings)
        self.assertFalse(settings["applied_to_camera"])
        birds = data["birds"]
        self.assertEqual(birds["today_visits"], 2)
        self.assertEqual(birds["today_species_count"], 2)
        # Pending review = unverified and not empty, including identified-but-unconfirmed visits.
        self.assertEqual(birds["pending_review_count"], 2)
        self.assertEqual(birds["last_visit"]["species"], "Blue Jay")
        for key in ("id", "timestamp", "species", "confidence", "verified", "snapshot_url"):
            self.assertIn(key, birds["last_visit"])
        self.assertEqual(len(birds["top_species_today"]), 2)
        self.assertEqual(set(data["integrations"]) >= {"mqtt_configured", "webhook_enabled", "server_version"}, True)
        self.assertFalse(data["integrations"]["mqtt_configured"])

    def test_state_offline_when_never_seen(self):
        _, _, data = decode(self.bridge.handle("GET", "/api/ha/state"))
        self.assertFalse(data["camera"]["online"])
        self.assertIsNone(data["camera"]["last_seen"])
        self.assertIsNone(data["birds"]["last_visit"])

    def test_snapshot_alias(self):
        code, _, _ = self.bridge.handle("GET", "/snapshot/latest.jpg")
        self.assertEqual(code, 404)
        (self.data / "snapshots" / "x.jpg").write_bytes(b"\xff\xd8\xffdata")
        code, ctype, body = self.bridge.handle("GET", "/snapshot/latest.jpg")
        self.assertEqual((code, ctype), (200, "image/jpeg"))
        self.assertTrue(body.startswith(b"\xff\xd8"))

    # ------------------------------------------------------------ config
    def test_config_roundtrip_and_secret_masking(self):
        code, _, cfg = decode(self.bridge.handle("GET", "/api/ha/config"))
        self.assertEqual(code, 200)
        self.assertFalse(cfg["has_mqtt_password"])
        self.assertFalse(cfg["has_webhook_token"])
        self.assertNotIn("mqtt_password", cfg)
        self.assertNotIn("webhook_token", cfg)

        update = {
            "webhook_url": "http://ha.example.invalid:8123/api/webhook/roost",
            "webhook_enabled": True,
            "webhook_events": ["bird_visit", "low_battery"],
            "webhook_token": "hook-secret-value",
            "low_battery_threshold": 15,
            "mqtt_host": "broker.example.invalid",
            "mqtt_port": 1884,
            "mqtt_user": "ha",
            "mqtt_password": "mqtt-secret-value",
            "mqtt_prefix": "roost",
            "discovery_prefix": "homeassistant",
        }
        code, _, resp = decode(self.bridge.handle("PUT", "/api/ha/config", json.dumps(update)))
        self.assertEqual(code, 200)
        self.assertTrue(resp["ok"])
        saved = resp["config"]
        self.assertTrue(saved["has_mqtt_password"])
        self.assertTrue(saved["has_webhook_token"])
        self.assertEqual(saved["mqtt_port"], 1884)
        self.assertEqual(saved["low_battery_threshold"], 15)

        raw = (self.data / "ha_config.json").read_text()
        self.assertIn("mqtt-secret-value", raw)
        code, _, cfg = decode(self.bridge.handle("GET", "/api/ha/config"))
        blob = json.dumps(cfg)
        self.assertNotIn("mqtt-secret-value", blob)
        self.assertNotIn("hook-secret-value", blob)
        self.assertNotIn("mqtt_password", cfg)

        # Omitting secrets keeps them; empty string clears.
        self.bridge.handle("PUT", "/api/ha/config", json.dumps({"mqtt_user": "other"}))
        self.assertTrue(self.bridge.ha_config()["mqtt_password"] == "mqtt-secret-value")
        self.bridge.handle("PUT", "/api/ha/config", json.dumps({"mqtt_password": ""}))
        _, _, cfg = decode(self.bridge.handle("GET", "/api/ha/config"))
        self.assertFalse(cfg["has_mqtt_password"])

        # Persisted across instances.
        again = HomeAssistantBridge(self.state, self.db, self.state.cfg, self.data)
        self.assertEqual(again.ha_config()["mqtt_user"], "other")
        self.assertTrue(again.public_config()["webhook_enabled"])

    def test_config_validation(self):
        for bad in (
            {"low_battery_threshold": 150},
            {"mqtt_port": 0},
            {"webhook_url": "ftp://example.invalid"},
            {"webhook_events": ["nope"]},
            {"unknown_key": 1},
            {"webhook_enabled": "maybe"},
        ):
            code, _, resp = decode(self.bridge.handle("PUT", "/api/ha/config", json.dumps(bad)))
            self.assertEqual(code, 400, bad)
            self.assertFalse(resp["ok"])
        code, _, _ = decode(self.bridge.handle("PUT", "/api/ha/config", b"{not json"))
        self.assertEqual(code, 400)
        code, _, _ = decode(self.bridge.handle("DELETE", "/api/ha/config"))
        self.assertEqual(code, 405)
        code, _, _ = decode(self.bridge.handle("GET", "/api/ha/nope"))
        self.assertEqual(code, 404)

    # ----------------------------------------------------------- command
    def test_commands_update_settings(self):
        cases = [
            ("white_light", True, lambda s: s["settings"]["white_light"] is True),
            ("white_light", False, lambda s: s["settings"]["white_light"] is False),
            ("magic_pix", True, lambda s: s["settings"]["magic_pix"] is True),
            ("dormancy_enabled", False, lambda s: s["settings"]["sleep"]["dormancyPlanSwitch"] is False),
            ("charge_auto_power_on", True, lambda s: s["settings"]["power"]["chargeAutoPowerOnSwitch"] is True),
            ("pir_sensitivity", "high", lambda s: s["settings"]["pir"]["pirSensitivity"] == "high"),
            ("pir_sensitivity", "medium", lambda s: s["settings"]["pir"]["pirSensitivity"] == "mid" and s["settings"]["pir_sensitivity"] == "medium"),
            ("pir_sensitivity", "low", lambda s: s["settings"]["pir"]["pirSensitivity"] == "low"),
            ("audible_alarm", "trigger", lambda s: s["settings"]["audible_alarm"] is True),
            ("audible_alarm", "stop", lambda s: s["settings"]["audible_alarm"] is False),
            ("record_snapshot", None, lambda s: s["settings"]["snapshot_requested"] is not None),
            ("publish_discovery", None, lambda s: True),
        ]
        for command, value, check in cases:
            body = {"command": command}
            if value is not None:
                body["value"] = value
            code, _, resp = decode(self.bridge.handle("POST", "/api/ha/command", json.dumps(body)))
            self.assertEqual(code, 200, (command, value, resp))
            self.assertTrue(resp["ok"])
            self.assertEqual(resp["command"], command)
            self.assertFalse(resp["applied_to_camera"])
            self.assertTrue(check(resp["state"]), (command, value, resp["state"]["settings"]))
        # Settings persisted to settings.json through State.update_settings.
        saved = json.loads((self.data / "settings.json").read_text())
        self.assertEqual(saved["pir"]["pirSensitivity"], "low")
        self.assertTrue((self.data / "ha_controls.json").is_file())

    def test_command_errors(self):
        for bad in ({"command": "self_destruct"}, {"command": "pir_sensitivity", "value": "ultra"},
                    {"command": "white_light", "value": "maybe"}, {}, {"command": "audible_alarm", "value": "loud"}):
            code, _, resp = decode(self.bridge.handle("POST", "/api/ha/command", json.dumps(bad)))
            self.assertEqual(code, 400, bad)
            self.assertFalse(resp["ok"])

    # ----------------------------------------------------------- webhook
    def test_webhook_emission_mocked(self):
        self.bridge.update_config({"webhook_url": "http://ha.example.invalid/api/webhook/x", "webhook_enabled": True,
                                   "webhook_token": "tok"})
        captured = {}

        class Resp:
            status = 200
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False
            def getcode(self):
                return 200

        def fake_urlopen(req, timeout=None):
            captured["url"] = req.full_url
            captured["body"] = json.loads(req.data.decode())
            captured["auth"] = req.get_header("Authorization")
            captured["timeout"] = timeout
            return Resp()

        with mock.patch("ha_api.urllib.request.urlopen", side_effect=fake_urlopen):
            result = self.bridge.emit_webhook("bird_visit", {"species": "Blue Jay"})
        self.assertTrue(result["ok"])
        self.assertEqual(captured["url"], "http://ha.example.invalid/api/webhook/x")
        self.assertEqual(captured["body"]["event_type"], "bird_visit")
        self.assertEqual(captured["body"]["data"]["species"], "Blue Jay")
        self.assertEqual(captured["auth"], "Bearer tok")
        self.assertLessEqual(captured["timeout"], 10)

        # Disabled event is skipped without a network call.
        with mock.patch("ha_api.urllib.request.urlopen", side_effect=AssertionError("should not call")):
            skipped = self.bridge.emit_webhook("camera_offline", {})
        self.assertFalse(skipped["sent"])

        # Network failure never raises.
        with mock.patch("ha_api.urllib.request.urlopen", side_effect=OSError("down")):
            failed = self.bridge.emit_webhook("motion", {})
            code, _, resp = decode(self.bridge.handle("POST", "/api/ha/test-webhook", b"{}"))
        self.assertFalse(failed["ok"])
        self.assertEqual(code, 502)
        self.assertFalse(resp["ok"])

    def test_webhook_real_local_receiver_and_low_battery(self):
        WebhookReceiver.received = []
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), WebhookReceiver)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            port = httpd.server_address[1]
            self.bridge.update_config({
                "webhook_url": f"http://127.0.0.1:{port}/api/webhook/roost",
                "webhook_enabled": True,
                "low_battery_threshold": 20,
            })
            code, _, resp = decode(self.bridge.handle("POST", "/api/ha/test-webhook"))
            self.assertEqual(code, 200)
            self.assertTrue(resp["ok"])
            self.bridge.notify_event({"event": "pir"})
            self.bridge.notify_event({"event": "status", "battery": 12})
            self.bridge.notify_event({"event": "status", "battery": 11})  # latched, no repeat
            visit = self.db.create_visit(species="Tufted Titmouse", snapshot_path="snapshots/t.jpg")
            self.bridge.notify_visit(visit)
            time.sleep(0.05)
        finally:
            httpd.shutdown()
            httpd.server_close()
        kinds = [r["body"]["event_type"] for r in WebhookReceiver.received]
        self.assertEqual(kinds, ["test", "motion", "low_battery", "bird_visit"])
        self.assertEqual(WebhookReceiver.received[-1]["body"]["data"]["species"], "Tufted Titmouse")

    def test_test_webhook_without_url(self):
        code, _, resp = decode(self.bridge.handle("POST", "/api/ha/test-webhook"))
        self.assertEqual(code, 502)
        self.assertIn("not configured", resp["error"])

    # -------------------------------------------------------------- mqtt
    def test_discovery_payloads(self):
        msgs = build_ha_discovery_payloads("birdfeeder", "roost", "homeassistant")
        topics = [m["topic"] for m in msgs]
        self.assertEqual(len(topics), len(set(topics)))
        for m in msgs:
            self.assertTrue(m["topic"].startswith("homeassistant/"))
            self.assertTrue(m["topic"].endswith("/config"))
            self.assertTrue(m["retain"])
            self.assertTrue(m["payload"]["unique_id"].startswith("roost_birdfeeder_"))
            json.dumps(m["payload"])
        joined = " ".join(topics)
        for needle in ("last_bird_species", "today_bird_visits", "pending_bird_reviews", "battery", "snapshot"):
            self.assertIn(needle, joined)
        commands = {m["payload"].get("command_topic") for m in msgs if m["payload"].get("command_topic")}
        for cmd in ("white_light", "magic_pix", "dormancy_enabled", "charge_auto_power_on",
                    "pir_sensitivity", "audible_alarm", "record_snapshot", "publish_discovery"):
            self.assertIn(f"roost/birdfeeder/set/{cmd}", commands)
        components = {t.split("/")[1] for t in topics}
        self.assertTrue({"sensor", "binary_sensor", "camera", "switch", "select", "button"} <= components)
        code, _, data = decode(self.bridge.handle("GET", "/api/ha/discovery"))
        self.assertEqual(code, 200)
        self.assertEqual(len(data["messages"]), len(msgs))

    def test_mqtt_commands_bidirectional(self):
        mqtt = FakeMqtt(enabled=True)
        self.state.mqtt = mqtt
        result = self.bridge.handle_mqtt_command("roost/birdfeeder/set/white_light", b"ON")
        self.assertTrue(result["ok"])
        self.assertTrue(self.state.settings["image"]["whiteLight"])
        result = self.bridge.handle_mqtt_command("roost/birdfeeder/set/pir_sensitivity", "low")
        self.assertEqual(result["detail"]["value"], "low")
        result = self.bridge.handle_mqtt_command(
            "roost/birdfeeder/command", json.dumps({"command": "magic_pix", "value": True}))
        self.assertTrue(result["ok"])
        result = self.bridge.handle_mqtt_command("roost/birdfeeder/set/audible_alarm", b"PRESS")
        self.assertTrue(result["ok"])
        bad = self.bridge.handle_mqtt_command("roost/birdfeeder/set/unknown", b"ON")
        self.assertFalse(bad["ok"])
        self.assertIsNone(self.bridge.handle_mqtt_command("roost/birdfeeder/battery", b"50"))

        topics = [t for t, _, _ in mqtt.published]
        self.assertIn("roost/birdfeeder/white_light", topics)
        self.assertIn("roost/birdfeeder/command/result", topics)
        self.assertIn("roost/birdfeeder/magic_pix", topics)
        states = {t: p for t, p, _ in mqtt.published}
        self.assertEqual(states["roost/birdfeeder/pir_sensitivity"], "low")

        detail = self.bridge.execute_command("publish_discovery")["detail"]
        self.assertGreater(detail["published"], 0)
        self.assertTrue(any(t.endswith("/roost_last_bird_species/config") for t, _, _ in mqtt.published))
        self.assertEqual(self.bridge.command_topics(), ["roost/birdfeeder/command", "roost/birdfeeder/set/#"])

    def test_publish_discovery_without_mqtt(self):
        result = self.bridge.execute_command("publish_discovery")
        self.assertEqual(result["detail"]["published"], 0)

    # ---------------------------------------------------- component syntax
    def test_custom_component_compiles(self):
        files = sorted(COMPONENT_DIR.rglob("*.py"))
        self.assertGreaterEqual(len(files), 10)
        names = {f.name for f in files}
        for required in ("__init__.py", "const.py", "config_flow.py", "coordinator.py", "camera.py",
                         "sensor.py", "binary_sensor.py", "switch.py", "select.py", "button.py"):
            self.assertIn(required, names)
        with tempfile.TemporaryDirectory() as out:
            for f in files:
                py_compile.compile(str(f), cfile=str(Path(out) / (f.stem + ".pyc")), doraise=True)
        for jf in ("manifest.json", "strings.json", "translations/en.json"):
            json.loads((COMPONENT_DIR / jf).read_text())
        manifest = json.loads((COMPONENT_DIR / "manifest.json").read_text())
        self.assertEqual(manifest["domain"], "roost")
        self.assertTrue(manifest["config_flow"])
        hacs = json.loads((SERVER_DIR.parent / "hacs.json").read_text())
        self.assertEqual(hacs["name"], "Roost")


if __name__ == "__main__":
    unittest.main()
