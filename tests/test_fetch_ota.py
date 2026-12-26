#!/usr/bin/env python3
"""Offline test for fetch_ota.py against a local mock of the VicoHome API."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import zipfile
import io
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "tools" / "fetch_ota.py"
TOKEN = "mock-token-abc"
CALLS = []
MODE = {"fw": True}

buf = io.BytesIO()
with zipfile.ZipFile(buf, "w") as z:
    z.writestr("rootfs.sqsh", b"hsqs" + b"\x00" * 100)
FW = buf.getvalue()
FW_MD5 = hashlib.md5(FW).hexdigest()


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        CALLS.append((self.path, self.headers.get("Authorization"), body))
        if self.path == "/account/login":
            if body.get("password") == "pw" and body.get("loginType") == 0:
                return self._json({"result": 0, "data": {"token": {"token": TOKEN}}})
            return self._json({"result": -1, "msg": "bad login"})
        if self.headers.get("Authorization") != TOKEN:
            return self._json({"result": -1025, "msg": "TOKEN_MISSING", "data": {}})
        if self.path == "/device/listuserdevices":
            return self._json({"result": 0, "data": {"list": [
                {"serialNumber": "SN-BIRD", "deviceName": "Smart Camera", "modelNo": "CG625-BD2-W5K1",
                 "firmwareId": "1.14.10", "online": 1, "batteryLevel": 77},
                {"serialNumber": "SN-OTHER", "deviceName": "Porch", "modelNo": "CG623B1-TN2", "firmwareId": "1.9.0"},
            ]}})
        if self.path == "/device/selectsingledevice":
            return self._json({"result": 0, "data": {"serialNumber": body["serialNumber"], "modelNo": "CG625-BD2-W5K1",
                                                     "firmwareId": "1.14.10", "newestFirmwareId": "1.15.0",
                                                     "firmwareStatus": 1}})
        if self.path == "/device/otadetail/":
            item = {"serialNumber": body["serialNumber"], "modelNo": "CG625-BD2-W5K1", "currentFirmware": "1.14.10",
                    "newestFirmwareId": "1.15.0", "targetFirmware": "1.15.0", "size": len(FW), "encrypted": True,
                    "firmwareStatus": 1, "md5": FW_MD5}
            return self._json({"result": 0, "data": {"list": item}})
        if self.path == "/device/otastatus/":
            return self._json({"result": 0, "data": {"inProgress": 0, "otaStatus": 0}})
        if self.path == "/dev/otalist":
            host = self.headers.get("Host")
            lst = [{"firmwareId": "fw-115", "version": "1.15.0", "type": "release", "md5": FW_MD5, "size": len(FW),
                    "path": f"http://{host}/files/CG625-BD2-W5K1_1.15.0.fw" if MODE["fw"] else "/ota/pkg/115"}]
            return self._json({"result": 0, "data": {"list": lst}})
        return self._json({"result": -1, "msg": "unknown " + self.path})

    def do_GET(self):
        if self.path.startswith("/files/"):
            self.send_response(200)
            self.send_header("Content-Length", str(len(FW)))
            self.end_headers()
            self.wfile.write(FW)
            return
        self.send_response(404)
        self.end_headers()


srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_address[1]}"


def run(args, env_extra):
    env = {k: v for k, v in os.environ.items() if not k.startswith("VICOHOME_")}
    env.update(env_extra)
    env["VICOHOME_API"] = base
    return subprocess.run([sys.executable, str(TOOL), *args], env=env, capture_output=True, text=True)


with tempfile.TemporaryDirectory() as td:
    tmp = Path(td)
    cache = str(tmp / "tok.json")

    # 1. no credentials -> clear error
    r = run(["devices"], {"VICOHOME_TOKEN_CACHE": cache})
    assert r.returncode == 2 and "no credentials" in r.stderr, (r.returncode, r.stderr)

    # 2. login with email/password, list devices
    r = run(["devices"], {"VICOHOME_EMAIL": "a@b.c", "VICOHOME_PASSWORD": "pw", "VICOHOME_TOKEN_CACHE": cache})
    assert r.returncode == 0 and "CG625-BD2-W5K1" in r.stdout, r.stdout + r.stderr
    assert "pw" not in r.stdout and TOKEN not in r.stdout

    # 3. fetch picks the bird feeder by model and downloads + verifies md5
    out = tmp / "ota"
    r = run(["fetch", "--out", str(out)], {"VICOHOME_EMAIL": "a@b.c", "VICOHOME_PASSWORD": "pw", "VICOHOME_TOKEN_CACHE": cache})
    assert r.returncode == 0, r.stdout + r.stderr
    got = out / "CG625-BD2-W5K1_1.15.0.fw"
    assert got.read_bytes() == FW, r.stdout
    assert "md5 matches" in r.stdout and "ZIP archive" in r.stdout, r.stdout
    assert (out / "otalist.json").is_file() and (out / "otadetail.json").is_file()
    # cached token reused: only one login so far
    assert sum(1 for c in CALLS if c[0] == "/account/login") == 1, CALLS

    # 4. token env works without login
    r = run(["check", "--serial", "SN-BIRD", "--out", str(tmp / "chk")], {"VICOHOME_TOKEN": TOKEN, "VICOHOME_TOKEN_CACHE": cache})
    assert r.returncode == 0 and "firmware URL candidates" in r.stdout, r.stdout + r.stderr

    # 5. no URL returned -> exit 3 and explanation
    MODE["fw"] = False
    r = run(["fetch", "--out", str(tmp / "nourl")], {"VICOHOME_TOKEN": TOKEN, "VICOHOME_TOKEN_CACHE": cache})
    assert r.returncode == 3 and ("did not return a downloadable firmware URL" in r.stdout or "download failed" in r.stdout), (r.returncode, r.stdout)

    # 6. never called a state-changing OTA endpoint, and detail queries targeted the bird feeder
    paths = {c[0] for c in CALLS}
    assert not paths & {"/device/otastart/", "/dev/devota", "/device/otaignore/"}, paths
    assert all(c[2].get("serialNumber") == "SN-BIRD" for c in CALLS if c[0] in ("/device/otadetail/", "/dev/otalist"))

    # 7. bad md5 is rejected
    r = run(["download", base + "/files/x.fw", "--md5", "00", "--out", str(tmp / "bad")], {"VICOHOME_TOKEN_CACHE": cache})
    assert r.returncode == 2 and "MD5 mismatch" in r.stderr, (r.returncode, r.stderr)
    assert not (tmp / "bad" / "x.fw").exists()

srv.shutdown()
print("PASS: fetch_ota.py login, token reuse, device pick, read-only queries, download + md5 check, no-URL case, bad-md5 rejection")
