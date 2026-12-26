"""Tests for SQLite tuning, HTTP caching/compression, Range streaming, and cookie sessions."""
import gzip
import json
import sqlite3
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVER_DIR))

import server as srv  # noqa: E402
from db import VisitDB  # noqa: E402


class NoRedirect(urllib.request.HTTPRedirectHandler):
    pass


def raw(url, method="GET", headers=None, data=None):
    req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            return resp.status, resp.read(), resp.headers
    except urllib.error.HTTPError as e:
        return e.code, e.read(), e.headers


class DbTuningTests(unittest.TestCase):
    def test_indexes_and_pragmas(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = VisitDB(Path(tmp) / "roost.sqlite3")
            with db._connect() as conn:
                names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'")}
                for idx in ("visits_ts", "visits_camera_ts", "visits_status_ts", "visits_species_ts",
                            "visits_pending_ts", "visits_verified_ts", "visits_empty_ts"):
                    self.assertIn(idx, names)
                self.assertEqual(conn.execute("PRAGMA journal_mode").fetchone()[0].lower(), "wal")
                self.assertEqual(conn.execute("PRAGMA synchronous").fetchone()[0], 1)
                self.assertEqual(conn.execute("PRAGMA temp_store").fetchone()[0], 2)
                self.assertEqual(conn.execute("PRAGMA busy_timeout").fetchone()[0], 30000)
                self.assertEqual(conn.execute("PRAGMA cache_size").fetchone()[0], -8192)

    def test_indexes_added_to_existing_database(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "roost.sqlite3"
            conn = sqlite3.connect(path)
            conn.executescript("""CREATE TABLE visits (
                id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, camera TEXT NOT NULL DEFAULT '',
                snapshot_path TEXT, clip_path TEXT, species TEXT, confidence REAL,
                detections TEXT NOT NULL DEFAULT '[]', verified INTEGER NOT NULL DEFAULT 0,
                empty INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'pending',
                notes TEXT NOT NULL DEFAULT '', source TEXT NOT NULL DEFAULT '', backend TEXT NOT NULL DEFAULT '',
                created REAL NOT NULL, updated REAL NOT NULL);""")
            conn.execute("INSERT INTO visits (ts, camera, species, created, updated) VALUES (1, 'cam', 'Blue Jay', 1, 1)")
            conn.commit()
            conn.close()
            db = VisitDB(path)
            self.assertEqual(db.summary()["all_time"]["visits"], 1)
            with db._connect() as conn:
                names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'")}
            self.assertIn("visits_pending_ts", names)

    def test_summary_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = VisitDB(Path(tmp) / "roost.sqlite3")
            a = db.create_visit(species="Northern Cardinal")
            db.create_visit(species="Blue Jay")
            db.update_visit(a["id"], {"verified": True})
            s = db.summary()
            self.assertEqual(s["all_time"]["visits"], 2)
            self.assertEqual(s["pending_review"], 1)
            self.assertEqual(s["today"]["visits"], 2)


class ServerCase(unittest.TestCase):
    extra: dict = {}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        cfg = srv.load_config()
        cfg.update({"data_dir": self.tmp.name, "http_port": 0, "mqtt_host": "", "enable_hls": False,
                    "admin_token": "", "device_token": "", "bird_backend": "pending"})
        cfg.update(self.extra)
        self.state = srv.State(cfg)
        srv.STATE = self.state
        self.httpd = srv.ThreadingHTTPServer(("127.0.0.1", 0), srv.Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        snap = Path(self.tmp.name) / "snapshots"
        snap.mkdir(exist_ok=True)
        (snap / "a.jpg").write_bytes(b"\xff\xd8" + b"x" * 100 + b"\xff\xd9")
        clips = Path(self.tmp.name) / "clips"
        clips.mkdir(exist_ok=True)
        (clips / "c.mp4").write_bytes(bytes(range(256)) * 8)

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.tmp.cleanup()


class CachingTests(ServerCase):
    def test_static_etag_gzip_and_304(self):
        st, body, h = raw(self.base + "/static/app.js", headers={"Accept-Encoding": "gzip"})
        self.assertEqual(st, 200)
        self.assertEqual(h.get("Content-Encoding"), "gzip")
        self.assertIn("no-cache", h.get("Cache-Control"))
        self.assertIn("Accept-Encoding", h.get("Vary"))
        plain = gzip.decompress(body)
        self.assertIn(b"Roost web UI", plain)
        etag = h.get("ETag")
        self.assertTrue(etag)
        st, body, h = raw(self.base + "/static/app.js", headers={"If-None-Match": etag})
        self.assertEqual(st, 304)
        self.assertEqual(body, b"")
        st, body, h = raw(self.base + "/static/app.css")
        self.assertEqual(st, 200)
        self.assertIsNone(h.get("Content-Encoding"))

    def test_index_etag(self):
        st, body, h = raw(self.base + "/")
        self.assertEqual(st, 200)
        self.assertTrue(h.get("ETag"))
        st, _, _ = raw(self.base + "/", headers={"If-None-Match": h.get("ETag")})
        self.assertEqual(st, 304)

    def test_json_gzip_and_no_store(self):
        st, body, h = raw(self.base + "/api/features", headers={"Accept-Encoding": "gzip"})
        self.assertEqual(st, 200)
        self.assertEqual(h.get("Cache-Control"), "no-store")
        if h.get("Content-Encoding") == "gzip":
            body = gzip.decompress(body)
        self.assertIsInstance(json.loads(body), (dict, list))

    def test_media_immutable_and_ranges(self):
        st, body, h = raw(self.base + "/media/clips/c.mp4")
        self.assertEqual(st, 200)
        self.assertEqual(len(body), 2048)
        self.assertEqual(h.get("Accept-Ranges"), "bytes")
        self.assertIn("immutable", h.get("Cache-Control"))
        st, body, h = raw(self.base + "/media/clips/c.mp4", headers={"Range": "bytes=10-19"})
        self.assertEqual(st, 206)
        self.assertEqual(body, (bytes(range(256)) * 8)[10:20])
        self.assertEqual(h.get("Content-Range"), "bytes 10-19/2048")
        st, body, h = raw(self.base + "/media/clips/c.mp4", headers={"Range": "bytes=-5"})
        self.assertEqual(st, 206)
        self.assertEqual(len(body), 5)
        st, body, h = raw(self.base + "/media/clips/c.mp4", headers={"Range": "bytes=5000-"})
        self.assertEqual(st, 416)
        st, body, h = raw(self.base + "/clips/c.mp4", headers={"Range": "bytes=0-0"})
        self.assertEqual(st, 206)
        self.assertEqual(body, b"\x00")
        st, body, h = raw(self.base + "/media/snapshots/a.jpg")
        self.assertEqual(st, 200)
        self.assertIn("immutable", h.get("Cache-Control"))

    def test_head_has_no_body(self):
        st, body, h = raw(self.base + "/media/clips/c.mp4", method="HEAD")
        self.assertEqual(st, 200)
        self.assertEqual(body, b"")
        self.assertEqual(h.get("Content-Length"), "2048")


class SessionCookieTests(ServerCase):
    extra = {"admin_token": "admin-secret-for-test"}

    def login(self, token):
        return raw(self.base + "/api/auth/session", method="POST",
                   headers={"Content-Type": "application/json"}, data=json.dumps({"token": token}).encode())

    def test_media_requires_auth_without_session(self):
        st, _, _ = raw(self.base + "/media/snapshots/a.jpg")
        self.assertEqual(st, 401)
        st, body, _ = raw(self.base + "/api/auth/session")
        self.assertEqual(st, 200)
        info = json.loads(body)
        self.assertTrue(info["auth_enabled"])
        self.assertFalse(info["authenticated"])

    def test_bad_token_rejected(self):
        st, _, h = self.login("wrong")
        self.assertEqual(st, 401)
        self.assertIsNone(h.get("Set-Cookie"))

    def test_session_cookie_unlocks_media_and_logout(self):
        st, body, h = self.login("admin-secret-for-test")
        self.assertEqual(st, 200)
        cookie = h.get("Set-Cookie")
        self.assertIn("roost_session=", cookie)
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Strict", cookie)
        self.assertNotIn("admin-secret-for-test", cookie)
        sid = cookie.split(";")[0]
        self.assertEqual(json.loads(body)["role"], "admin")
        for path in ("/media/snapshots/a.jpg", "/media/clips/c.mp4", "/api/status", "/api/birds/summary", "/api/ha/state"):
            st, _, _ = raw(self.base + path, headers={"Cookie": sid})
            self.assertEqual(st, 200, path)
        st, body, _ = raw(self.base + "/api/auth/session", headers={"Cookie": sid})
        self.assertEqual(json.loads(body)["role"], "admin")
        st, _, h = raw(self.base + "/api/auth/session", method="DELETE", headers={"Cookie": sid})
        self.assertEqual(st, 200)
        self.assertIn("Max-Age=0", h.get("Set-Cookie"))
        st, _, _ = raw(self.base + "/media/snapshots/a.jpg", headers={"Cookie": sid})
        self.assertEqual(st, 401)

    def test_share_session_respects_revocation_and_role(self):
        share = self.state.create_share("friend", "viewer", None)
        st, body, h = self.login(share["token"])
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(body)["role"], "viewer")
        sid = h.get("Set-Cookie").split(";")[0]
        st, _, _ = raw(self.base + "/media/snapshots/a.jpg", headers={"Cookie": sid})
        self.assertEqual(st, 200)
        st, _, _ = raw(self.base + "/api/shares", headers={"Cookie": sid})
        self.assertEqual(st, 403)
        self.state.revoke_share(share["id"])
        st, _, _ = raw(self.base + "/media/snapshots/a.jpg", headers={"Cookie": sid})
        self.assertEqual(st, 401)

    def test_forged_cookie_rejected(self):
        st, _, _ = raw(self.base + "/media/snapshots/a.jpg", headers={"Cookie": "roost_session=forged"})
        self.assertEqual(st, 401)


if __name__ == "__main__":
    unittest.main()
