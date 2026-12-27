#!/usr/bin/env python3
"""End-to-end test of the camera agent. Linux, root, gcc, clang + lld, ffmpeg and openssl.

    python3 e2e.py path/to/mbedtls

Runs the real MIPS program (through mipsrun.c) and the real card scripts in a network namespace that
plays the camera, against the real Roost server in another one. A stand-in for Cloudflare sits between
them for the "away from home" half. The agent never runs outside those namespaces.
"""
import select, base64, hashlib, http.client, json, os, re, shutil, signal, socket, ssl, struct, subprocess, sys, tempfile
import threading, time, urllib.request, zipfile
from pathlib import Path
from io import BytesIO
from net import *

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
MBED = Path(sys.argv[1]).resolve()
W = Path(tempfile.mkdtemp(prefix="roost-e2e-", dir="/var/tmp"))
R = W / "camera"
HOME, CLOUD, OTHER, NAME = "192.168.7.20", "104.21.5.5", "47.90.1.2", "roost.example.com"
HOME_IP = HOME
kids, results = [], []


def check(name, ok, info=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name, "" if ok else info, flush=True)


def until(f, seconds, step=0.3):
    end = time.time() + seconds
    while time.time() < end:
        try:
            v = f()
            if v:
                return v
        except Exception:
            pass
        time.sleep(step)
    return None


def sh(*a, **k):
    return subprocess.run(a, check=True, capture_output=True, text=True, **k).stdout


# ---- certificates like the ones Cloudflare serves: P-256 leaf, P-384 intermediate and root ----------
def make_pki(d, rsa=False):
    d.mkdir()
    alg = (lambda bits: ["rsa:4096" if bits == 384 else "rsa:2048"]) if rsa else (lambda bits: ["ec", "-pkeyopt", f"ec_paramgen_curve:P-{bits}"])
    sh("openssl", "req", "-x509", "-newkey", *alg(384), "-nodes", "-sha384", "-days", "3650", "-subj", "/CN=Test Root", "-keyout", d/"root.key", "-out", d/"root.pem")
    for name, by, bits, ext in (("mid", "root", 384, "basicConstraints=critical,CA:TRUE"), ("leaf", "mid", 256, f"subjectAltName=DNS:example.com,DNS:*.example.com")):
        sh("openssl", "req", "-newkey", *alg(bits), "-nodes", "-subj", f"/CN={name}", "-keyout", d/f"{name}.key", "-out", d/f"{name}.csr")
        (d/"ext").write_text(ext)
        sh("openssl", "x509", "-req", "-in", d/f"{name}.csr", "-CA", d/f"{by}.pem", "-CAkey", d/f"{by}.key", "-CAcreateserial", "-days", "3650", "-sha384", "-extfile", d/"ext", "-out", d/f"{name}.pem")
    (d/"chain.pem").write_text((d/"leaf.pem").read_text() + (d/"mid.pem").read_text())
    return d


def build_agent(out, pkis, change=None):
    src = W / ("src-" + out.name)
    shutil.copytree(HERE.parent, src / "firmware" / "agent")
    lines, table = [], []
    for i, p in enumerate(pkis):
        der = base64.b64decode(re.search(r"-----BEGIN CERTIFICATE-----(.+?)-----END", (p/"root.pem").read_text(), re.S)[1])
        lines.append(f"static const unsigned char ca{i}[] = {{{','.join(map(str, der))}}};")
        table.append(f"{{ca{i}, sizeof ca{i}}}")
    (src/"firmware/agent/certs.h").write_text("\n".join(lines) + "\nstatic const struct { const unsigned char *der; int len; } ROOTS[] = {" + ",".join(table) + "};\n")
    if change:
        f = src/"firmware/agent/roost_agent.c"
        t = f.read_text()
        assert change[0] in t
        f.write_text(t.replace(*change))
    sh("sh", str(src/"firmware/agent/build.sh"), str(MBED))
    shutil.copy(src/"server/camera_files/roost/roost-agent", out)
    return out


