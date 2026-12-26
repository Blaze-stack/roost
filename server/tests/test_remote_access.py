#!/usr/bin/env python3
"""Remote access through a tunnel: off by default, and never without a password."""
import json
import os
import stat
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import server as srv
from test_optimizations import call

URL = "https://roost.example.com"
PASSWORD = "correct horse battery"
CF = {"Cf-Ray": "8f1", "Cf-Connecting-Ip": "203.0.113.9", "X-Forwarded-Proto": "https", "Host": "roost.example.com"}


class RemoteCase(unittest.TestCase):
    cfg: dict = {}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.start()

    def start(self):
        cfg = dict(srv.DEFAULTS if hasattr(srv, "DEFAULTS") else srv.DEFAULT_CONFIG)
        cfg.update({"data_dir": self.tmp.name, "http_port": 0, "bird_backend": "pending", **self.cfg})
        self.state = srv.STATE = srv.State(cfg)
        self.httpd = srv.ThreadingHTTPServer(("127.0.0.1", 0), srv.Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.base = "http://127.0.0.1:%d" % self.httpd.server_address[1]

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()

    def tearDown(self):
        self.stop()
        self.tmp.cleanup()

    def req(self, path, method="GET", data=None, **headers):
        return call(self.base + path, method, data, {k.replace("_", "-"): v for k, v in headers.items()})

    def tunnel(self, path, method="GET", data=None, **extra):
        return call(self.base + path, method, data, {**CF, **{k.replace("_", "-"): v for k, v in extra.items()}})

    def enable(self, **extra):
        status, body, headers = self.req("/api/remote", "PUT", {"enabled": True, "url": URL, "password": PASSWORD, **extra})
        self.assertEqual(status, 200, body)
        return headers["Set-Cookie"].split(";", 1)[0]


class RemoteTests(RemoteCase):
    def test_tunnel_is_refused_until_there_is_a_password(self):
        self.assertEqual(self.req("/api/status")[0], 200)
        for method, path in (("GET", "/"), ("GET", "/api/status"), ("HEAD", "/snapshot.jpg"), ("POST", "/api/event"),
                             ("PUT", "/api/remote"), ("PATCH", "/api/birds/visits/1"), ("DELETE", "/api/shares/x")):
            self.assertEqual(self.tunnel(path, method, {} if method in ("POST", "PUT", "PATCH") else None)[0], 403, path)

    def test_cannot_turn_on_unsafely(self):
        for body in ({"enabled": True}, {"enabled": True, "url": URL}, {"enabled": True, "url": URL, "password": "short"},
                     {"enabled": True, "password": PASSWORD}, {"enabled": "yes"}, {"extra": 1}, [],
                     {"enabled": True, "url": "http://roost.example.com", "password": PASSWORD},
                     {"enabled": True, "url": "https://u:p@roost.example.com", "password": PASSWORD},
                     {"enabled": True, "url": "https://roost.example.com/x", "password": PASSWORD}):
            self.assertEqual(self.req("/api/remote", "PUT", body)[0], 400, body)
        self.assertFalse(self.state.auth_enabled())
        self.assertFalse((Path(self.tmp.name) / "remote.json").exists())

    def test_on_requires_sign_in_everywhere(self):
        cookie = self.enable()
        self.assertEqual(self.req("/api/status")[0], 401)
        self.assertEqual(self.tunnel("/api/status")[0], 401)
        self.assertEqual(self.tunnel("/")[0], 200)  # the sign-in page itself
        self.assertEqual(self.req("/api/status", Cookie=cookie)[0], 200)
        status, _, headers = self.tunnel("/api/auth/session", "POST", {"token": PASSWORD}, Origin=URL)
        self.assertEqual(status, 200)
        self.assertIn("Secure", headers["Set-Cookie"])
        remote = headers["Set-Cookie"].split(";", 1)[0]
        self.assertEqual(self.tunnel("/api/shares", "POST", {"name": "x"}, Cookie=remote, Origin=URL)[0], 200)
        self.assertEqual(self.tunnel("/api/shares", "POST", {"name": "x"}, Cookie=remote, Origin="https://evil.example")[0], 403)
        self.assertEqual(self.req("/api/ha/state", Authorization="Bearer " + PASSWORD)[0], 200)

    def test_turning_off_blocks_the_tunnel_but_keeps_the_password(self):
        cookie = self.enable()
        self.assertEqual(self.req("/api/remote", "PUT", {"enabled": False}, Cookie=cookie)[0], 200)
        self.assertEqual(self.tunnel("/api/status", Authorization="Bearer " + PASSWORD)[0], 403)
        self.assertEqual(self.req("/api/status")[0], 401)
        self.assertEqual(self.req("/api/remote", "PUT", {"remove_password": True}, Cookie=cookie)[0], 200)
        self.assertEqual(self.req("/api/status")[0], 200)

    def test_password_cannot_be_removed_while_on(self):
        cookie = self.enable()
        self.assertEqual(self.req("/api/remote", "PUT", {"remove_password": True}, Cookie=cookie)[0], 400)
        self.assertEqual(self.req("/api/status")[0], 401)

    def test_only_an_admin_can_change_it(self):
        cookie = self.enable()
        share = json.loads(self.req("/api/shares", "POST", {"name": "x", "role": "operator"}, Cookie=cookie)[1])["share"]["token"]
        for headers in ({}, {"Authorization": "Bearer " + share}):
            self.assertIn(self.req("/api/remote", "PUT", {"enabled": False}, **headers)[0], (401, 403))
            self.assertIn(self.req("/api/remote", **headers)[0], (401, 403))

    def test_new_password_ends_other_sessions(self):
        old = self.enable()
        status, _, headers = self.req("/api/remote", "PUT", {"password": "another long password"}, Cookie=old)
        self.assertEqual(status, 200)
        self.assertEqual(self.req("/api/status", Cookie=old)[0], 401)
        self.assertEqual(self.req("/api/status", Cookie=headers["Set-Cookie"].split(";", 1)[0])[0], 200)
        self.assertEqual(self.req("/api/status", Authorization="Bearer " + PASSWORD)[0], 401)

    def test_guessing_is_limited_per_visitor(self):
        self.enable()
        for _ in range(srv.MAX_FAILURES):
            self.assertEqual(self.tunnel("/api/auth/session", "POST", {"token": "wrong"})[0], 401)
        self.assertEqual(self.tunnel("/api/auth/session", "POST", {"token": PASSWORD})[0], 429)
        self.assertEqual(self.tunnel("/api/status", Authorization="Bearer " + PASSWORD)[0], 401)
        self.assertEqual(self.tunnel("/api/auth/session", "POST", {"token": PASSWORD}, Cf_Connecting_Ip="203.0.113.10")[0], 200)
        self.assertEqual(self.req("/api/auth/session", "POST", {"token": PASSWORD})[0], 200)

    def test_bearer_guesses_count_too(self):
        self.enable()
        for _ in range(srv.MAX_FAILURES):
            self.tunnel("/api/status", Authorization="Bearer wrong")
        self.assertEqual(self.tunnel("/api/auth/session", "POST", {"token": PASSWORD})[0], 429)

    def test_uploads(self):
        self.enable()
        self.assertEqual(self.req("/api/event", "POST", {"event": "status"})[0], 200)  # the camera at home
        self.assertEqual(self.tunnel("/api/event", "POST", {"event": "status"})[0], 401)
        self.assertEqual(self.tunnel("/api/event", "POST", {"event": "status"}, Authorization="Bearer " + PASSWORD)[0], 200)

    def test_saved_safely_and_survives_a_restart(self):
        self.enable()
        path = Path(self.tmp.name) / "remote.json"
        self.assertNotIn(PASSWORD, path.read_text())
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.stop()
        self.start()
        self.assertEqual(self.tunnel("/api/status")[0], 401)
        self.assertEqual(self.tunnel("/api/status", Authorization="Bearer " + PASSWORD)[0], 200)

    def test_damaged_file_does_not_open_the_hub(self):
        (Path(self.tmp.name) / "remote.json").write_text("{")
        with self.assertRaises(SystemExit):
            srv.State(dict(self.state.cfg))


class ConfiguredTokenTests(RemoteCase):
    cfg = {"admin_token": "from-the-config-file"}
    AUTH = {"Authorization": "Bearer from-the-config-file"}

    def test_existing_tunnel_setups_keep_working_until_turned_off(self):
        self.assertEqual(self.tunnel("/api/status", **self.AUTH)[0], 200)
        self.assertEqual(self.req("/api/remote", "PUT", {"password": PASSWORD}, **self.AUTH)[0], 400)
        self.assertEqual(self.req("/api/remote", "PUT", {"enabled": True, "url": URL}, **self.AUTH)[0], 200)
        self.assertEqual(self.tunnel("/api/status", **self.AUTH)[0], 200)
        self.assertEqual(self.req("/api/remote", "PUT", {"enabled": False}, **self.AUTH)[0], 200)
        self.assertEqual(self.tunnel("/api/status", **self.AUTH)[0], 403)


if __name__ == "__main__":
    unittest.main()
