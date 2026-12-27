#!/usr/bin/env python3
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from urllib import error, request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server


def call(url, data=None, method=None, token=None, raw=None):
    body = raw if raw is not None else (None if data is None else json.dumps(data).encode())
    req = request.Request(url, data=body, method=method or ("POST" if body is not None else "GET"))
    if body is not None and raw is None:
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with request.urlopen(req, timeout=5) as resp:
            payload = resp.read()
            ctype = resp.headers.get("Content-Type", "")
            if "json" in ctype:
                return resp.status, json.loads(payload.decode())
            return resp.status, payload
    except error.HTTPError as exc:
        payload = exc.read()
        try:
            return exc.code, json.loads(payload.decode())
        except Exception:
            return exc.code, payload


class NativeFeatureTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = server.load_config()
        self.cfg["data_dir"] = self.tmp.name
        self.cfg["http_host"] = "127.0.0.1"
        self.cfg["http_port"] = 0
        self.cfg["mqtt_host"] = ""
        self.cfg["enable_hls"] = False
        self.cfg["admin_token"] = ""
        self.httpd, self.state = server.make_server(self.cfg)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.tmp.cleanup()

    def test_feature_catalog_covers_native_features(self):
        status, body = call(self.base + "/api/features")
        self.assertEqual(status, 200)
        ids = {f["id"] for f in body["features"]}
        for needed in (
            "sleep_dormancy",
            "charge_auto_power_on",
            "solar_battery",
            "pir_motion",
            "sd_storage",
            "audio",
            "image",
            "sharing",
        ):
            self.assertIn(needed, ids)
        self.assertEqual(body["preservation"]["policy"], "overlay-only")

    def test_settings_roundtrip_and_validation(self):
        status, body = call(self.base + "/api/settings", {
            "sleep": {
                "dormancyPlanSwitch": True,
                "plans": [{
                    "weekday": 1,
                    "periods": [{
                        "startHour": 22,
                        "startMinute": 0,
                        "endHour": 6,
                        "endMinute": 30,
                        "enabled": True,
                    }],
                }],
            },
            "power": {
                "chargeAutoPowerOnSwitch": True,
                "chargeAutoPowerOnCapacity": 95,
            },
            "pir": {"pirSensitivity": "high", "pirRecordTime": "20s"},
            "audio": {"liveSpeakerVolume": 40, "liveAudioToggleOn": True},
            "image": {"nightVisionMode": 1, "mirrorFlip": 1, "videoResolution": "2k"},
        }, method="PUT")
        self.assertEqual(status, 200)
        self.assertFalse(body["applied_to_camera"])
        self.assertTrue(body["settings"]["power"]["chargeAutoPowerOnSwitch"])
        self.assertEqual(body["settings"]["power"]["chargeAutoPowerOnCapacity"], 95)
        self.assertEqual(body["settings"]["sleep"]["plans"][0]["periods"][0]["endMinute"], 30)
        status, body = call(self.base + "/api/settings")
        self.assertEqual(body["settings"]["pir"]["pirSensitivity"], "high")
        status, body = call(self.base + "/api/settings", {"pir": {"pirSensitivity": "extreme"}}, method="PUT")
        self.assertEqual(status, 400)

    def test_battery_saver_hours(self):
        from native_features import default_settings, may_sleep, merge_settings
        s = default_settings()
        thursday = 0  # 1 January 1970, 00:00 UTC
        self.assertTrue(may_sleep(s, thursday))
        night = [{"startHour": 22, "startMinute": 0, "endHour": 6, "endMinute": 30}]
        s = merge_settings(s, {"power": {"batterySaver": "schedule"}, "sleep": {"plans": [{"weekday": 4, "periods": night}], "utcOffset": 0}})
        at = lambda hours: may_sleep(s, thursday + hours * 3600)
        self.assertEqual([at(h) for h in (5, 21.9, 22, 29, 30.4, 30.6, 46)], [False, False, True, True, True, False, False])
        s = merge_settings(s, {"sleep": {"utcOffset": -360}})  # six hours behind
        self.assertEqual([at(h) for h in (22, 28.1, 36, 37)], [False, True, True, False])
        s = merge_settings(s, {"power": {"batterySaver": "never"}})
        self.assertFalse(at(23))
        with self.assertRaises(ValueError):
            merge_settings(s, {"power": {"batterySaver": "sometimes"}})

    def test_power_and_sd_telemetry(self):
        status, body = call(self.base + "/api/events", {
            "event": "status",
            "batteryLevel": 15,
            "isCharging": 1,
            "chargingMode": 2,
            "dormancyStatus": 1,
            "isSolar": True,
            "solar_state": 1,
            "sdCard": {"total": 29806, "used": 11854, "free": 17952},
        })
        self.assertEqual(status, 200)
        status, body = call(self.base + "/api/status")
        st = body["status"]
        self.assertEqual(st["battery"], 15)
        self.assertEqual(st["charging"], 1)
        self.assertEqual(st["charging_mode"], 2)
        self.assertEqual(st["dormancy"], 1)
        self.assertEqual(st["solar"], True)
        self.assertEqual(st["sd_free"], 17952)

    def test_clip_list_and_playback(self):
        clip = b"\x00\x00\x00\x18ftypmp42"
        status, body = call(self.base + "/api/clip", raw=clip, method="POST")
        self.assertEqual(status, 200)
        name = body["file"]
        status, body = call(self.base + "/api/clips")
        self.assertEqual(status, 200)
        self.assertEqual(body["clips"][0]["file"], name)
        status, payload = call(self.base + f"/clips/{name}")
        self.assertEqual(status, 200)
        self.assertEqual(payload, clip)


class SharingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = server.load_config()
        self.cfg["data_dir"] = self.tmp.name
        self.cfg["http_host"] = "127.0.0.1"
        self.cfg["http_port"] = 0
        self.cfg["mqtt_host"] = ""
        self.cfg["enable_hls"] = False
        self.cfg["admin_token"] = "admin-secret"
        self.httpd, self.state = server.make_server(self.cfg)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.tmp.cleanup()

    def test_roles_and_share_links(self):
        status, _ = call(self.base + "/api/status")
        self.assertEqual(status, 401)
        status, body = call(self.base + "/api/status", token="admin-secret")
        self.assertEqual(status, 200)

        status, body = call(self.base + "/api/shares", {"name": "guest", "role": "viewer"}, token="admin-secret")
        self.assertEqual(status, 200)
        viewer = body["share"]["token"]
        viewer_id = body["share"]["id"]
        self.assertEqual(body["share"]["role"], "viewer")

        status, body = call(self.base + "/api/shares", {"name": "helper", "role": "operator"}, token="admin-secret")
        self.assertEqual(status, 200)
        operator = body["share"]["token"]

        status, page = call(self.base + f"/share/{viewer}")
        self.assertEqual(status, 200)
        self.assertIn(b"Shared camera view", page)

        status, _ = call(self.base + "/snapshot.jpg", token=viewer)
        self.assertIn(status, (200, 404))
        status, _ = call(self.base + "/api/settings", {"audio": {"voiceVolume": 20}}, method="PUT", token=viewer)
        self.assertEqual(status, 403)
        status, body = call(self.base + "/api/settings", {"audio": {"voiceVolume": 20}}, method="PUT", token=operator)
        self.assertEqual(status, 200)
        self.assertEqual(body["settings"]["audio"]["voiceVolume"], 20)
        status, _ = call(self.base + "/api/shares", token=viewer)
        self.assertEqual(status, 403)

        status, _ = call(self.base + f"/api/shares/{viewer_id}/revoke", data={}, token="admin-secret")
        self.assertEqual(status, 200)
        status, _ = call(self.base + "/api/status", token=viewer)
        self.assertEqual(status, 401)
        status, _ = call(self.base + f"/share/{viewer}")
        self.assertEqual(status, 403)

    def test_device_token_protects_ingest_only_when_set(self):
        status, body = call(self.base + "/api/events", {"event": "pir", "battery": 20})
        self.assertEqual(status, 200)
        self.assertEqual(body["status"]["battery"], 20)


if __name__ == "__main__":
    unittest.main()