# ---- stand-ins -------------------------------------------------------------------------------------
class Cloudflare:
    """TLS in front, plain HTTP to Roost behind, like cloudflared."""

    def __init__(self):
        self.pki, self.tamper, self.chunked, self.calls, self.last = None, False, False, 0, None

    def serve(self):
        s = socket.create_server((CLOUD, 443))
        while True:
            c, _ = s.accept()
            threading.Thread(target=self.one, args=(c,), daemon=True).start()

    def one(self, raw):
        try:
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain(self.pki/"chain.pem", self.pki/"leaf.key")
            c = ctx.wrap_socket(raw, server_side=True)
            f = c.makefile("rb")
            while True:
                line = f.readline()
                if not line:
                    return
                method, path, _ = line.decode().split()
                h = {}
                while (l := f.readline().decode().strip()):
                    k, v = l.split(": ", 1)
                    h[k] = v
                assert h["Host"] == NAME, h
                body = f.read(int(h.get("Content-Length", 0)))
                self.calls += 1
                self.last = (path, dict(h), body)
                up = http.client.HTTPConnection("127.0.0.1", 8787, timeout=60)
                up.request(method, path, body, {**h, "Cf-Ray": "1", "Cf-Connecting-Ip": "203.0.113.9", "X-Forwarded-Proto": "https"})
                r = up.getresponse()
                data = r.read()
                if self.tamper:
                    data = data.replace(b"live=0", b"live=0\ncommand=restart")
                out = [f"HTTP/1.1 {r.status} X"] + [f"{k.lower()}: {v}" for k, v in r.getheaders() if k.lower() not in ("content-length", "connection", "date")]
                if self.chunked:
                    data = b"".join(b"%x\r\n%s\r\n" % (len(data[i:i+5000]), data[i:i+5000]) for i in range(0, len(data), 5000)) + b"0\r\n\r\n"
                    out.append("transfer-encoding: chunked")
                else:
                    out.append(f"content-length: {len(data)}")
                c.sendall(("\r\n".join(out) + "\r\n\r\n").encode() + data)
        except (OSError, ssl.SSLError, ValueError):
            pass


def dns(ip):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind((ip, 53))
    while True:
        q, a = s.recvfrom(512)
        # A CNAME first, then the address, both with compressed names.
        ans = b"\xc0\x0c\0\5\0\1\0\0\0\x3c\0\4\1x\xc0\x12" + b"\xc0\x0c\0\1\0\1\0\0\0\x3c\0\4" + socket.inet_aton(CLOUD)
        s.sendto(q[:2] + b"\x81\x80\0\1\0\2\0\0\0\0" + q[12:] + ans, a)


def rtsp_camera(h264):
    """The stock video server as seen in the firmware: one H.264 track, RTP inside the RTSP connection."""
    data = h264.read_bytes()
    nals = [n.rstrip(b"\0") for n in re.split(rb"\x00\x00\x00?\x01", data) if n]
    sps, pps = next(n for n in nals if n[0] & 31 == 7), next(n for n in nals if n[0] & 31 == 8)
    s = socket.create_server(("127.0.0.1", 554))

    def one(c):
        def req():
            b = b""
            while b"\r\n\r\n" not in b:
                d = c.recv(2000)
                if not d:
                    raise OSError
                b += d
            return b.decode()
        try:
            r = req(); assert r.startswith("DESCRIBE rtsp://127.0.0.1/SubStream RTSP/1.0"), r
            sdp = "v=0\r\nm=video 0 RTP/AVP 96\r\na=control:streamid=0\r\na=rtpmap:96 H264/90000\r\na=fmtp:96 packetization-mode=1;profile-level-id:4D0028;sprop-parameter-sets=%s,%s\r\n" % (base64.b64encode(sps).decode(), base64.b64encode(pps).decode())
            c.sendall(f"RTSP/1.0 200 OK\r\nServer: myServer\r\nCseq: 1\r\nContent-length: {len(sdp)}\r\nContent-Type: application/sdp\r\n\r\n{sdp}".encode())
            r = req(); assert r.startswith("SETUP ") and "streamid=0" in r and "RTP/AVP/TCP" in r, r
            c.sendall(b"RTSP/1.0 200 OK\r\nServer: myServer\r\nCseq: 2\r\nSession: 1234ab\r\nTransport: RTP/AVP/TCP;unicast;interleaved=0-1;mode=play\r\n\r\n")
            r = req(); assert r.startswith("PLAY ") and "Session: 1234ab" in r, r
            c.sendall(b"RTSP/1.0 200 OK\r\nServer: myServer\r\nCseq: 3\r\nSession: 1234ab\r\nRange: npt=now-\r\n\r\n")
            rtp_camera.sessions += 1
            seq, stamp, t0, frame = 65000, 4294900000, time.time(), 0
            while True:
                for n in nals:
                    kind = n[0] & 31
                    if kind in (6, 9) or (kind in (7, 8) and frame % 2):  # sets only sometimes come in-band
                        continue
                    last = kind in (1, 5)
                    parts = [n] if len(n) < 1400 else [bytes([n[0] & 0xE0 | 28, (128 if i == 0 else 0) | (64 if i + 1398 >= len(n) - 1 else 0) | kind]) + n[1:][i:i+1398] for i in range(0, len(n) - 1, 1398)]
                    for i, p in enumerate(parts):
                        pkt = struct.pack(">BBHII", 0x80, 96 | (128 if last and i == len(parts) - 1 else 0), seq & 0xFFFF, stamp & 0xFFFFFFFF, 7) + p
                        c.sendall(b"$\0" + struct.pack(">H", len(pkt)) + pkt)
                        seq += 1
                    if last:
                        frame += 1; stamp += 6000
                        time.sleep(max(0, t0 + frame / 15 - time.time()))
        except (OSError, AssertionError) as e:
            if isinstance(e, AssertionError):
                print("RTSP camera got", e, flush=True)
    while True:
        c, _ = s.accept()
        threading.Thread(target=one, args=(c,), daemon=True).start()


