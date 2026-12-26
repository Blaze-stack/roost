"""Tests for Roost polish: notification settings, sleep/talk commands, and audit fixes."""
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVER_DIR))

import server as srv  # noqa: E402
from db import VisitDB  # noqa: E402


def req(url, data=None, method=None, headers=None, raw=False):
    body = None
    hdrs = dict(headers or {})
    if data is not None:
        if raw:
            body = data
        else:
            body = json.dumps(data).encode()
            hdrs.setdefault("Content-Type", "application/json")
    r = urllib.request.Request(url, data=body, method=method or ("POST" if body is not None else "GET"), headers=hdrs)
    try:
        with urllib.request.urlopen(r, timeout=8) as resp:
            payload = resp.read()
            ctype = resp.headers.get("Content-Type", "")
            return resp.status, (json.loads(payload) if "json" in ctype and payload else payload), resp.headers
    except urllib.error.HTTPError as e:
        payload = e.read()
        try:
            payload = json.loads(payload)
        except Exception:
            pass
        return e.code, payload, e.headers


class ServerCase(unittest.TestCase):
    cfg_extra: dict = {}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        cfg = dict(srv.DEFAULT_CONFIG) if hasattr(srv, "DEFAULT_CONFIG") else {}
        if not cfg:
            cfg = srv.load_config(None) if hasattr(srv, "load_config") else {}
        cfg.update({"data_dir": self.tmp.name, "http_port": 0, "bird_backend": "pending"})
        cfg.update(self.cfg_extra)
        self.state = srv.State(cfg)
        srv.STATE = self.state
        self.httpd = srv.ThreadingHTTPServer(("127.0.0.1", 0), srv.Handler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.tmp.cleanup()


class NotificationSettingsTests(ServerCase):
    def test_defaults_and_state(self):
        st, body, _ = req(self.base + "/api/settings")
        self.assertEqual(st, 200)
        self.assertEqual(body["settings"]["notifications"], {"motion": True, "birds": True, "battery": True, "updatedAt": None})
        st, state, _ = req(self.base + "/api/ha/state")
        self.assertEqual(state["settings"]["notifications"]["birds"], True)

    def test_partial_update_persists_across_restart(self):
        st, body, _ = req(self.base + "/api/settings", {"notifications": {"birds": False}})
        self.assertEqual(st, 200)
        n = body["settings"]["notifications"]
        self.assertFalse(n["birds"])
        self.assertTrue(n["motion"])
        self.assertIsInstance(n["updatedAt"], int)
        again = srv.State(dict(self.state.cfg))
        self.assertFalse(again.settings["notifications"]["birds"])
        st, state, _ = req(self.base + "/api/ha/state")
        self.assertFalse(state["settings"]["notifications"]["birds"])

    def test_rejects_bad_values(self):
        st, _, _ = req(self.base + "/api/settings", {"notifications": {"motion": "maybe"}})
        self.assertEqual(st, 400)
        st, _, _ = req(self.base + "/api/settings", {"notifications": {"updatedAt": 5}})
        self.assertEqual(st, 400)

    def test_only_if_unset_migration(self):
        st, body, _ = req(self.base + "/api/settings", {"notifications": {"motion": False, "onlyIfUnset": True}})
        self.assertEqual(st, 200)
        self.assertFalse(body["settings"]["notifications"]["motion"])
        st, body, _ = req(self.base + "/api/settings", {"notifications": {"motion": True, "birds": False, "onlyIfUnset": True}})
        self.assertEqual(st, 200)
        self.assertFalse(body["settings"]["notifications"]["motion"])
        self.assertTrue(body["settings"]["notifications"]["birds"])

    def test_old_settings_file_without_group_and_bad_group(self):
        path = Path(self.tmp.name) / "settings.json"
        path.write_text(json.dumps({"audio": {"alarmVolume": 30}, "bogus": {"x": 1}, "pir": {"pirSensitivity": "nope"}}))
        s = srv.State(dict(self.state.cfg))
        self.assertEqual(s.settings["audio"]["alarmVolume"], 30)
        self.assertEqual(s.settings["pir"]["pirSensitivity"], "mid")
        self.assertTrue(s.settings["notifications"]["motion"])
        self.assertTrue(path.exists())


class CommandTests(ServerCase):
    def cmd(self, command, value=None):
        payload = {"command": command}
        if value is not None:
            payload["value"] = value
        return req(self.base + "/api/ha/command", payload)

    def test_sleep_aliases(self):
        for name in ("sleep", "sleep_now"):
            st, body, _ = self.cmd(name)
            self.assertEqual(st, 200, body)
            self.assertEqual(body["command"], "sleep_now")
            self.assertFalse(body["applied_to_camera"])
            self.assertEqual(body["delivery"], "recorded_only")
            self.assertIn("not connected", body["message"])
            self.assertFalse(body["state"]["camera"]["dormancy_active"])
            self.assertIsNotNone(body["state"]["controls"]["sleep"]["last_requested_at"])
        st, body, _ = self.cmd("sleep")
        self.assertEqual(body["requested_command"], "sleep")

    def test_talk(self):
        st, body, _ = self.cmd("talk_start")
        self.assertEqual(st, 200, body)
        self.assertEqual(body["command"], "two_way_audio")
        talk = body["state"]["controls"]["talk"]
        self.assertTrue(talk["requested"])
        self.assertFalse(talk["active"])
        self.assertEqual(body["state"]["controls"]["control_link"], "not_connected")
        st, body, _ = self.cmd("talk_stop")
        self.assertFalse(body["state"]["controls"]["talk"]["requested"])
        st, body, _ = self.cmd("two_way_audio", "start")
        self.assertTrue(body["state"]["controls"]["talk"]["requested"])
        st, body, _ = self.cmd("two_way_audio", "bogus")
        self.assertEqual(st, 400)

    def test_talk_request_expires(self):
        self.cmd("talk_start")
        self.state.ha._controls["talk_requested_at"] = int(time.time()) - 120
        st, state, _ = req(self.base + "/api/ha/state")
        self.assertFalse(state["controls"]["talk"]["requested"])

    def test_mqtt_press(self):
        base = self.state.ha.command_topics()[0].rsplit("/", 1)[0]
        res = self.state.ha.handle_mqtt_command(base + "/set/sleep_now", "PRESS")
        self.assertTrue(res["ok"], res)
        res = self.state.ha.handle_mqtt_command(base + "/set/talk_start", "PRESS")
        self.assertTrue(res["ok"], res)
        self.assertTrue(self.state.ha.build_state()["controls"]["talk"]["requested"])

    def test_discovery_has_sleep_button(self):
        st, body, _ = req(self.base + "/api/ha/discovery")
        topics = [m["topic"] for m in body["messages"]]
        self.assertTrue(any("sleep_now" in t for t in topics), topics)

    def test_magic_pix_shared_with_ui_setting(self):
        req(self.base + "/api/settings", {"image": {"nightVisionMode": 1}})
        st, state, _ = req(self.base + "/api/ha/state")
        self.assertTrue(state["settings"]["magic_pix"])
        self.cmd("magic_pix", False)
        st, body, _ = req(self.base + "/api/settings")
        self.assertEqual(int(body["settings"]["image"]["nightVisionMode"]), 0)


class SecurityAndContractTests(ServerCase):
    def test_media_does_not_expose_data_files(self):
        data = Path(self.tmp.name)
        (data / "snapshots").mkdir(exist_ok=True)
        (data / "snapshots" / "a.jpg").write_bytes(b"jpeg")
        (data / "ha_config.json").write_text('{"mqtt_password": "secret"}')
        (data / "shares.json").write_text("[]")
        st, body, _ = req(self.base + "/media/snapshots/a.jpg")
        self.assertEqual(st, 200)
        for name in ("ha_config.json", "roost.sqlite3", "shares.json", "settings.json", "snapshots/../ha_config.json"):
            st, _, _ = req(self.base + "/media/" + name)
            self.assertIn(st, (400, 404), name)

    def test_no_wildcard_cors(self):
        st, _, headers = req(self.base + "/api/status")
        self.assertIsNone(headers.get("Access-Control-Allow-Origin"))

    def test_public_base_url_saved(self):
        st, body, _ = req(self.base + "/api/ha/config", {"webhook_url": "", "public_base_url": "http://roost.local:8787/"}, method="PUT")
        self.assertEqual(st, 200, body)
        self.assertEqual(body["config"]["public_base_url"], "http://roost.local:8787")
        st, state, _ = req(self.base + "/api/ha/state")
        self.assertEqual(state["camera"]["snapshot_url"], "http://roost.local:8787/snapshot/latest.jpg")
        st, _, _ = req(self.base + "/api/ha/config", {"public_base_url": "ftp://x"}, method="PUT")
        self.assertEqual(st, 400)

    def test_status_reports_online(self):
        st, body, _ = req(self.base + "/api/status")
        self.assertFalse(body["status"]["online"])
        req(self.base + "/api/event", {"event": "status"})
        st, body, _ = req(self.base + "/api/status")
        self.assertTrue(body["status"]["online"])

    def test_events_tagged_with_alert(self):
        req(self.base + "/api/event", {"event": "pir"})
        st, body, _ = req(self.base + "/api/events")
        alerts = {e["event"]: e.get("alert") for e in body["events"]}
        self.assertEqual(alerts["pir"], "motion")
        self.assertEqual(alerts.get("bird_visit"), "birds")

    def test_low_battery_alert_once(self):
        req(self.base + "/api/event", {"event": "status", "battery": 15})
        req(self.base + "/api/event", {"event": "status", "battery": 12})
        st, body, _ = req(self.base + "/api/events")
        self.assertEqual(sum(1 for e in body["events"] if e["event"] == "low_battery"), 1)
        req(self.base + "/api/event", {"event": "status", "battery": 80})
        req(self.base + "/api/event", {"event": "status", "battery": 10})
        st, body, _ = req(self.base + "/api/events")
        self.assertEqual(sum(1 for e in body["events"] if e["event"] == "low_battery"), 2)

    def test_shadow_telemetry_does_not_create_visit(self):
        self.state.ingest_shadow("device/shadow", json.dumps({"battery": 50}).encode())
        self.assertEqual(len(self.state.db.list_visits()), 0)


class DeviceTokenTests(ServerCase):
    cfg_extra = {"device_token": "dev-secret"}

    def test_device_token_enforced_without_admin_token(self):
        st, _, _ = req(self.base + "/api/event", {"event": "status"})
        self.assertEqual(st, 401)
        st, _, _ = req(self.base + "/api/event", {"event": "status"}, headers={"X-Device-Token": "dev-secret"})
        self.assertEqual(st, 200)


class DbReviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = VisitDB(Path(self.tmp.name) / "r.sqlite3")

    def tearDown(self):
        self.tmp.cleanup()

    def test_unverify_and_string_false(self):
        v = self.db.create_visit(species="Blue Jay", status="identified")
        self.db.update_visit(v["id"], {"verified": True})
        out = self.db.update_visit(v["id"], {"verified": "false"})
        self.assertFalse(out["verified"])
        self.assertEqual(out["status"], "identified")

    def test_species_on_empty_visit_clears_empty(self):
        v = self.db.create_visit()
        self.db.update_visit(v["id"], {"empty": True})
        out = self.db.update_visit(v["id"], {"species": "Blue Jay"})
        self.assertFalse(out["empty"])
        self.assertEqual(out["species"], "Blue Jay")

    def test_pending_counts_include_identified(self):
        self.db.create_visit(species="Northern Cardinal", status="identified")
        self.db.create_visit()
        done = self.db.create_visit(species="Blue Jay")
        self.db.update_visit(done["id"], {"verified": True})
        self.assertEqual(self.db.summary()["pending_review"], 2)

    def test_notes_patch_does_not_lose_identification(self):
        v = self.db.create_visit()
        self.db.set_identification(v["id"], species="Blue Jay", confidence=0.8, detections=[], status="identified", backend="test")
        out = self.db.update_visit(v["id"], {"notes": "seen"})
        self.assertEqual(out["species"], "Blue Jay")
        self.assertEqual(out["notes"], "seen")


class ReviewFollowupTests(ServerCase):
    def test_magic_pix_command_on_then_ui_off(self):
        req(self.base + "/api/ha/command", {"command": "magic_pix", "value": True})
        st, state, _ = req(self.base + "/api/ha/state")
        self.assertTrue(state["settings"]["magic_pix"])
        req(self.base + "/api/settings", {"image": {"nightVisionMode": 0}})
        st, state, _ = req(self.base + "/api/ha/state")
        self.assertFalse(state["settings"]["magic_pix"])

    def test_bird_visit_does_not_replace_last_event(self):
        req(self.base + "/api/event", {"event": "pir"})
        self.assertEqual(self.state.status.get("last_event"), "pir")

    def test_low_battery_from_battery_level_field(self):
        req(self.base + "/api/event", {"event": "status", "batteryLevel": 10})
        st, body, _ = req(self.base + "/api/events")
        self.assertEqual(sum(1 for e in body["events"] if e["event"] == "low_battery"), 1)

    def test_only_if_unset_must_be_boolean(self):
        st, _, _ = req(self.base + "/api/settings", {"notifications": {"motion": False, "onlyIfUnset": "true"}})
        self.assertEqual(st, 400)

    def test_saved_mqtt_settings_reach_publisher_config(self):
        st, body, _ = req(self.base + "/api/ha/config", {"mqtt_host": "broker.example", "mqtt_port": 1884}, method="PUT")
        self.assertEqual(st, 200, body)
        self.assertEqual(self.state.cfg.get("mqtt_host"), "broker.example")
        self.assertEqual(int(self.state.cfg.get("mqtt_port")), 1884)
        # Saving an unrelated key later must not re-freeze anything unexpected.
        self.assertIn("mqtt_host", self.state.ha.explicit_config_keys())
        req(self.base + "/api/ha/config", {"mqtt_host": ""}, method="PUT")
        self.assertEqual(self.state.cfg.get("mqtt_host"), "")


class AuthShellTests(ServerCase):
    cfg_extra = {"admin_token": "admin-secret"}

    def test_shell_public_but_api_protected(self):
        st, body, headers = req(self.base + "/")
        self.assertEqual(st, 200)
        self.assertIn("html", headers.get("Content-Type", ""))
        st, _, _ = req(self.base + "/api/status")
        self.assertEqual(st, 401)
        st, _, _ = req(self.base + "/media/ha_config.json")
        self.assertEqual(st, 401)

    def test_ha_config_write_requires_admin(self):
        admin = {"Authorization": "Bearer admin-secret"}
        st, share, _ = req(self.base + "/api/shares", {"name": "op", "role": "operator"}, headers=admin)
        self.assertEqual(st, 200, share)
        token = (share.get("share") or share).get("token")
        self.assertTrue(token, share)
        st, _, _ = req(self.base + "/api/ha/config", {"webhook_url": "http://example.com/hook"}, method="PUT",
                       headers={"Authorization": "Bearer " + token})
        self.assertEqual(st, 403)
        st, _, _ = req(self.base + "/api/ha/config", {"webhook_url": ""}, method="PUT", headers=admin)
        self.assertEqual(st, 200)


if __name__ == "__main__":
    unittest.main()
