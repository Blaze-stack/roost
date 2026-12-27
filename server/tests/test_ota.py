"""Firmware library, builder checks, and updates sent through the camera's signed connection."""
import json
import os
import sqlite3
import stat
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import fw_builder  # noqa: E402
import ota  # noqa: E402
from fw_validate import validate_fw  # noqa: E402
from test_camera import Base, firmware  # noqa: E402

CF = {"Cf-Ray": "8f1", "Cf-Connecting-Ip": "203.0.113.9"}
CAM = "/api/cameras/birdfeeder/ota/"


class OtaBase(Base):
    def add(self, **change):
        code, d = self.admin("/api/ota/firmware?filename=my%20cam.fw&notes=first", raw=firmware(**change))
        self.assertEqual(code, 200, d)
        return d["firmware"]

    def deploy(self, fw):
        return self.admin(CAM + "deploy?firmware=" + fw["id"], raw=b"")

    def job(self):
        return self.admin(CAM + "status")[1]

    def fetch(self, order):
        uid, _, size, _ = order.split(":")
        got = b""
        while len(got) < int(size):
            got += self.call("part", f"{uid} {len(got)} 131072".encode())[1]
        return uid, got


class TestLibrary(OtaBase):
    def test_store_list_download_delete(self):
        fw = self.add()
        self.assertEqual((fw["filename"], fw["version"], fw["notes"], fw["private"]), ("my_cam.fw", "1.19.900", "first", False))
        listed = self.admin("/api/ota/firmware")[1]
        self.assertEqual([f["id"] for f in listed["firmware"]], [fw["id"]])
        code, data, head = self.req(f"/api/ota/firmware/{fw['id']}/file")
        self.assertEqual((code, validate_fw(data)["md5"]), (200, fw["md5"]))
        self.assertIn("my_cam.fw", head["Content-Disposition"])
        path = Path(self.tmp.name) / "firmware" / (fw["id"] + ".fw")
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(self.req(f"/api/ota/firmware/{fw['id']}", "DELETE")[0], 200)
        self.assertFalse(path.exists())
        self.assertEqual(self.req(f"/api/ota/firmware/{fw['id']}/file")[0], 404)

    def test_refuses_dangerous_files(self):
        for change, why in (({"type": b"ZZZZ"}, "different camera"), ({"force": 1}, "every part"), ({"magic": 1}, "not a camera firmware")):
            code, d = self.admin("/api/ota/firmware", raw=firmware(**change))
            self.assertEqual(code, 400)
            self.assertIn(why, d["error"])
        self.assertEqual(list((Path(self.tmp.name) / "firmware").iterdir()), [])

    def test_paths(self):
        for path in ("/api/ota/firmware/..%2f..%2fcamera.json/file", "/api/ota/firmware/../camera/file", "/api/ota/firmware/0123456789abcdef/file"):
            self.assertEqual(self.req(path)[0], 404, path)
        self.assertEqual(ota.safe_filename('..\\..\\a"b\r\nc'), "a_b_c.fw")

    def test_database_of_the_first_version(self):
        self.stop()
        path = Path(self.tmp.name) / "ota.sqlite3"
        path.unlink()
        with sqlite3.connect(path) as db:
            db.executescript("""CREATE TABLE firmware (id TEXT PRIMARY KEY, filename TEXT NOT NULL, version TEXT NOT NULL,
                build_date TEXT NOT NULL, system_build TEXT NOT NULL, size INTEGER NOT NULL, md5 TEXT NOT NULL, sha256 TEXT NOT NULL,
                external_url TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT '', uploaded_at REAL NOT NULL);
              CREATE TABLE ota_jobs (id TEXT PRIMARY KEY, camera_id TEXT NOT NULL, firmware_id TEXT NOT NULL, status TEXT NOT NULL,
                progress INTEGER NOT NULL DEFAULT 0, total INTEGER NOT NULL DEFAULT 0, error TEXT NOT NULL DEFAULT '',
                download_token TEXT NOT NULL, download_url TEXT NOT NULL DEFAULT '', force INTEGER NOT NULL DEFAULT 0,
                created REAL NOT NULL, updated REAL NOT NULL);
              INSERT INTO firmware VALUES ('0011223344556677','old.fw','1.19.900','','d514ff',5,'','','','',1);
              INSERT INTO ota_jobs VALUES ('a','birdfeeder','0011223344556677','pending',0,5,'','secret','https://x/secret',0,1,1);""")
        db.close()
        self.start()
        d = self.job()
        self.assertEqual((d["current_job"], d["history"][0]["status"]), (None, "failed"))
        self.assertNotIn("secret", json.dumps(d))
        self.pair(), self.poll()
        self.assertEqual(self.deploy(self.add())[0], 200)