class rtp_camera:
    sessions = 0


# ---- Roost and the camera ----------------------------------------------------------------------------
def api(path, method="GET", data=None, raw=None):
    body = raw if raw is not None else None if data is None else json.dumps(data).encode()
    req = urllib.request.Request(f"http://{HOME}:8787{path}", body, {"Authorization": "Bearer a long test password"}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            b = r.read()
            return json.loads(b) if "json" in r.headers["Content-Type"] else b
    except urllib.error.HTTPError as e:
        return {"http": e.code, **json.loads(e.read())}


class StockProgram:
    """The two local sockets of the stock dev_app, behaving as its machine code does."""
    def __init__(self, tmp):
        self.ops, self.settings, self.no, self.lost, self.up = [], {}, [], 0, True
        self.refuse = False
        self.path = tmp/"addx_webrtc_ipc.sock"
        self.cmd = socket.socket(socket.AF_UNIX); self.cmd.bind(str(tmp/"debug_socket")); self.cmd.listen(5)
        threading.Thread(target=self.client, daemon=True).start()
        threading.Thread(target=self.cmdline, daemon=True).start()

    def client(self):
        wait = 0.1
        while self.up:
            s = socket.socket(socket.AF_UNIX)
            try:
                s.connect(str(self.path))
            except OSError:
                s.close(); time.sleep(wait); wait = min(5, wait * 2)
                continue
            wait = 0.1
            head = lambda kind, flags, nr, body=b"": struct.pack("<HBBHHII", 0xA4C0, 2, 16, kind, flags, nr, len(body)) + body
            hello = head(0x301, 4, 0, os.urandom(3000)) + head(0x302, 4, 0) + head(0x407, 1, 77, b"\0" * 8)
            s.sendall(hello[:1500]); time.sleep(0.2); s.sendall(hello[1500:])  # arrives in pieces
            f = s.makefile("rb")
            while h := f.read(16):
                magic, ver, size, kind, flags, nr, n = struct.unpack("<HBBHHII", h)
                assert (magic, ver, size) == (0xA4C0, 2, 16) and n <= 0x40000
                body = f.read(n)
                if flags & 2:
                    self.no.append((kind, nr, struct.unpack("<iiI", body)))
                elif flags == 0x41 and nr:
                    self.ops.append((kind, body))
                    s.sendall(head(kind, 0x42, nr, struct.pack("<iiI", -22 if self.refuse else 0, 0, 0)))
            self.lost += 1; s.close()

    def cmdline(self):
        con = None
        while True:  # one reader; a new caller replaces the old one, unread text and all
            ready = select.select([self.cmd] + [con] * bool(con), [], [], 5)[0]
            if self.cmd in ready:
                if con: con.close()
                con = self.cmd.accept()[0]
            elif con in ready:
                words = con.recv(256).decode().split(" ")
                if words == [""]:
                    con.close(); con = None
                elif words[0] == "protobufcfg":
                    self.settings[words[1]] = int(words[2]); time.sleep(0.4)


class InNet:
    """Code in this block runs in the network of `pid` (this thread only)."""
    def __init__(self, pid): self.pid = pid
    def __enter__(self): self.old = os.open("/proc/thread-self/ns/net", os.O_RDONLY); enter(self.pid)
    def __exit__(self, *a): libc.setns(self.old, 0x40000000); os.close(self.old)


def thread_in(pid, f, *a):
    def go():
        enter(pid); f(*a)
    threading.Thread(target=go, daemon=True).start()


def main():
    print("building ...", flush=True)
    good, rogue = make_pki(W/"pki"), make_pki(W/"rogue")
    rsa = make_pki(W/"rsa", rsa=True)
    runner = W/"mipsrun"
    sh("gcc", "-O2", "-w", "-o", str(runner), str(HERE/"mipsrun.c"))
    v1 = build_agent(W/"agent-1", [good, rsa])
    v2 = build_agent(W/"agent-2", [good, rsa], ('VERSION "2.1"', 'VERSION "2.2"'))
    dead = build_agent(W/"agent-dead", [good, rsa], ('"/api/camera/poll"', '"/api/camera/pole"'))
    h264 = W/"cam.h264"
    sh("ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=640x360:rate=15", "-t", "8", "-c:v", "libx264", "-g", "30", "-bf", "0", "-pix_fmt", "yuv420p", "-b:v", "900k", "-f", "h264", str(h264))
    server = W/"server"
    shutil.copytree(REPO/"server", server, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(v1, server/"camera_files/roost/roost-agent")
    shutil.copytree(REPO/"tools", W/"tools", ignore=shutil.ignore_patterns("__pycache__"))

    world, cam = spawn_ns(), spawn_ns()
    kids.extend((world, cam))
    with InNet(world):
        veth("v0", "wlan0", cam); up("lo")
        for i, ip in enumerate(("192.168.50.1", HOME, CLOUD, OTHER, "1.1.1.1")):
            addr("v0" + (f":{i}" if i else ""), ip, "255.255.255.0")
    cf = Cloudflare(); cf.pki = good
    thread_in(world, cf.serve)
    thread_in(world, dns, "192.168.50.1")
    thread_in(world, lambda: [s.accept() for s in [socket.create_server((OTHER, 443))] for _ in iter(int, 1)])
    with InNet(cam):
        up("lo"); addr("wlan0", "192.168.50.20", "255.255.255.0"); default("192.168.50.1")
    thread_in(cam, rtsp_camera, h264)

    def in_world(cmd, **k):
        p = subprocess.Popen(cmd, preexec_fn=lambda: (enter(world), os.setsid()), **k)
        kids.append(p.pid)
        return p
    (W/"data").mkdir()
    cfg = re.sub(r"(?m)^data_dir:.*", f"data_dir: {W}/data", (server/"config.yaml").read_text())
    (W/"config.yaml").write_text(cfg)
    env = dict(os.environ, ROOST_CONFIG=str(W/"config.yaml"), VICO_CONFIG=str(W/"config.yaml"), ROOST_DATA_DIR=str(W/"data"), VICO_DATA_DIR=str(W/"data"), PYTHONDONTWRITEBYTECODE="1")
    slog = open(W/"server.log", "w")

    def roost():
        p = in_world([sys.executable, "-u", str(server/"server.py")], env=env, stdout=slog, stderr=slog)
        until(lambda: reach("127.0.0.1", 8787) == "reachable", 20)
        return p
    enter(world)  # this thread acts as the user's browser from here on
    srv = roost()

    # ---- set up in Roost, like in the web page
    api("/api/remote", "PUT", {"enabled": True, "url": f"https://{NAME}", "password": "a long test password"})
    r = api("/api/camera/setup", "POST", {"home": HOME, "url": NAME, "install": "yes"})
    check("camera set up in Roost", r.get("paired") and r["url"] == f"https://{NAME}" and api("/api/live")["url"] == "camera", r)
    check("bad addresses are refused", all(api("/api/camera/setup", "POST", d).get("http") == 400 for d in ({"url": "http://x.example.com"}, {"home": "roost.local"}, {"home": "", "url": ""})))
    card = R/"tmp/sdcard"
    for d in ("tmp/sdcard/DCIM/a", "config", "etc", "system"):
        (R/d).mkdir(parents=True)
    zipfile.ZipFile(BytesIO(api("/api/camera/card.zip"))).extractall(card)
    check("card files are complete", sorted(p.relative_to(card).as_posix() for p in card.rglob("*") if p.is_file()) == ["debug.sh", "hardware_test.conf", "roost/app.sh", "roost/roost-agent", "roost/roost.conf", "roost/start.sh"])
    # The only change to the scripts: programs for the camera's processor go through mipsrun.
    s = (card/"roost/start.sh").read_text()
    t = s.replace('        "$__bin" "$@"', f'        {runner} "$__bin" "$@"').replace('"$__bin.new" --trial', f'{runner} "$__bin.new" --trial')
    assert t.count(str(runner)) == 2
    (card/"roost/start.sh").write_text(t)
    (R/"etc/resolv.conf").write_text("nameserver 192.168.200.1\nnameserver 192.168.50.1\n")
    (R/"tmp/wakeup_type").write_text("0\n")
    (R/"mounts").write_text(f"x {R}/config jffs2 rw 0 0\n")
    cenv = dict(os.environ, ROOST_TEST_NET="1", ROOT=str(R), ROOST_CARD=str(card), ROOST_CFG=str(R/"config"), ROOST_TMP=str(R/"tmp"), ROOST_MOUNTS=str(R/"mounts"), ROOST_REPORT_WAIT="0", ALARM_DIV="12")
    clog = open(W/"camera.log", "w")
    group = []

    def power_on(script):
        p = subprocess.Popen(["dash", str(script)], env=cenv, stdout=clog, stderr=clog, preexec_fn=lambda: (os.setsid(), enter(cam)))
        group[:] = [p.pid]; kids.append(p.pid)

    def power_off():
        subprocess.run(["pkill", "-9", "-s", str(group[0])]); time.sleep(0.5)
    info = lambda: api("/api/camera")
    status = lambda: (card/"roost/status.txt").read_text()
    mp4 = b"\0\0\0\x18ftypisom" + os.urandom(3_000_000)
    (card/"DCIM/a/old.mp4").write_bytes(mp4)
    with InNet(cam):
        check("before: the camera can reach the internet", reach(OTHER, 443) == "reachable")

    # ---- at home
    power_on(card/"debug.sh")
    i = until(lambda: (d := info())["online"] and d, 40) or info()
    check("connects at home", i["online"] and i["via"] == "home" and i["info"].get("agent") == "2.1", (i, clog and (W/"camera.log").read_text()[-600:]))
    with InNet(cam):
        check("internet is blocked", reach(OTHER, 443) != "reachable" and i["info"].get("internet_blocked"))
    ev = [e["event"] for e in api("/api/events")["events"]]
    check("a motion wake becomes one visit, polls do not fill the log", ev.count("pir_wake") == 1 and len(ev) < 5, ev)
    check("installed on the camera for starts without the card", until(lambda: (R/"config/app.sh").exists() and (R/"config/roost/roost-agent").read_bytes() == v1.read_bytes(), 10))
    (card/"DCIM/a/new.mp4").write_bytes(mp4)
    clips = lambda: sorted((W/"data/clips").glob("*.mp4"))
    check("a new recording arrives unharmed, the old one stays", until(lambda: len(clips()) == 1 and clips()[0].read_bytes() == mp4, 60), clips())
    check("status.txt says so", until(lambda: "yes, on the home network" in status(), 5), status())

    # ---- somewhere else: Roost's home address does not exist there
    with InNet(world):
        io_down = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); from net import *; io(0x8914, 'v0:1', struct.pack('<H', 0))", str(HERE)])
    globals()["HOME"] = "127.0.0.1"  # where this script reaches Roost from now on
    i = until(lambda: (d := info())["via"] == "tunnel" and d["online"] and d, 90) or info()
    check("away: connects through the web address", i["via"] == "tunnel", (i, status()))
    path, h, body = cf.last
    check("the key itself never travels", json.loads((W/"data/camera.json").read_text())["key"].encode() not in body + json.dumps(h).encode())
    with InNet(cam):
        check("away: everything else is still blocked", reach(OTHER, 443) != "reachable" and reach("1.1.1.1", 443) != "reachable")
        opened = {l.split()[1] for l in routes().splitlines()[1:] if len(l.split()) > 7 and l.split()[7] == "FFFFFFFF"}
        allowed = {socket.inet_aton(x)[::-1].hex().upper() for x in (HOME_IP, CLOUD)}
        check("only Roost's own addresses are opened", opened <= allowed and opened, (opened, allowed))
    r = urllib.request.Request(f"http://127.0.0.1:8787{path}", body, h, method="POST")
    try: code = urllib.request.urlopen(r).status
    except urllib.error.HTTPError as e: code = e.code
    check("a recorded call cannot be used again", code == 401, code)
    h2 = {**h, "X-Roost-Nonce": "0" * 32}
    try: code = urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:8787{path}", body, h2, method="POST")).status
    except urllib.error.HTTPError as e: code = e.code
    check("a changed call is refused", code == 401, code)
    cf.chunked = True
    (card/"DCIM/a/away.mp4").write_bytes(mp4[:-9])
    check("away: recordings arrive, also behind a chunking proxy", until(lambda: len(clips()) == 2 and clips()[1].read_bytes() == mp4[:-9], 60))
    cf.chunked = False

    # ---- live video on demand
    before = rtp_camera.sessions
    time.sleep(6)
    check("no video is sent while nobody watches", rtp_camera.sessions == before == 0 and api("/api/live")["state"] in ("idle", "off"), (rtp_camera.sessions, api("/api/live")))
    live = until(lambda: api("/api/status")["live"] == "live", 60, 1)
    check("live video starts when Roost is open", live, (api("/api/live"), rtp_camera.sessions))
    pl = api("/hls/index.m3u8")
    segs = re.findall(r"#EXTINF:([\d.]+)", pl.decode()) if isinstance(pl, bytes) else []
    check("video plays at the right speed", segs and all(1.5 < float(x) < 3 for x in segs[:-1] or segs), pl)
    jpg = api("/live.jpg")
    check("there is a live picture", isinstance(jpg, bytes) and jpg[:2] == b"\xff\xd8" and len(jpg) > 5000)
    good_ts = until(lambda: (seg := sorted((W/"data/hls").glob("*.ts"))[-2]) and subprocess.run(["ffmpeg", "-v", "error", "-i", str(seg), "-f", "null", "-"], capture_output=True, text=True).stderr == "", 15)
    check("video decodes without errors", good_ts)
    check("video stops when nobody watches", until(lambda: api("/api/live")["state"] == "idle", 75, 2), api("/api/live"))

    # ---- restart
    api("/api/camera/restart", "POST", {})
    check("restart reaches the camera", until(lambda: "/usr/bin/reboot" in (R/"tmp/ran").read_text(), 20))
    power_off(); (R/"tmp/roost-agent.lock").unlink(); (R/"tmp/wakeup_type").write_text("8\n")

    # ---- a man in the middle
    cf.tamper = True; (R/"tmp/ran").write_text("")
    power_on(R/"config/app.sh")
    check("a forged order is ignored", until(lambda: "not this camera's Roost" in status(), 60) and (R/"tmp/ran").read_text() == "", status())
    cf.tamper = False; cf.pki = rogue
    check("a false certificate is refused", until(lambda: "certificate" in status(), 90), status())
    cf.pki = rsa
    check("RSA certificates work, and the camera recovers by itself", until(lambda: "yes, through" in status(), 90), status())
    check("starts from the camera without the card's script", info()["online"])
    cf.pki = good

    # ---- updates
    def swap(agent):
        nonlocal srv
        srv.kill(); srv.wait(); shutil.copy(agent, server/"camera_files/roost/roost-agent"); srv = roost()
        return until(lambda: (d := info())["online"] and d, 80)
    i = swap(dead)
    check("Roost offers its newer camera software", i and i["new_version"], i)
    api("/api/camera/update", "POST", {})
    i = until(lambda: (d := info())["last_update"] and d, 120)
    check("a broken update is undone by itself", i and "old one is back" in i["last_update"]["result"], i)
    i = until(lambda: (d := info())["online"] and d["info"].get("agent") and d, 30)
    check("the old version carries on", i and i["info"]["build"] == hashlib.sha256(v1.read_bytes()).hexdigest()[:12], i)
    check("and is still what the camera starts with", all((p/"roost/roost-agent").read_bytes() == v1.read_bytes() for p in (card, R/"config")))
    swap(v2)
    api("/api/camera/update", "POST", {})
    i = until(lambda: (d := info())["last_update"] and d, 120)
    check("a good update installs", i and i["last_update"]["result"] == "finished" and i["info"]["agent"] == "2.2" and not i["new_version"], i)
    check("and is kept for the next start", all((p/"roost/roost-agent").read_bytes() == v2.read_bytes() for p in (card, R/"config")))
    power_off(); (R/"tmp/roost-agent.lock").unlink()
    (card/"roost/roost-agent").write_bytes(v1.read_bytes())  # an old card is put back in
    power_on(card/"debug.sh"); time.sleep(4)
    check("an old card does not undo the update on the camera", (R/"config/roost/roost-agent").read_bytes() == v2.read_bytes())

    # ---- buttons and settings
    stockapp = StockProgram(R/"tmp")
    st = lambda: api("/api/status")["status"]
    until(lambda: st()["controls"], 60)
    press = lambda c, v=None: api("/api/ha/command", "POST", {"command": c, "value": v})
    t0 = time.time(); r = press("white_light", True)
    check("the light button reaches the camera", r["applied_to_camera"] and until(lambda: stockapp.ops == [(0x710, struct.pack("<I", 2))], 20) and until(lambda: info()["info"].get("light"), 10), (r, stockapp.ops, st()))
    print(f"     (nobody watching: {time.time() - t0:.1f} s)")
    check("the camera program's own question is answered at once", stockapp.no == [(0x407, 77, (-38, 0, 0))], stockapp.no)
    time.sleep(6)
    check("the connection is kept while the light is on", stockapp.lost == 0 and st()["light"])
    press("white_light", False)
    check("light off goes back to the camera's night setting", until(lambda: stockapp.ops[-1] == (0x711, b""), 15) and until(lambda: not info()["info"].get("light"), 10) and not st()["light"], stockapp.ops)
    n = len(stockapp.ops); press("audible_alarm")
    check("the siren sounds once", until(lambda: len(stockapp.ops) > n, 15) and (time.sleep(8) or stockapp.ops[n:] == [(0x712, b"")]), stockapp.ops)
    stockapp.refuse = True; press("audible_alarm")
    check("a refusal is shown", until(lambda: "refused" in st()["control_error"], 20), st())
    stockapp.refuse = False
    n = len(stockapp.ops); api("/api/settings", "POST", {"image": {"nightVisionMode": 1}, "audio": {"alarmVolume": 40}})
    (R/"tmp/ran").write_text("")
    check("night color and alarm volume count at once", until(lambda: stockapp.settings == {"nightVisionMode": 1, "audioAlarmvol": 40}, 20) and until(lambda: stockapp.ops[n:] == [(0x711, b"")], 15) and until(lambda: not info()["settings_waiting"], 10), (stockapp.settings, stockapp.ops))
    # during live video
    beat = time.time() + 40
    while time.time() < beat and api("/api/status")["live"] != "live": time.sleep(1)
    n = len(stockapp.ops); t0 = time.time(); press("white_light", True)
    ok = until(lambda: len(stockapp.ops) > n, 15, 0.1); took = time.time() - t0
    check("and works quickly during live video", ok and took < 9 and api("/api/status")["live"] == "live", (took, api("/api/status")["live"]))
    print(f"     (while watching: {took:.1f} s)")
    n = len(stockapp.ops); t0 = time.time(); press("white_light", False)
    ok = until(lambda: len(stockapp.ops) > n, 15, 0.1); print(f"     (the next press: {time.time() - t0:.1f} s)")
    check("the video keeps running", ok and (time.sleep(5) or api("/api/status")["live"] == "live"))
    api("/api/settings", "POST", {"pir": {"pirSensitivity": "high", "pirRecordTime": "20s", "pirCooldown": "60s", "pirSensor": True}, "image": {"mirrorFlip": 1}})
    ok = until(lambda: "/usr/bin/reboot" in (R/"tmp/ran").read_text(), 60)
    check("motion settings are stored, then the camera restarts once", ok and stockapp.settings == {"nightVisionMode": 1, "audioAlarmvol": 40, "detectSensitivity": 10, "detectPushRecPeriod": 20000, "coolDownSec": 60, "coolDownEnable": 1, "detectEnable": 1, "mirorFlipStatus": 1}, stockapp.settings)
    power_off(); (R/"tmp/roost-agent.lock").unlink(); (R/"tmp/ran").write_text(""); power_on(card/"debug.sh")
    until(lambda: st()["controls"], 60); time.sleep(12)
    check("and not again after that", not (R/"tmp/ran").read_text() and not info()["settings_waiting"])
    stockapp.up = False

    # ---- firmware: build it in Roost, send it, "flash" it and start from it
    stock = os.environ.get("ROOST_TEST_STOCK_FW")
    until(lambda: info()["online"], 60)
    check("a wrong file is refused as firmware", api("/api/ota/firmware", "POST", raw=b"x" * 2_000_000).get("http") == 400)
    if stock:
        data = Path(stock).read_bytes()
        forced = bytearray(data); forced[0xA4] = 1
        check("firmware that overwrites everything is refused", "overwrite every part" in api("/api/ota/firmware", "POST", raw=bytes(forced)).get("error", ""))
        base = api("/api/ota/firmware?filename=stock.fw", "POST", raw=data)["firmware"]["id"]
        r = api(f"/api/ota/build?mode=remote&url={NAME}&home={HOME}&scrub=1&base={base}", "POST", raw=b"")
        check("Roost builds a firmware", r.get("ok"), r)
        fw = r["firmware"]
        data = api(f"/api/ota/firmware/{fw['id']}/file")
        job = lambda: api("/api/cameras/birdfeeder/ota/status")
        (R/"tmp/ran").write_text("")
        r = api(f"/api/cameras/birdfeeder/ota/deploy?firmware={fw['id']}", "POST", raw=b"")
        check("and sends it to the camera", r.get("ok") and r["camera"]["current_job"], r)
        ok = until(lambda: "/usr/bin/reboot" in (R/"tmp/ran").read_text(), 200, 1)
        check("firmware reaches the card unharmed and the camera restarts", ok and (card/"upgrade.fw").read_bytes() == data, job())
        check("Roost says it is installing", (job()["current_job"] or {}).get("status") == "rebooting", job())
        power_off(); (R/"tmp/roost-agent.lock").unlink()

        # What the stock updater does: unpack system.bin from the card's file and write it to /system.
        sys.path.insert(0, str(REPO/"tools")); import build_roost_fw as tool
        sq = tool.Squash(tool.read_zip(tool.split((card/"upgrade.fw").read_bytes())[2])["upgrade/system.bin"])
        kids_ = sq.root["kids"]
        (R/"system/roost").mkdir(); (R/"system/bin").mkdir()
        for name, node in kids_["roost"]["kids"].items():
            (R/"system/roost"/name).write_bytes(sq.content(node)); (R/"system/roost"/name).chmod(node["mode"] & 0o777)
        (R/"system/bin/dev_app").write_bytes(sq.content(kids_["bin"]["kids"]["dev_app"]))
        check("the camera program in it has no VicoHome address left", b"\0node-matcher-prod.vicohome.io\0" not in (R/"system/roost/dev_app").read_bytes())
        # A stand-in for the stock program, and the emulator for the agent. Everything else is as built.
        (R/"system/roost/dev_app").write_text('#!/bin/sh\necho "$@" >> /config/dev_app.started\nexec sleep 100000\n')
        s = (R/"system/roost/start.sh").read_text()
        (R/"system/roost/start.sh").write_text(s.replace('        "$__bin" "$@"', f'        {runner} "$__bin" "$@"').replace('"$__bin.new" --trial', f'{runner} "$__bin.new" --trial'))
        for d in ("/system", "/config"): Path(d).mkdir(exist_ok=True)
        (W/"boot.sh").write_text(f"mount --make-rprivate / && mount --bind {R}/system /system && mount --bind {R}/config /config && exec dash /system/bin/dev_app --from-boot\n")

        def power_on_flashed():
            p = subprocess.Popen(["unshare", "-m", "sh", str(W/"boot.sh")], env=cenv, stdout=clog, stderr=clog, preexec_fn=lambda: (os.setsid(), enter(cam)))
            group[:] = [p.pid]; kids.append(p.pid)
        power_on_flashed(); time.sleep(12)
        check("the file is left for the stock updater on the first start", (card/"upgrade.fw").exists() and "started" in (card/"roost/firmware.state").read_text())
        power_off(); (R/"tmp/roost-agent.lock").unlink(); power_on_flashed()
        i = until(lambda: (d := job())["history"] and not d["current_job"] and d, 60) or job()
        check("and moved away on the second, so it is not installed again and again", not (card/"upgrade.fw").exists() and (card/"roost/last-upgrade.fw").exists(), i)
        check("Roost reports success because the camera runs the new firmware", i["history"][0]["status"] == "succeeded" and i["system"] == fw["build"], i)
        check("the stock program is started with its own arguments", (R/"config/dev_app.started").read_text().split() == ["--from-boot"] * 2)

        power_off(); (R/"tmp/roost-agent.lock").unlink()
        shutil.move(card/"roost", W/"card-roost"); shutil.move(card/"debug.sh", W/"card-debug.sh")
        shutil.rmtree(R/"config"); (R/"config").mkdir()
        t0 = time.time(); power_on_flashed()
        i = until(lambda: (d := job())["online"] and (d["last_seen"] or 0) >= t0 and d, 60)
        with InNet(cam):
            check("with an empty card and after a factory reset it still finds Roost, and only Roost", i and i["system"] == fw["build"] and reach(OTHER, 443) != "reachable", i or job())
        power_off(); (R/"tmp/roost-agent.lock").unlink()
        if (card/"roost").exists(): (card/"roost").rename(W/"card-leftover")
        shutil.move(W/"card-roost", card/"roost"); power_on(W/"card-debug.sh")
        until(lambda: info()["last_seen"] > time.time() - 5, 30)
    else:
        print("SKIP firmware: set ROOST_TEST_STOCK_FW to your stock .fw file")

    # ---- a different Roost
    api("/api/camera/setup", "POST", {"new_key": True})
    check("after a new key the old card is refused", until(lambda: "refused the camera" in status(), 60) and not info()["online"], status())
    power_off()


try:
    main()
except Exception:
    import traceback
    traceback.print_exc(); results.append(False)
finally:
    subprocess.run(["pkill", "-9", "-f", str(W)])
    for p in kids:
        try: os.kill(p, 9)
        except OSError: pass
if not all(results):
    for n in ("server.log", "camera.log"):
        if (W/n).exists(): print(f"--- {n}\n" + (W/n).read_text()[-2500:])
print("ALL PASS" if results and all(results) else "SOME FAILED", f"({sum(results)}/{len(results)})", W)
sys.exit(not all(results))
