"""Tests for browser sessions, HTTP caching, range requests, and database tuning."""
import gzip
import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

SERVER_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVER_DIR))

import server as srv  # noqa: E402
from db import VisitDB  # noqa: E402

ADMIN = "admin-secret"


def call(url, method="GET", data=None, headers=None):
    """Return (status, raw body, headers). Nothing is decoded or decompressed."""
    body = json.dumps(data).encode() if data is not None else None
    request = urllib.request.Request(url, data=body, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(request, timeout=8) as resp:
            return resp.status, resp.read(), resp.headers
    except urllib.error.HTTPError as err:
        return err.code, err.read(), err.headers


class ServerCase(unittest.TestCase):
    admin_token = ""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        cfg = dict(srv.DEFAULTS)
        cfg.update({"data_dir": self.tmp.name, "http_port": 0, "bird_backend": "pending",
                    "admin_token": self.admin_token})
        self.state = srv.State(cfg)
        srv.STATE = self.state
        self.httpd = srv.ThreadingHTTPServer(("127.0.0.1", 0), srv.Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.base = "http://127.0.0.1:%d" % self.httpd.server_address[1]
        self.media = b"0123456789" * 20
        (Path(self.tmp.name) / "clips" / "a.mp4").write_bytes(self.media)

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.tmp.cleanup()

    def get(self, path, **headers):
        return call(self.base + path, headers={k.replace("_", "-"): v for k, v in headers.items()})


class SessionTests(ServerCase):
    admin_token = ADMIN

    def login(self, token=ADMIN):
        """Sign in and return (session id, Set-Cookie header)."""
        status, body, headers = call(self.base + "/api/auth/session", "POST", {"token": token})
        self.assertEqual(status, 200, body)
        cookie = headers["Set-Cookie"]
        return cookie.split(";", 1)[0].split("=", 1)[1], cookie

    def with_cookie(self, sid, path, method="GET", data=None, origin=None):
        headers = {"Cookie": "roost_session=" + sid}
        if origin:
            headers["Origin"] = origin
        return call(self.base + path, method, data, headers)

    def test_cookie_attributes_and_status(self):
        info = json.loads(self.get("/api/auth/session")[1])
        self.assertTrue(info["auth_enabled"])
        self.assertFalse(info["authenticated"])
        sid, cookie = self.login()
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Strict", cookie)
        info = json.loads(self.with_cookie(sid, "/api/auth/session")[1])
        self.assertTrue(info["authenticated"])
        self.assertTrue(info["session"])
        self.assertEqual(info["role"], "admin")

    def test_wrong_token_is_rejected(self):
        status, _, headers = call(self.base + "/api/auth/session", "POST", {"token": "nope"})
        self.assertEqual(status, 401)
        self.assertIsNone(headers["Set-Cookie"])

    def test_cookie_unlocks_media_and_api(self):
        self.assertEqual(self.get("/media/clips/a.mp4")[0], 401)
        sid, _ = self.login()
        status, body, _ = self.with_cookie(sid, "/media/clips/a.mp4")
        self.assertEqual((status, body), (200, self.media))
        self.assertEqual(self.with_cookie(sid, "/api/status")[0], 200)

    def test_logout_ends_the_session_on_the_server(self):
        sid, _ = self.login()
        status, _, headers = self.with_cookie(sid, "/api/auth/session", "DELETE")
        self.assertEqual(status, 200)
        self.assertTrue(all("Max-Age=0" in c for c in headers.get_all("Set-Cookie")))
        self.assertEqual(self.with_cookie(sid, "/api/status")[0], 401)

    def test_session_survives_restart_and_file_holds_no_credential(self):
        sid, _ = self.login()
        saved = (Path(self.tmp.name) / "sessions.json").read_text()
        self.assertNotIn(sid, saved)
        self.assertNotIn(ADMIN, saved)
        self.assertEqual(srv.State(dict(self.state.cfg)).role_for_session(sid), "admin")

    def test_changing_the_admin_token_signs_out(self):
        sid, _ = self.login()
        self.state.cfg["admin_token"] = "another-secret"
        self.assertEqual(self.with_cookie(sid, "/api/status")[0], 401)

    def test_share_session_keeps_its_role_and_ends_on_revoke(self):
        share = self.state.create_share("Family", "viewer", None)
        sid, _ = self.login(share["token"])
        self.assertEqual(self.with_cookie(sid, "/api/status")[0], 200)
        self.assertEqual(self.with_cookie(sid, "/api/settings", "POST", {})[0], 403)
        self.state.revoke_share(share["id"])
        self.assertEqual(self.with_cookie(sid, "/api/status")[0], 401)

    def test_cookie_cannot_authorize_cross_origin_writes(self):
        sid, _ = self.login()
        update = {"image": {"whiteLight": 1}}
        self.assertEqual(self.with_cookie(sid, "/api/settings", "POST", update, "http://evil.example")[0], 403)
        self.assertEqual(self.with_cookie(sid, "/api/settings", "POST", update, self.base)[0], 200)


class AuthOffTests(ServerCase):
    def test_status_reports_auth_disabled(self):
        info = json.loads(self.get("/api/auth/session")[1])
        self.assertFalse(info["auth_enabled"])
        self.assertTrue(info["authenticated"])

    def test_other_sites_cannot_write_without_a_token(self):
        share = {"name": "x", "role": "operator"}
        for origin in ("https://evil.example", "null", self.base + "1"):
            for path in ("/api/shares", "/api/shares?token=x", "/api/settings", "/api/ha/command", "/api/event"):
                status, body, _ = call(self.base + path, "POST", share, {"Origin": origin})
                self.assertEqual(status, 403, (origin, path))
                self.assertIn(b"cross-origin", body)
        self.assertEqual(self.state.shares, [])

    def test_own_page_and_scripts_can_still_write_without_a_token(self):
        for headers in ({}, {"Origin": self.base}):
            self.assertEqual(call(self.base + "/api/shares", "POST", {"name": "x"}, headers)[0], 200)
            self.assertEqual(call(self.base + "/api/event", "POST", {"event": "status"}, headers)[0], 200)

    def test_clips_report_storage(self):
        (Path(self.tmp.name) / "snapshots" / "a.jpg").write_bytes(b"x" * 50)
        storage = json.loads(self.get("/api/clips")[1])["storage"]
        self.assertEqual((storage["clips"], storage["snapshots"]), (len(self.media), 50))
        self.assertGreater(storage["total"], storage["free"])

    def test_public_base_url_allows_a_proxy_without_a_token(self):
        self.state.cfg["public_base_url"] = "https://roost.example"
        self.assertEqual(call(self.base + "/api/shares", "POST", {"name": "x"}, {"Origin": "https://roost.example"})[0], 200)


class HttpTests(ServerCase):
    def test_versioned_assets_are_immutable(self):
        page = self.get("/")[1].decode()
        url = page.split('src="', 1)[1].split('"', 1)[0]
        self.assertIn("/static/app.js?v=", url)
        self.assertIn("immutable", self.get(url)[2]["Cache-Control"])
        self.assertEqual(self.get("/static/app.js")[2]["Cache-Control"], "no-cache")
        self.assertEqual(self.get("/static/app.js?v=stale")[2]["Cache-Control"], "no-cache")

    def test_etag_revalidation(self):
        for path in ("/", "/static/app.css", "/media/clips/a.mp4"):
            etag = self.get(path)[2]["ETag"]
            status, body, _ = self.get(path, If_None_Match=etag)
            self.assertEqual((status, body), (304, b""), path)

    def test_gzip_only_when_accepted(self):
        plain = self.get("/static/app.js")
        self.assertIsNone(plain[2]["Content-Encoding"])
        packed = self.get("/static/app.js", Accept_Encoding="gzip")
        self.assertEqual(packed[2]["Content-Encoding"], "gzip")
        self.assertEqual(gzip.decompress(packed[1]), plain[1])
        self.assertIsNone(self.get("/static/app.js", Accept_Encoding="gzip;q=0")[2]["Content-Encoding"])

    def test_api_responses_are_not_stored(self):
        self.assertEqual(self.get("/api/status")[2]["Cache-Control"], "no-store")

    def test_ranges(self):
        status, body, headers = self.get("/clips/a.mp4", Range="bytes=5-14")
        self.assertEqual((status, body), (206, self.media[5:15]))
        self.assertEqual(headers["Content-Range"], "bytes 5-14/200")
        self.assertEqual(self.get("/clips/a.mp4", Range="bytes=190-")[1], self.media[190:])
        self.assertEqual(self.get("/clips/a.mp4", Range="bytes=-7")[1], self.media[-7:])
        status, _, headers = self.get("/clips/a.mp4", Range="bytes=200-")
        self.assertEqual((status, headers["Content-Range"]), (416, "bytes */200"))

    def test_changed_file_ignores_a_stale_if_range(self):
        status, body, _ = self.get("/clips/a.mp4", Range="bytes=0-4", If_Range='"old"')
        self.assertEqual((status, body), (200, self.media))

    def test_uploads_in_the_same_millisecond_keep_both_files(self):
        with mock.patch.object(srv.time, "time", return_value=1700000000.0):
            names = {self.state.store_media("clips", body, ".mp4") for body in (b"one", b"two", b"three")}
        self.assertEqual(len(names), 3)
        self.assertEqual(list((Path(self.tmp.name) / "clips").glob("*.part")), [])


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = VisitDB(Path(self.tmp.name) / "r.sqlite3")

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def query(self, sql):
        with self.db.lock, self.db._connect() as conn:
            return [row[0] for row in conn.execute(sql).fetchall()]

    def test_pragmas(self):
        expected = {"journal_mode": "wal", "synchronous": 1, "cache_size": -8192, "temp_store": 2,
                    "busy_timeout": 30000}
        for name, value in expected.items():
            self.assertEqual(self.query("PRAGMA " + name), [value], name)

    def test_indexes(self):
        found = set(self.query("SELECT name FROM sqlite_master WHERE type = 'index'"))
        self.assertLessEqual({"visits_ts", "visits_camera_ts", "visits_status_ts", "visits_species_ts",
                              "visits_pending_ts", "visits_verified_ts", "visits_empty_ts"}, found)

    def test_failed_write_rolls_back(self):
        visit = self.db.create_visit(species="Blue Jay")
        with self.assertRaises(RuntimeError):
            with self.db.lock, self.db._connect() as conn:
                conn.execute("UPDATE visits SET species = 'Wrong' WHERE id = ?", (visit["id"],))
                raise RuntimeError("boom")
        self.assertEqual(self.db.get(visit["id"])["species"], "Blue Jay")


if __name__ == "__main__":
    unittest.main()
