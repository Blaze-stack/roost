#!/usr/bin/env python3
"""Remote cloud receiver, .fw validation, Range downloads, and OTA job state."""
from __future__ import annotations

import hashlib
import http.client
import json
import struct
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

SERVER_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVER_DIR))

import server as srv  # noqa: E402
from fw_validate import FwValidationError, validate_fw  # noqa: E402
from ota_pb import (  # noqa: E402
    decode_ota_finish,
    decode_ota_request,
    decode_ota_success,
    encode_ota_finish,
    encode_ota_finish_response,
    encode_ota_request,
    encode_ota_request_response,
    encode_ota_success,
    encode_ota_success_response,
)

ADMIN = "admin-secret-token"
SERIAL = "TESTCAM0001"
PUBLIC_HOST = "roost.example.com"
PUBLIC_IP = "203.0.113.40"


def make_fw(
    version: str = "1.19.901",
    build_date: str = "2026.1227.1200",
    system_build: bytes = b"\x19\xe0\x08",
    rec: bytes | None = None,
    up: bytes | None = None,
    magic: int = 0x11AB6689,
    pk: bytes = b"PK\x03\x04",
    truncate: bool = False,
) -> bytes:
    rec = rec if rec is not None else pk + b"recovery-bytes-xxxx"
    up = up if up is not None else pk + b"upgrade-bytes-yyyyyy"
    header = bytearray(200)
    date = build_date.encode("ascii")[:64]
    header[0:len(date)] = date
    ver = version.encode("ascii")[:63]
    header[0x40:0x40 + len(ver)] = ver
    struct.pack_into("<I", header, 0x80, len(rec))
    struct.pack_into("<I", header, 0x84, len(up))
    struct.pack_into("<I", header, 0x88, magic)
    header[0x9C:0x9F] = system_build[:3]
    blob = bytes(header) + rec + up
    if truncate:
        blob = blob[:-3]
    return blob


def call(url, method="GET", data=None, headers=None, raw=False):
    body = data
    hdrs = dict(headers or {})
    if data is not None and not raw and not isinstance(data, (bytes, bytearray)):
        body = json.dumps(data).encode()
        hdrs.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=body, method=method, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            return resp.status, resp.read(), resp.headers
    except urllib.error.HTTPError as err:
        return err.code, err.read(), err.headers


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(req.full_url, code, msg, headers, fp)


class FwValidateTests(unittest.TestCase):
    def test_valid_synthetic_fw(self):
        blob = make_fw()
        info = validate_fw(blob)
        self.assertEqual(info["version"], "1.19.901")
        self.assertEqual(info["build_date"], "2026.1227.1200")
        self.assertEqual(info["system_build"], "19e008")
        self.assertEqual(info["size"], len(blob))
        self.assertEqual(info["md5"], hashlib.md5(blob).hexdigest())
        self.assertEqual(info["sha256"], hashlib.sha256(blob).hexdigest())

    def test_rejects_bad_magic(self):
        with self.assertRaises(FwValidationError):
            validate_fw(make_fw(magic=0xDEADBEEF))

    def test_rejects_truncated_length(self):
        with self.assertRaises(FwValidationError):
            validate_fw(make_fw(truncate=True))

    def test_rejects_missing_pk(self):
        with self.assertRaises(FwValidationError):
            validate_fw(make_fw(pk=b"XXXX"))

    def test_rejects_tiny_file(self):
        with self.assertRaises(FwValidationError):
            validate_fw(b"PK\x03\x04" + b"x" * 10)


