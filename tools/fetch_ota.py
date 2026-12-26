#!/usr/bin/env python3
"""Fetch the stock VicoHome / ADDX OTA firmware (.fw) for a camera on the account.

Standard library only. Credentials come from the environment, never from code:

    VICOHOME_TOKEN                      an existing session token (preferred)
    VICOHOME_EMAIL + VICOHOME_PASSWORD  or log in with the account
    VICOHOME_REGION                     US (default) or EU
    VICOHOME_API                        override the API base URL (testing)

Endpoints (confirmed from the VicoHome Android app 4.8.0, build 392978, and the
public clients dydx/vico-cli, eddieb999-sudo/vicocam, TomTje/vicohome-ha,
maxeo/ha-vicohome):

    POST /account/login              {"email","password","loginType":0}
                                     -> data.token.token
    POST /device/listuserdevices     {"language":"en","countryNo":"US"}
                                     -> data.list[] (serialNumber, modelNo, firmwareId, ...)
    POST /device/selectsingledevice  {"serialNumber"}
                                     -> data (firmwareId, newestFirmwareId, firmwareStatus, ...)
    POST /device/otadetail/          SerialNoEntry {"serialNumber"} (+ BaseEntry app/language/countryNo)
                                     -> data.list {serialNumber, modelNo, currentFirmware,
                                        targetFirmware, newestFirmwareId, md5, size, encrypted,
                                        firmwareStatus, releaseNote, statusCode, adminId}
    POST /device/otastatus/          {"serialNumber"}  -> progress of an OTA already running
    POST /dev/otalist                {"serialNumber"}  -> data.list[] {firmwareId, version, type,
                                        md5, size, path}   (developer "choose firmware" screen)

Every call is a JSON POST; the session token goes in the Authorization header as-is.
No request signing/HMAC was found in the app. Without a token the API answers
{"result":-1025,"msg":"TOKEN_MISSING"}.

This tool NEVER calls the endpoints that change the camera:
    /device/otastart/  /dev/devota  /device/otaignore/
Those tell the camera to install firmware. Only read-only queries are used.

Usage:
    python3 fetch_ota.py devices
    python3 fetch_ota.py check   [--serial SN | --model CG625-BD2-W5K1]
    python3 fetch_ota.py fetch   [--serial SN | --model CG625-BD2-W5K1] [--out DIR]
    python3 fetch_ota.py download URL [--md5 HEX] [--out DIR]

'fetch' runs the read-only queries, saves the raw JSON responses, looks for a
firmware URL in them, and downloads it if one is present. If the cloud only
returns version strings / paths (the app itself never downloads the .fw; the
camera does), it says so and lists what it found.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HOSTS = {"US": "https://api-us.vicohome.io", "EU": "https://api-eu.vicohome.io"}
DEFAULT_MODEL = "CG625-BD2-W5K1"
HERE = Path(__file__).resolve().parent
TOKEN_CACHE = Path(os.environ.get("VICOHOME_TOKEN_CACHE", HERE / ".vicohome-token.json"))
AUTH_ERRORS = {-1024, -1025, -1026, -1027}
SECRET_KEYS = {"token", "password", "accessToken", "sign", "credential", "email"}

# App info the Android app puts in BaseEntry.app. version/versionName match app 4.8.0.
APP_INFO = {
    "appName": "VicoHome",
    "appType": "Android",
    "bundle": "com.smartaddx.vicohome",
    "tenantId": "vicoo",
    "versionName": "4.8.0",
}

# Endpoints this tool is allowed to call. Anything that starts or changes an OTA is excluded.
READ_ONLY = {
    "/account/login",
    "/device/listuserdevices",
    "/device/selectsingledevice",
    "/device/otadetail/",
    "/device/otastatus/",
    "/dev/otalist",
}
FORBIDDEN = {"/device/otastart/", "/device/otastart", "/dev/devota", "/device/otaignore/", "/device/otaignore"}

URL_RE = re.compile(r"^(https?://|/)", re.I)
FW_HINT_RE = re.compile(r"(\.fw(\?|$)|firmware|\.bin(\?|$)|\.img(\?|$)|\.zip(\?|$))", re.I)
PATH_KEYS = {"path", "firmwareurl", "otaurl", "downloadurl"}


class VicoError(Exception):
    def __init__(self, result, msg="", path=""):
        super().__init__(f"{path}: result={result} msg={msg}")
        self.result = result
        self.msg = msg


def redact(obj):
    if isinstance(obj, dict):
        return {k: ("<redacted>" if k in SECRET_KEYS and v else redact(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [redact(v) for v in obj]
    return obj


class Client:
    def __init__(self, region: str = "US", timeout: float = 25.0):
        self.region = region.upper() if region else "US"
        self.base = os.environ.get("VICOHOME_API") or HOSTS.get(self.region, HOSTS["US"])
        self.timeout = timeout
        self.token = os.environ.get("VICOHOME_TOKEN") or None
        self.email = os.environ.get("VICOHOME_EMAIL") or None
        self.password = os.environ.get("VICOHOME_PASSWORD") or None
        self.logged_in_now = False

    # --- token cache (keeps fresh logins rare; a new login can sign out other sessions) ---
    def _cache_load(self) -> None:
        if self.token or not self.email or not TOKEN_CACHE.is_file():
            return
        try:
            entry = json.loads(TOKEN_CACHE.read_text()).get(self.email, {})
        except (OSError, ValueError):
            return
        if entry.get("expires", 0) > time.time() and entry.get("region", "US") == self.region:
            self.token = entry.get("token")

    def _cache_save(self) -> None:
        if not self.email or not self.token:
            return
        try:
            data = json.loads(TOKEN_CACHE.read_text()) if TOKEN_CACHE.is_file() else {}
        except (OSError, ValueError):
            data = {}
        data[self.email] = {"token": self.token, "region": self.region, "expires": time.time() + 20 * 3600}
        TOKEN_CACHE.write_text(json.dumps(data))
        TOKEN_CACHE.chmod(0o600)

    def _raw_post(self, path: str, body: dict, auth: bool) -> dict:
        headers = {"Content-Type": "application/json", "Accept": "application/json",
                   "User-Agent": "vico-ota-fetch/1.0"}
        if auth and self.token:
            headers["Authorization"] = self.token
        req = urllib.request.Request(self.base + path, data=json.dumps(body).encode(), method="POST",
                                     headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.loads(r.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8", "replace")
            try:
                return json.loads(raw)
            except ValueError:
                raise VicoError(e.code, f"HTTP {e.code}", path) from None

    def login(self) -> str:
        if not (self.email and self.password):
            raise VicoError(-1, "no credentials: set VICOHOME_TOKEN, or VICOHOME_EMAIL and VICOHOME_PASSWORD")
        resp = self._raw_post("/account/login",
                              {"email": self.email, "password": self.password, "loginType": 0}, auth=False)
        if resp.get("result", 0) != 0:
            raise VicoError(resp.get("result"), resp.get("msg", "login failed"), "/account/login")
        tok = ((resp.get("data") or {}).get("token") or {}).get("token")
        if not tok:
            raise VicoError(-1, "login returned no token", "/account/login")
        self.token = tok
        self.logged_in_now = True
        self._cache_save()
        return tok

    def ensure_token(self) -> None:
        self._cache_load()
        if not self.token:
            self.login()

    def post(self, path: str, body: dict, retry: bool = True) -> dict:
        if path in FORBIDDEN or path not in READ_ONLY:
            raise VicoError(-1, f"refusing to call non-read-only endpoint {path}", path)
        self.ensure_token()
        resp = self._raw_post(path, body, auth=True)
        result = resp.get("result", 0)
        if result in AUTH_ERRORS and retry and self.email and self.password and not os.environ.get("VICOHOME_TOKEN"):
            self.login()
            return self.post(path, body, retry=False)
        if result != 0:
            raise VicoError(result, resp.get("msg", ""), path)
        return resp

    # --- read-only queries ---
    def _ctx(self) -> dict:
        return {"app": APP_INFO, "language": "en", "countryNo": self.region, "tenantId": APP_INFO["tenantId"]}

    def devices(self) -> list[dict]:
        data = self.post("/device/listuserdevices", {"language": "en", "countryNo": self.region}).get("data")
        if isinstance(data, dict):
            return data.get("list") or []
        return data or []

    def detail(self, serial: str) -> dict:
        return self.post("/device/selectsingledevice", {"serialNumber": serial})

    def ota_detail(self, serial: str) -> dict:
        return self.post("/device/otadetail/", {**self._ctx(), "serialNumber": serial})

    def ota_status(self, serial: str) -> dict:
        return self.post("/device/otastatus/", {**self._ctx(), "serialNumber": serial})

    def ota_list(self, serial: str) -> dict:
        return self.post("/dev/otalist", {**self._ctx(), "serialNumber": serial})


def pick_device(devices: list[dict], serial: str | None, model: str | None) -> dict:
    if serial:
        for d in devices:
            if d.get("serialNumber") == serial:
                return d
        raise VicoError(-1, f"serial {serial} not on this account")
    want = (model or DEFAULT_MODEL).upper()
    matches = [d for d in devices if want in json.dumps(d).upper()]
    if len(matches) == 1:
        return matches[0]
    if not matches and len(devices) == 1:
        return devices[0]
    if not matches:
        raise VicoError(-1, f"no camera matching model {want}; pass --serial")
    raise VicoError(-1, f"{len(matches)} cameras match {want}; pass --serial")


def find_urls(obj, keypath: str = "") -> list[tuple[str, str]]:
    """Return (json path, value) for strings that look like URLs or firmware paths."""
    out: list[tuple[str, str]] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            out += find_urls(v, f"{keypath}.{k}" if keypath else k)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            out += find_urls(v, f"{keypath}[{i}]")
    elif isinstance(obj, str):
        key = keypath.rsplit(".", 1)[-1].lower()
        if obj.lower().startswith(("http://", "https://")) or (
            key in {"path", "url", "downloadurl", "firmwareurl", "otaurl"} and URL_RE.match(obj)
        ):
            out.append((keypath, obj))
    return out


def firmware_urls(found: list[tuple[str, str]]) -> list[tuple[str, str]]:
    hinted = [(p, u) for p, u in found if FW_HINT_RE.search(u) or p.rsplit(".", 1)[-1].lower() in PATH_KEYS]
    return hinted


def absolutize(url: str, base: str) -> str:
    return urllib.parse.urljoin(base + "/", url) if url.startswith("/") else url


def download(url: str, out_dir: Path, token: str | None, api_base: str, expect_md5: str | None) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    name = Path(urllib.parse.urlparse(url).path).name or "firmware.fw"
    dest = out_dir / name
    tmp = dest.with_suffix(dest.suffix + ".part")
    headers = {"User-Agent": "vico-ota-fetch/1.0"}
    # Only send the account token back to the VicoHome API host, never to a CDN/third-party host.
    if token and urllib.parse.urlparse(url).netloc == urllib.parse.urlparse(api_base).netloc:
        headers["Authorization"] = token
    md5 = hashlib.md5()
    sha = hashlib.sha256()
    size = 0
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=120) as r, tmp.open("wb") as f:
        while True:
            chunk = r.read(1 << 16)
            if not chunk:
                break
            f.write(chunk)
            md5.update(chunk)
            sha.update(chunk)
            size += len(chunk)
    got = md5.hexdigest()
    if expect_md5 and got.lower() != expect_md5.lower():
        tmp.unlink(missing_ok=True)
        raise VicoError(-1, f"MD5 mismatch: got {got}, expected {expect_md5}")
    tmp.replace(dest)
    (out_dir / (name + ".md5")).write_text(f"{got}  {name}\n")
    print(f"saved {dest} ({size} bytes) md5={got} sha256={sha.hexdigest()}")
    if expect_md5:
        print("md5 matches the value reported by the cloud")
    with dest.open("rb") as f:
        head = f.read(8)
    kind = ("ZIP archive" if head.startswith(b"PK\x03\x04") else
            "SquashFS" if head[:4] in (b"hsqs", b"sqsh") else
            "uImage" if head[:4] == b"\x27\x05\x19\x56" else "unknown/other")
    print(f"file header: {head.hex()} ({kind})")
    return dest


def save_json(out_dir: Path, name: str, obj) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    p = out_dir / name
    p.write_text(json.dumps(obj, indent=1))
    p.chmod(0o600)


def cmd_devices(c: Client, args) -> int:
    devs = c.devices()
    print(f"{len(devs)} camera(s) on the account:")
    for d in devs:
        print(f"  serial={d.get('serialNumber')}  name={d.get('deviceName')}  "
              f"model={d.get('modelNo') or d.get('displayModelNo')}  firmware={d.get('firmwareId')}  "
              f"online={d.get('online', d.get('deviceOnLine'))}  battery={d.get('batteryLevel')}")
    if args.save:
        save_json(Path(args.out), "devices.json", devs)
    return 0


def run_checks(c: Client, serial: str, out_dir: Path) -> dict[str, dict]:
    results: dict[str, dict] = {}
    for name, fn in (("selectsingledevice", c.detail), ("otadetail", c.ota_detail),
                     ("otastatus", c.ota_status), ("otalist", c.ota_list)):
        try:
            resp = fn(serial)
            results[name] = resp
            save_json(out_dir, f"{name}.json", resp)
            print(f"{name}: ok (saved {out_dir / (name + '.json')})")
        except VicoError as e:
            results[name] = {"error": {"result": e.result, "msg": e.msg}}
            print(f"{name}: error result={e.result} msg={e.msg}")
    return results


def summarize(results: dict[str, dict]) -> list[tuple[str, str]]:
    dd = (results.get("selectsingledevice") or {}).get("data") or {}
    if isinstance(dd, dict) and dd:
        keys = ["modelNo", "displayModelNo", "firmwareId", "newestFirmwareId", "firmwareStatus",
                "mcuVersion", "hardwareVersion", "otaOnAwake"]
        print("device detail: " + ", ".join(f"{k}={dd.get(k)}" for k in keys if k in dd))
    od = (results.get("otadetail") or {}).get("data")
    items = []
    if isinstance(od, dict):
        lst = od.get("list")
        items = lst if isinstance(lst, list) else ([lst] if isinstance(lst, dict) else [])
    elif isinstance(od, list):
        items = od
    for it in items:
        if isinstance(it, dict):
            print("ota detail: " + ", ".join(
                f"{k}={it.get(k)}" for k in ("modelNo", "currentFirmware", "targetFirmware", "newestFirmwareId",
                                             "md5", "size", "encrypted", "firmwareStatus") if k in it))
    ol = (results.get("otalist") or {}).get("data")
    if isinstance(ol, dict):
        for it in ol.get("list") or []:
            if isinstance(it, dict):
                print("ota list: " + ", ".join(f"{k}={it.get(k)}" for k in
                                               ("firmwareId", "version", "type", "md5", "size", "path") if k in it))
    found: list[tuple[str, str]] = []
    for name, resp in results.items():
        found += [(f"{name}.{p}", u) for p, u in find_urls(resp)]
    return found


def expected_md5(results: dict[str, dict], url: str) -> str | None:
    def walk(o):
        if isinstance(o, dict):
            vals = [v for v in o.values() if isinstance(v, str)]
            if url in vals and isinstance(o.get("md5"), str):
                return o["md5"]
            for v in o.values():
                m = walk(v)
                if m:
                    return m
        elif isinstance(o, list):
            for v in o:
                m = walk(v)
                if m:
                    return m
        return None
    return walk(results)


def cmd_check(c: Client, args) -> int:
    dev = pick_device(c.devices(), args.serial, args.model)
    serial = dev["serialNumber"]
    print(f"camera: serial={serial} model={dev.get('modelNo')} firmware={dev.get('firmwareId')}")
    out_dir = Path(args.out)
    results = run_checks(c, serial, out_dir)
    found = summarize(results)
    fw = firmware_urls(found)
    if fw:
        print("firmware URL candidates:")
        for p, u in fw:
            print(f"  {p}: {u}")
    else:
        print("no firmware download URL found in the read-only responses")
        if found:
            print("other URL-like values seen: " + ", ".join(f"{p}" for p, _ in found[:10]))
    return 0


def cmd_fetch(c: Client, args) -> int:
    dev = pick_device(c.devices(), args.serial, args.model)
    serial = dev["serialNumber"]
    print(f"camera: serial={serial} model={dev.get('modelNo')} firmware={dev.get('firmwareId')}")
    out_dir = Path(args.out)
    results = run_checks(c, serial, out_dir)
    found = summarize(results)
    fw = firmware_urls(found)
    if not fw:
        print("The cloud did not return a downloadable firmware URL in these read-only responses.")
        print(f"Raw responses are saved in {out_dir} for inspection.")
        return 3
    path, url = fw[0]
    url = absolutize(url, c.base)
    md5 = expected_md5(results, fw[0][1])
    print(f"downloading from {path}: {url}")
    try:
        download(url, out_dir, c.token, c.base, md5)
    except (urllib.error.URLError, VicoError, OSError) as e:
        print(f"download failed: {e}")
        print(f"Raw responses are saved in {out_dir} for inspection.")
        return 3
    return 0


def cmd_download(c: Client, args) -> int:
    download(args.url, Path(args.out), c.token, c.base, args.md5)
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Read-only VicoHome OTA firmware fetcher")
    ap.add_argument("--region", default=os.environ.get("VICOHOME_REGION", "US"), choices=["US", "EU", "us", "eu"])
    sub = ap.add_subparsers(dest="cmd", required=True)

    pd = sub.add_parser("devices", help="list cameras on the account")
    pd.add_argument("--out", default=str(HERE / "ota"))
    pd.add_argument("--save", action="store_true", help="also save devices.json")

    for name, helptext in (("check", "query firmware info without downloading"),
                           ("fetch", "query firmware info and download the .fw if a URL is returned")):
        p = sub.add_parser(name, help=helptext)
        p.add_argument("--serial")
        p.add_argument("--model", default=DEFAULT_MODEL)
        p.add_argument("--out", default=str(HERE / "ota"))

    pl = sub.add_parser("download", help="download a firmware URL directly")
    pl.add_argument("url")
    pl.add_argument("--md5")
    pl.add_argument("--out", default=str(HERE / "ota"))

    args = ap.parse_args(argv)
    c = Client(region=args.region)
    try:
        return {"devices": cmd_devices, "check": cmd_check, "fetch": cmd_fetch, "download": cmd_download}[args.cmd](c, args)
    except VicoError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except urllib.error.URLError as e:
        print(f"network error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