class TestClosed(OtaBase):
    """What the first version left open to everybody on the internet."""

    OPEN = (("GET", "/iot-essence/queryNodeDomainAndIp"), ("POST", "/device/latestVersion"), ("POST", "/device/getWebsocketTicket"),
            ("POST", "/device/direct/connect"), ("POST", "/api/heartbeat"), ("POST", "/deviceMsg/pir"), ("POST", "/deviceMsg/otaFinish"),
            ("PUT", "/api/dc/video/x.mp4"), ("POST", "/api/log"), ("POST", "/device/direct/uploadLog"), ("GET", "/ws"))
    LIBRARY = (("GET", "/api/ota/firmware"), ("POST", "/api/ota/firmware"), ("POST", "/api/ota/build"), ("GET", CAM + "status"),
               ("POST", CAM + "deploy"), ("POST", CAM + "cancel"), ("GET", "/api/ota/firmware/0123456789abcdef/file"),
               ("DELETE", "/api/ota/firmware/0123456789abcdef"))

    def test_nothing_without_signing_in(self):
        events = len(self.state.events)
        for method, path in self.OPEN + self.LIBRARY:
            self.assertEqual(self.req(path, method, b"x" * 100, **CF)[0], 403, path)  # Remote Access is off
        for method, path in self.OPEN:
            self.assertIn(self.req(path, method, b"x" * 100)[0], (401, 404, 405), path)  # and unknown at home
        self.assertEqual(self.admin("/api/remote", {"enabled": True, "url": "https://roost.example.com", "password": "a long test password"})[0], 200)
        for method, path in self.LIBRARY:
            for headers in ({}, CF):
                self.assertEqual(self.req(path, method, b"x" * 100, **headers)[0], 401, path)
        for method, path in self.OPEN:
            self.assertIn(self.req(path, method, b"x" * 100, **CF)[0], (401, 404, 405), path)
        self.assertEqual(len(self.state.events), events)
        for folder in ("clips", "firmware"):
            self.assertEqual(list((Path(self.tmp.name) / folder).iterdir()), [])

    def test_big_body_is_not_read_before_signing_in(self):
        self.admin("/api/remote", {"enabled": True, "url": "https://roost.example.com", "password": "a long test password"})
        with mock.patch.object(ota.OtaHub, "save", side_effect=AssertionError):
            self.assertEqual(self.req("/api/ota/firmware", "POST", b"", Content_Length="16000000")[0], 401)


class TestUpdates(OtaBase):
    def setUp(self):
        super().setUp()
        self.pair()
        self.fw = self.add()

    def test_whole_update(self):
        code, d = self.deploy(self.fw)
        self.assertEqual((code, "not connected" in d["error"]), (400, True))
        self.poll()
        self.assertEqual(self.deploy(self.fw)[0], 200)
        self.assertEqual(self.job()["current_job"]["status"], "pending")
        self.assertEqual(self.deploy(self.fw)[0], 400)
        self.assertIn("installed right now", json.loads(self.req("/api/ota/firmware/" + self.fw["id"], "DELETE")[1])["error"])
        order = self.poll()["update"]
        self.call("part", (order.split(":")[0] + " 131072 131072").encode())
        job = self.job()["current_job"]
        self.assertEqual((job["status"], job["progress"], job["total"]), ("downloading", 131072, self.fw["size"]))
        uid, got = self.fetch(order)
        self.assertEqual(validate_fw(got)["sha256"], self.fw["sha256"])
        self.poll(update=uid + " installing")
        self.assertEqual(self.job()["current_job"]["status"], "rebooting")
        self.assertEqual(self.admin(CAM + "cancel", raw=b"")[0], 400)
        self.poll(update=uid + " finished", system="stock")
        d = self.job()
        self.assertEqual((d["current_job"], d["history"][0]["status"], d["system"]), (None, "succeeded", "stock"))

    def test_cancel_and_failure(self):
        self.poll()
        self.deploy(self.fw)
        self.assertEqual(self.admin(CAM + "cancel", raw=b"")[0], 200)
        self.assertEqual(self.job()["history"][0]["status"], "cancelled")
        self.deploy(self.fw)
        self.poll(update=self.poll()["update"].split(":")[0] + " failed: the download was damaged")
        self.assertEqual((self.job()["history"][0]["status"], self.job()["history"][0]["error"]), ("failed", "the download was damaged"))

    def built(self, name="roost-aaaaaaaa", key=None):
        with self.state.ota.lock, self.state.ota.db:
            self.state.ota.db.execute("UPDATE firmware SET build = ?, key_id = ?", (name, self.state.camera.key_id() if key is None else key))

    def install(self, system):
        self.poll()
        self.assertEqual(self.deploy(self.fw)[0], 200)
        uid, _ = self.fetch(self.poll()["update"])
        self.poll(update=uid + " installing")
        self.poll(update=uid + " finished", system=system)
        return self.job()["history"][0]

    def test_not_a_success_while_the_old_firmware_runs(self):
        self.built()
        job = self.install("stock")
        self.assertEqual((job["status"], job["error"]), ("failed", "the camera restarted, but it still runs stock"))
        self.assertEqual(self.install("roost-aaaaaaaa")["status"], "succeeded")
        self.assertIn("already runs", self.deploy(self.fw)[1]["error"])

    def test_old_key(self):
        self.built(key="an old one")
        self.poll()
        self.assertIn("another camera or with an older key", self.deploy(self.fw)[1]["error"])
        self.assertTrue(self.admin("/api/ota/firmware")[1]["firmware"][0]["old_key"])

    def test_roost_restarts_during_an_update(self):
        self.built()
        self.poll()
        self.deploy(self.fw)
        self.stop()
        self.start()
        self.assertEqual(self.job()["current_job"]["status"], "pending")
        self.poll(system="roost-aaaaaaaa")
        self.assertEqual(self.job()["history"][0]["status"], "succeeded")

    def test_other_camera_names(self):
        self.assertEqual(self.admin("/api/cameras/other/ota/status")[0], 404)
        self.assertEqual(self.admin("/api/cameras/other/ota/deploy?firmware=" + self.fw["id"], raw=b"")[0], 404)


if __name__ == "__main__":
    unittest.main()