class OtaServerCase(unittest.TestCase):
    cfg_extra: dict = {}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        cfg = dict(srv.DEFAULTS)
        cfg.update({
            "data_dir": self.tmp.name,
            "http_port": 0,
            "bird_backend": "pending",
            "admin_token": ADMIN,
            "public_base_url": "https://" + PUBLIC_HOST,
            "cloud_public_host": PUBLIC_HOST,
            "cloud_public_ip": PUBLIC_IP,
            "camera_name": "birdfeeder",
            **self.cfg_extra,
        })
        self.state = srv.State(cfg)
        srv.STATE = self.state
        self.httpd = srv.ThreadingHTTPServer(("127.0.0.1", 0), srv.Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.base = "http://127.0.0.1:%d" % self.httpd.server_address[1]
        self.auth = {"Authorization": "Bearer " + ADMIN}

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.tmp.cleanup()

    def req(self, path, method="GET", data=None, headers=None, raw=False):
        return call(self.base + path, method, data, headers, raw=raw)

    def json(self, path, method="GET", data=None, headers=None):
        status, body, hdrs = self.req(path, method, data, headers)
        parsed = json.loads(body.decode("utf-8") or "null") if body else None
        return status, parsed, hdrs

    def upload_fw(self, blob=None, notes="notes", external_url="", filename="camera.fw"):
        blob = blob if blob is not None else make_fw()
        headers = {
            **self.auth,
            "Content-Type": "application/octet-stream",
            "X-Firmware-Filename": filename,
            "X-Firmware-Notes": notes,
        }
        if external_url:
            headers["X-Firmware-Url"] = external_url
        status, body, _ = self.req("/api/ota/firmware", "POST", blob, headers, raw=True)
        parsed = json.loads(body.decode("utf-8"))
        return status, parsed

    def connect_camera(self, serial=SERIAL, version="1.19.900", system_build="19e008"):
        return self.json("/device/direct/connect", "POST", {
            "serialNumber": serial,
            "firmwareVersion": version,
            "systemBuild": system_build,
        })


class CloudReceiverTests(OtaServerCase):
    def test_query_node_domain_and_ip(self):
        status, body, _ = self.req("/iot-essence/queryNodeDomainAndIp?node=us")
        self.assertEqual(status, 200)
        self.assertIn(b"Success", body)
        data = json.loads(body.decode())
        self.assertEqual(data["result"], 0)
        self.assertEqual(data["msg"], "Success")
        self.assertEqual(data["data"][PUBLIC_HOST], [PUBLIC_IP])

    def test_query_node_includes_lan_mqtt_key(self):
        self.state.cfg["cloud_lan_mode"] = True
        status, parsed, _ = self.json("/iot-essence/queryNodeDomainAndIp?node=eu")
        self.assertEqual(status, 200)
        self.assertIn("vmq-eu.addx.live", parsed["data"])

    def test_websocket_ticket_has_required_fields(self):
        status, parsed, _ = self.json("/device/getWebsocketTicket", "POST", {"serialNumber": SERIAL})
        self.assertEqual(status, 200)
        data = parsed["data"]
        self.assertEqual(data["signalServer"], "wss://%s:443" % PUBLIC_HOST)
        self.assertEqual(data["signalServerIpAddress"], PUBLIC_IP)
        self.assertEqual(data["websocketPath"], "/ws")
        self.assertTrue(data["accessToken"])
        self.assertRegex(data["signalServerIpAddress"], r"^\d{1,3}(?:\.\d{1,3}){3}$")

    def test_direct_connect_records_camera(self):
        status, parsed, _ = self.connect_camera()
        self.assertEqual(status, 200)
        self.assertEqual(parsed, {"result": 0, "msg": "Success"})
        st, info, _ = self.json("/api/cameras/%s/ota/status" % SERIAL, headers=self.auth)
        self.assertEqual(st, 200)
        self.assertTrue(info["online"])
        self.assertEqual(info["firmware_version"], "1.19.900")
        self.assertEqual(info["system_build"], "19e008")

    def test_heartbeat_updates_last_seen(self):
        self.connect_camera()
        status, parsed, _ = self.json("/api/heartbeat", "POST", {"serialNumber": SERIAL})
        self.assertEqual(status, 200)
        self.assertEqual(parsed["result"], 0)
        self.assertIsInstance(parsed["timestamp"], int)

    def test_video_upload_and_path_traversal(self):
        payload = b"\x00\x00\x00\x18ftypmp42" + b"clip-bytes"
        status, body, _ = self.req(
            "/api/dc/video/feeder.mp4", "PUT", payload,
            {"Content-Type": "application/octet-stream"}, raw=True,
        )
        self.assertEqual(status, 200)
        clips = list((Path(self.tmp.name) / "clips").glob("*"))
        self.assertTrue(any(p.suffix == ".mp4" and p.read_bytes() == payload for p in clips))
        chunked = http.client.HTTPConnection("127.0.0.1", self.httpd.server_address[1], timeout=8)
        chunked.putrequest("PUT", "/api/dc/video/chunked.mp4")
        chunked.putheader("Transfer-Encoding", "chunked")
        chunked.putheader("Content-Type", "application/octet-stream")
        chunked.endheaders()
        chunked.send(b"%x\r\n" % len(payload) + payload + b"\r\n0\r\n\r\n")
        chunk_resp = chunked.getresponse()
        self.assertEqual(chunk_resp.status, 200)
        chunk_resp.read()
        chunked.close()
        bad, _, _ = self.req(
            "/api/dc/video/../../etc/passwd", "POST", payload,
            {"Content-Type": "application/octet-stream"}, raw=True,
        )
        self.assertIn(bad, (400, 404))
        escaped = list(Path(self.tmp.name).rglob("passwd"))
        self.assertEqual(escaped, [])

    def test_log_and_error_endpoints(self):
        for path in ("/device/direct/uploadLog", "/api/log", "/device/direct/errorReport"):
            status, _, _ = self.req(path, "POST", b"camera log line\n" * 20, {"Content-Type": "text/plain"}, raw=True)
            self.assertEqual(status, 200, path)

    def test_camera_paths_work_through_tunnel_without_dashboard_login(self):
        headers = {
            "Cf-Ray": "abc",
            "Cf-Connecting-Ip": "198.51.100.9",
            "X-Forwarded-Proto": "https",
            "Host": PUBLIC_HOST,
            "Content-Type": "application/json",
        }
        status, parsed, _ = self.json("/device/direct/connect", "POST", {"serialNumber": SERIAL}, headers)
        self.assertEqual(status, 200)
        self.assertEqual(parsed["msg"], "Success")
        status, _, _ = self.req("/api/status", headers={"Cf-Ray": "abc", "Cf-Connecting-Ip": "198.51.100.9"})
        self.assertIn(status, (401, 403))


class FirmwareAdminTests(OtaServerCase):
    def test_upload_list_and_auth(self):
        status, parsed = self.upload_fw(notes="first build", external_url="https://cdn.example.com/cam.fw")
        self.assertEqual(status, 200, parsed)
        fw = parsed["firmware"]
        self.assertEqual(fw["version"], "1.19.901")
        self.assertEqual(fw["system_build"], "19e008")
        self.assertEqual(fw["notes"], "first build")
        self.assertEqual(fw["external_url"], "https://cdn.example.com/cam.fw")
        self.assertTrue(fw["md5"])
        self.assertTrue(fw["sha256"])
        denied, _, _ = self.req("/api/ota/firmware")
        self.assertEqual(denied, 401)
        status, listed, _ = self.json("/api/ota/firmware", headers=self.auth)
        self.assertEqual(status, 200)
        self.assertEqual(len(listed["firmware"]), 1)
        self.assertEqual(listed["firmware"][0]["id"], fw["id"])

    def test_upload_rejects_invalid_fw(self):
        status, parsed = self.upload_fw(make_fw(magic=0))
        self.assertEqual(status, 400)
        self.assertIn("error", parsed)

    def test_delete_unused_firmware(self):
        _, parsed = self.upload_fw()
        fw_id = parsed["firmware"]["id"]
        status, _, _ = self.req("/api/ota/firmware/" + fw_id, "DELETE", headers=self.auth)
        self.assertEqual(status, 200)
        _, listed, _ = self.json("/api/ota/firmware", headers=self.auth)
        self.assertEqual(listed["firmware"], [])

    def test_matching_system_build_rejected_unless_forced(self):
        self.connect_camera(system_build="19e008")
        _, parsed = self.upload_fw(make_fw(system_build=b"\x19\xe0\x08"))
        fw_id = parsed["firmware"]["id"]
        status, body, _ = self.json(
            "/api/cameras/%s/ota/deploy" % SERIAL, "POST",
            {"firmware_id": fw_id}, self.auth,
        )
        self.assertEqual(status, 409)
        self.assertIn("system_build", body["error"])
        status, job, _ = self.json(
            "/api/cameras/%s/ota/deploy" % SERIAL, "POST",
            {"firmware_id": fw_id, "force": True}, self.auth,
        )
        self.assertEqual(status, 200)
        self.assertEqual(job["job"]["status"], "pending")

    def test_cancel_pending_job(self):
        self.connect_camera(system_build="000000")
        _, parsed = self.upload_fw()
        fw_id = parsed["firmware"]["id"]
        self.json("/api/cameras/%s/ota/deploy" % SERIAL, "POST", {"firmware_id": fw_id}, self.auth)
        status, cancelled, _ = self.json("/api/cameras/%s/ota/cancel" % SERIAL, "POST", {}, self.auth)
        self.assertEqual(status, 200)
        self.assertEqual(cancelled["job"]["status"], "cancelled")
        _, info, _ = self.json("/api/cameras/%s/ota/status" % SERIAL, headers=self.auth)
        self.assertNotEqual((info.get("current_job") or {}).get("status"), "pending")

    def test_cannot_delete_firmware_with_active_job(self):
        self.connect_camera(system_build="000000")
        _, parsed = self.upload_fw()
        fw_id = parsed["firmware"]["id"]
        self.json("/api/cameras/%s/ota/deploy" % SERIAL, "POST", {"firmware_id": fw_id}, self.auth)
        status, _, _ = self.req("/api/ota/firmware/" + fw_id, "DELETE", headers=self.auth)
        self.assertEqual(status, 409)


class DownloadRangeTests(OtaServerCase):
    def _token_url(self):
        self.connect_camera(system_build="000000")
        blob = make_fw()
        _, parsed = self.upload_fw(blob)
        fw_id = parsed["firmware"]["id"]
        _, job, _ = self.json(
            "/api/cameras/%s/ota/deploy" % SERIAL, "POST", {"firmware_id": fw_id}, self.auth,
        )
        url = job["job"]["download_url"]
        path = urlparse(url).path
        return path, blob

    def test_range_prefetch_partial_content(self):
        path, blob = self._token_url()
        status, body, headers = self.req(path, headers={"Range": "bytes=0-199"})
        self.assertEqual(status, 206)
        self.assertEqual(body, blob[:200])
        self.assertEqual(headers.get("Accept-Ranges"), "bytes")
        self.assertEqual(headers.get("Content-Range"), "bytes 0-199/%d" % len(blob))
        self.assertNotIn(status, (301, 302, 303, 307, 308))

    def test_full_download_and_head(self):
        path, blob = self._token_url()
        status, body, headers = self.req(path)
        self.assertEqual(status, 200)
        self.assertEqual(body, blob)
        self.assertEqual(headers.get("Accept-Ranges"), "bytes")
        parsed = urlparse(self.base + path)
        conn = http.client.HTTPConnection(parsed.hostname, parsed.port, timeout=8)
        conn.request("HEAD", parsed.path)
        resp = conn.getresponse()
        self.assertEqual(resp.status, 200)
        self.assertEqual(resp.getheader("Accept-Ranges"), "bytes")
        self.assertEqual(int(resp.getheader("Content-Length")), len(blob))
        self.assertEqual(resp.read(), b"")
        conn.close()

    def test_invalid_token_rejected(self):
        path, _ = self._token_url()
        bad = path.replace(path.split("/")[4], "not-a-real-token", 1)
        status, _, headers = self.req(bad)
        self.assertIn(status, (401, 403, 404))
        self.assertFalse(headers.get("Location"))

    def test_download_does_not_redirect(self):
        path, blob = self._token_url()
        opener = urllib.request.build_opener(NoRedirect)
        req = urllib.request.Request(self.base + path, headers={"Range": "bytes=0-199"})
        with opener.open(req, timeout=8) as resp:
            self.assertEqual(resp.status, 206)
            self.assertEqual(resp.read(), blob[:200])
            self.assertIsNone(resp.headers.get("Location"))


class OtaLifecycleTests(OtaServerCase):
    def _queue(self):
        self.connect_camera(system_build="000000")
        _, parsed = self.upload_fw()
        fw_id = parsed["firmware"]["id"]
        _, job, _ = self.json(
            "/api/cameras/%s/ota/deploy" % SERIAL, "POST", {"firmware_id": fw_id}, self.auth,
        )
        return fw_id, job["job"]

    def test_json_ota_state_machine(self):
        fw_id, job = self._queue()
        status, latest, _ = self.json("/device/latestVersion", "POST", {"serialNumber": SERIAL})
        self.assertEqual(status, 200)
        self.assertEqual(latest["data"]["newestFirmwareId"], fw_id)

        status, asked, _ = self.json("/deviceMsg/otaRequest", "POST", {"serialNumber": SERIAL})
        self.assertEqual(status, 200)
        self.assertTrue(asked["needOta"] if "needOta" in asked else asked["data"]["needOta"])

        status, _, _ = self.json("/device/direct/reportOtaSize", "POST", {
            "serialNumber": SERIAL, "otaId": job["id"], "downloaded": 120, "total": 400,
        })
        self.assertEqual(status, 200)
        _, info, _ = self.json("/api/cameras/%s/ota/status" % SERIAL, headers=self.auth)
        self.assertEqual(info["current_job"]["status"], "downloading")
        self.assertEqual(info["current_job"]["progress"], 120)

        status, _, _ = self.json("/deviceMsg/otaSuccess", "POST", {"serialNumber": SERIAL, "otaId": job["id"]})
        self.assertEqual(status, 200)
        _, info, _ = self.json("/api/cameras/%s/ota/status" % SERIAL, headers=self.auth)
        self.assertIn(info["current_job"]["status"], ("rebooting", "succeeded"))

        status, _, _ = self.json("/deviceMsg/otaFinish", "POST", {
            "serialNumber": SERIAL,
            "version": "1.19.901",
            "gitSha": "abc123",
            "mcuVersion": "0.7.12",
            "result": 0,
            "otaId": job["id"],
            "otaUpgradeType": 1,
        })
        self.assertEqual(status, 200)
        _, info, _ = self.json("/api/cameras/%s/ota/status" % SERIAL, headers=self.auth)
        self.assertEqual(info["firmware_version"], "1.19.901")
        self.assertEqual(info["current_job"]["status"], "succeeded")

    def test_protobuf_ota_round_trip(self):
        fw_id, job = self._queue()
        req_body = encode_ota_request({"serialNumber": SERIAL, "firmwareId": "old", "version": "1.19.900"})
        status, body, headers = self.req(
            "/deviceMsg/otaRequest", "POST", req_body,
            {"Content-Type": "application/x-protobuf"}, raw=True,
        )
        self.assertEqual(status, 200)
        decoded = decode_ota_request_response_safe(body, headers)
        self.assertTrue(decoded["needOta"])
        self.assertEqual(decoded["newestFirmwareId"], fw_id)

        status, _, _ = self.json("/device/direct/reportOtaSize", "POST", {
            "serialNumber": SERIAL, "bytes": 50, "total": 200,
        })
        self.assertEqual(status, 200)

        success_body = encode_ota_success({"serialNumber": SERIAL, "otaId": job["id"]})
        status, body, _ = self.req(
            "/deviceMsg/otaSuccess", "POST", success_body,
            {"Content-Type": "application/x-protobuf"}, raw=True,
        )
        self.assertEqual(status, 200)

        finish_body = encode_ota_finish({
            "version": "1.19.901",
            "gitSha": "deadbeef",
            "mcuVersion": "0.7.13",
            "result": 0,
            "otaId": job["id"],
            "otaUpgradeType": 2,
            "serialNumber": SERIAL,
        })
        status, body, _ = self.req(
            "/deviceMsg/otaFinish", "POST", finish_body,
            {"Content-Type": "application/x-protobuf"}, raw=True,
        )
        self.assertEqual(status, 200)
        _, info, _ = self.json("/api/cameras/%s/ota/status" % SERIAL, headers=self.auth)
        self.assertEqual(info["firmware_version"], "1.19.901")
        self.assertEqual(info["mcu_version"], "0.7.13")
        self.assertEqual(info["git_sha"], "deadbeef")
        self.assertEqual(info["history"][0]["status"], "succeeded")

    def test_ota_request_without_job(self):
        self.connect_camera()
        status, parsed, _ = self.json("/deviceMsg/otaRequest", "POST", {"serialNumber": SERIAL})
        self.assertEqual(status, 200)
        need = parsed["needOta"] if "needOta" in parsed else parsed.get("data", {}).get("needOta")
        self.assertFalse(need)

    def test_failed_finish_marks_job_failed(self):
        _, job = self._queue()
        self.json("/deviceMsg/otaRequest", "POST", {"serialNumber": SERIAL})
        status, _, _ = self.json("/deviceMsg/otaFinish", "POST", {
            "serialNumber": SERIAL, "version": "1.19.900", "result": 1,
            "otaId": job["id"], "gitSha": "", "mcuVersion": "", "otaUpgradeType": 1,
        })
        self.assertEqual(status, 200)
        _, info, _ = self.json("/api/cameras/%s/ota/status" % SERIAL, headers=self.auth)
        self.assertEqual(info["history"][0]["status"], "failed")

    def test_telemetry_messages_recorded(self):
        self.connect_camera()
        for kind in ("wakeup", "sleep", "pir", "pirAlarm", "status", "lowBattery", "powerStatistics", "otaRetry"):
            status, parsed, _ = self.json("/deviceMsg/" + kind, "POST", {"serialNumber": SERIAL, "battery": 18})
            self.assertEqual(status, 200, kind)
            self.assertEqual(parsed["result"], 0)


def decode_ota_request_response_safe(body: bytes, headers) -> dict:
    ctype = (headers.get("Content-Type") or "").lower()
    if "json" in ctype or (body[:1] in (b"{", b"[")):
        data = json.loads(body.decode())
        if "needOta" in data:
            return data
        return data.get("data") or data
    from ota_pb import decode_ota_request_response
    return decode_ota_request_response(body)


# Keep imported encoders referenced so a missing helper fails loudly.
_ = (
    decode_ota_finish, decode_ota_request, decode_ota_success,
    encode_ota_finish_response, encode_ota_request_response, encode_ota_success_response,
)


if __name__ == "__main__":
    unittest.main()
