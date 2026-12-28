#!/usr/bin/env python3
"""End-to-end test of the camera agent. Linux, root, gcc, clang + lld, ffmpeg and openssl.

    python3 e2e.py path/to/mbedtls

Runs the real MIPS program (through mipsrun.c) and the real card scripts in a network namespace that
plays the camera, against the real Roost server in another one. A stand-in for Cloudflare sits between
them for the "away from home" half. The agent never runs outside those namespaces.
"""
import select, base64, ctypes, hashlib, http.client, json, os, re, shutil, signal, socket, ssl, struct, subprocess, sys, tempfile
import threading, time, urllib.request, zipfile
from pathlib import Path
from io import BytesIO
from net import *

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
MBED = Path(sys.argv[1]).resolve()
W = Path(tempfile.mkdtemp(prefix="roost-e2e-", dir="/var/tmp"))
R = W / "camera"
HOME, CLOUD, CLOUD2, OTHER, NAME = "192.168.7.20", "104.21.5.5", "172.67.9.9", "47.90.1.2", "roost.example.com"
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
        self.long = False  # whether it answers a web socket at Cloudflare's length, which the chip cannot take
        self.kept, self.cut = lambda: None, 0  # the address and port that the Wi-Fi chip keeps for itself

    def serve(self, ip):
        s = socket.create_server((ip, 443))
        while True:
            c, _ = s.accept()
            threading.Thread(target=self.one, args=(c,), daemon=True).start()

    def one(self, raw):
        try:
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain(self.pki/"chain.pem", self.pki/"leaf.key")
            raw_name = raw.getsockname()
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
                if h.get("Upgrade", "").lower() != "websocket" and self.kept() == raw_name:
                    self.cut += 1; time.sleep(30); return
                assert h["Host"] in (NAME, NAME + ":443"), h
                if h.get("Upgrade", "").lower() == "websocket":  # passed through both ways, like cloudflared does
                    up = socket.create_connection(("127.0.0.1", 8787))
                    up.sendall("\r\n".join([line.decode().strip(), *(f"{k}: {v}" for k, v in h.items()), "Cf-Ray: 1", "Cf-Connecting-Ip: 203.0.113.9", "", ""]).encode())
                    def back():
                        try:
                            while d := up.recv(4096): c.sendall(d)
                        except OSError: pass
                        for k in (c, up):
                            try: k.shutdown(2)
                            except OSError: pass
                    threading.Thread(target=back, daemon=True).start()
                    while d := f.read1(4096): up.sendall(d)
                    up.shutdown(2); up.close(); return
                body = f.read(int(h.get("Content-Length", 0)))
                self.calls += 1
                self.last = (path, dict(h), body)
                up = http.client.HTTPConnection("127.0.0.1", 8787, timeout=60)
                up.request(method, path, body, {**h, **({"Cf-Ray": "1"} if self.long else {}), "Cf-Connecting-Ip": "203.0.113.9", "X-Forwarded-Proto": "https"})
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
        ans = b"\xc0\x0c\0\5\0\1\0\0\0\x3c\0\4\1x\xc0\x12" + b"\xc0\x0c\0\1\0\1\0\0\0\x3c\0\4" + socket.inet_aton(CLOUD2) + b"\xc0\x0c\0\1\0\1\0\0\0\x3c\0\4" + socket.inet_aton(CLOUD)
        s.sendto(q[:2] + b"\x81\x80\0\1\0\3\0\0\0\0" + q[12:] + ans, a)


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
            r = req(); assert re.match(r"DESCRIBE rtsp://127\.0\.0\.1/(Sub|Main)Stream RTSP/1\.0", r), r
            if r.split("/")[3].split()[0] == rtp_camera.missing:
                time.sleep(2); c.close(); return
            rtp_camera.picture = r.split("/")[3].split()[0]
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
                    if kind in (6, 9, 7, 8):
                        continue
                    if kind == 5 and frame % 2 == 0:  # as the camera does: everything of a frame as one unit, and 5 bytes too many
                        n = sps + b"\0\0\0\1" + pps + b"\0\0\0\1" + n + b"\x55" * 5; kind = 7
                    last = True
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
    s.settimeout(0.5)
    while True:
        if rtp_camera.off:  # as when hardware_test.conf is missing
            s.close()
            while rtp_camera.off: time.sleep(0.2)
            s = socket.create_server(("127.0.0.1", 554)); s.settimeout(0.5)
        try: c, _ = s.accept()
        except TimeoutError: continue
        c.settimeout(None)
        threading.Thread(target=one, args=(c,), daemon=True).start()


class rtp_camera:
    off = False
    sessions = 0
    picture = ""  # MainStream or SubStream
    missing = ""  # the one this camera does not serve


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


VERSION = re.search(r'define VERSION "(.+?)"', (Path(__file__).resolve().parents[1]/"roost_agent.c").read_text())[1]


class StockProgram:
    """The stock dev_app as the agent sees it: two local sockets, three bytes of its memory, the shared
    memory with the sound, and the ring it plays speech from. All of it behaves as its machine code does."""
    MEM = {0x75692c: 0x906211ec, 0x477fb0: 0x9043b79c}
    SHM = 0x418710

    def __init__(self, root):
        self.ops, self.settings, self.no, self.lost, self.up = [], {}, [], 0, True
        self.refuse, self.root, self.played, self.talks, self.talk_ended = False, root, b"", [], 0
        tmp = root/"tmp"
        self.path = tmp/"addx_webrtc_ipc.sock"
        (root/"proc/1").mkdir(parents=True); (root/"proc/1/stat").write_text("1 (init) S 0 1 1\n"); (root/"dev").mkdir(exist_ok=True)
        (root/"proc/88").mkdir(); (root/"proc/88/stat").write_text("88 (dev_app) S 1 88 88 0 -1 4194560\n")
        with open(root/"proc/88/mem", "wb") as f:
            for at, v in self.MEM.items():
                f.seek(at); f.write(struct.pack("<I", v))
            f.seek(0x96b79c); f.write(bytes([83, 0x10, 0]) + struct.pack("<H", 3987)); f.truncate(0x980000)
        libc.shmget.restype = ctypes.c_int; libc.shmat.restype = ctypes.c_void_p
        self.shm = libc.shmget(0x10abcdef, self.SHM, 0o1666)
        assert self.shm >= 0
        self.ring = libc.shmat(self.shm, None, 0)
        threading.Thread(target=self.microphone, daemon=True).start()
        self.cmd = socket.socket(socket.AF_UNIX); self.cmd.bind(str(tmp/"debug_socket")); self.cmd.listen(5)
        threading.Thread(target=self.client, daemon=True).start()
        threading.Thread(target=self.cmdline, daemon=True).start()

    def byte(self, at, value=None):
        with open(self.root/"proc/88/mem", "r+b") as f:
            f.seek(at)
            if value is None: return f.read(1)[0]
            f.write(bytes([value]))
    awake = property(lambda self: self.byte(0x9211ec) == 0)

    def microphone(self):
        """AAC and telephone sound, and pictures in between, like the real buffer."""
        r = subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=f=700:r=16000", "-t", "20", "-ac", "1", "-c:a", "aac", "-b:a", "24k", "-f", "adts", "-"], capture_output=True).stdout
        frames, at = [], 0
        while at + 7 <= len(r):
            n = (r[at + 3] & 3) << 11 | r[at + 4] << 3 | r[at + 5] >> 5
            frames.append(r[at:at + n]); at += n
        put = lambda off, b: ctypes.memmove(self.ring + off, b, len(b))
        place, room, i, t0 = 8190, 0x280000 - 5000, 0, time.time()  # both wrap around soon
        put(0x1c4, struct.pack("<I", place))
        while self.up:
            for kind, data in ((0, b"\0\0\0\1video"), (1, frames[i % len(frames)]), (2, b"\x7e" * 160)):
                if room + len(data) > 0x280000: room = 0
                put(0x98710 + room, data)
                put(0x2f0 + place * 38, struct.pack("<IIIIQQQ", kind, 1, len(data), room, 5_000_000_000 + i * 64000, 0, 0)[:38])
                room += len(data); place = (place + 1) % 8196
                put(0x1c4, struct.pack("<I", place))
            i += 1
            time.sleep(max(0, t0 + i * 0.064 - time.time()))

    def speaker(self, body, fd):
        one, total, ring, sixteen = struct.unpack_from("<IIII", body)
        name = body[16:48].split(b"\0")[0]
        self.talks.append((one, total, ring, sixteen, name))
        with open(self.root/"dev/shm/addx_audio_play", "r+b", buffering=0) as f:
            while self.up and fd is not None:
                ready = select.select([fd], [], [], 0.04)[0]
                if ready: os.read(fd, 8)
                f.seek(0); magic, ver, size, room, wp, rp, state = struct.unpack("<7I", f.read(28))
                assert (magic, ver, size, room) == (0xa4ad, 1, total, ring) and total == 64 + ring
                if state != 1: break
                def take(n):
                    nonlocal rp
                    f.seek(64 + rp); b = f.read(min(n, room - rp)); f.seek(64); b += f.read(n - len(b)); rp = (rp + n) % room
                    return b
                while (wp - rp) % room >= 8:
                    n = struct.unpack("<II", take(8))[0]
                    assert 1 <= n <= 0x1000
                    self.played += take(n)
                    f.seek(20); f.write(struct.pack("<I", rp)); f.flush()
        os.close(fd)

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
            try:
                while True:
                    h, fds, _, _ = socket.recv_fds(s, 16, 4)
                    if not h: break
                    magic, ver, size, kind, flags, nr, n = struct.unpack("<HBBHHII", h)
                    assert (magic, ver, size) == (0xA4C0, 2, 16) and n <= 0x40000
                    body = s.recv(n, socket.MSG_WAITALL) if n else b""
                    if flags & 2:
                        self.no.append((kind, nr, struct.unpack("<iiI", body)))
                    elif flags == 0x41 and nr:
                        self.ops.append((kind, body))
                        s.sendall(head(kind, 0x42, nr, struct.pack("<iiI", -22 if self.refuse else 0, 0, 0)))
                    elif kind == 0x601:
                        assert flags == 0x14 and len(body) == 48 and len(fds) == 1, (flags, len(body), fds)
                        threading.Thread(target=self.speaker, args=(body, fds[0]), daemon=True).start()
                    elif kind == 0x602:
                        self.talk_ended += 1
            except OSError:
                pass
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
                elif words[0] == "ss":
                    self.byte(0x9211ec, self.byte(0x9211ec) ^ 1)


class WifiChip:
    """The Wi-Fi chip and its service. It stays on while the camera sleeps and keeps one web socket open."""
    def __init__(self, root, cam):
        self.root, self.cam = root, cam
        self.messages, self.woken, self.deaf, self.only = [], 0, False, "ws://"
        self.info, self.sock, self.on_wake, self.auths = None, None, lambda: None, 0
        self.restless, self.likes, self.wifi = 0, None, 1
        self.seen, self.listeners = [], set()  # what the sensors saw, and who has asked for it by name
        s = self.service = socket.socket(socket.AF_UNIX); s.bind(str(root/"tmp/dbus-addx.mcu.daemon")); s.listen(5)
        threading.Thread(target=self.listen, daemon=True).start()
        thread_in(cam, self.link)

    def moved(self, kind=0):
        """The motion sensor sees something, or (1) somebody presses the button. Only those who have asked before get it."""
        if self.listeners: self.seen.append(bytes(8) + bytes([1, kind]) + bytes(6) + struct.pack("<I", 4) + b"\1\2\3\4")

    def power(self):
        """When the camera goes to sleep or starts, the real one connects anew, more than once."""
        self.restless = 2
        if self.sock:
            try: self.sock.shutdown(2)
            except OSError: pass

    def listen(self):
        while True:
            c = self.service.accept()[0]
            threading.Thread(target=self.talk, args=(c,), daemon=True).start()

    def talk(self, c):
            while m := c.recv(0x20f4, socket.MSG_WAITALL):
                if len(m) < 0x20f4: return
                assert len(m) == 0x20f4 and m[:4] == b"\xa5\x5a\xa5\x5a" and m[0x48:0x57] == b"addx.mcu.daemon"
                if m[0x88]:  # a question
                    q = m[0x8c:0xcc].split(b"\0")[0].decode().removeprefix("method.addx.mcu.get.")
                    if q == "event.info":
                        self.listeners.add(m[8:0x48].split(b"\0")[0])
                        e = self.seen.pop(0) if self.seen else b""
                    else: e = {"wifi.status": bytes([self.wifi]) + b"Garden".ljust(65, b"\0") + struct.pack("<i", -61), "usb.pin.vol": struct.pack("<I", 5120), "charge.info": struct.pack("<BHH", 57, 3700, 4489) + bytes(68)}.get(q, b"")
                    a = m[:8] + m[0x48:0x88] + m[8:0x48] + struct.pack("<I", 1) + m[0x8c:0xcc] + struct.pack("<iI", len(e) or -1, len(e)) + e
                    c.sendall(a + bytes(0x20f4 - len(a))); continue
                what, n = m[0x8c:0xd0].split(b"\0")[0].decode(), struct.unpack_from("<I", m, 0xd0)[0]
                body = m[0xd4:0xd4 + n]
                self.messages.append((what, body))
                if what.endswith("websocket.info"):
                    assert n == 552
                    f = lambda a, k: body[a:a + k].split(b"\0")[0].decode()
                    new = dict(server=f(0, 64), ip=f(64, 64), path=f(128, 64), token=f(192, 256), sn=f(448, 64), every=struct.unpack_from("<H", body, 512)[0], port=struct.unpack_from("<H", body, 514)[0])
                    if new != self.info:
                        self.info = new
                        if self.sock:
                            try: self.sock.shutdown(2)
                            except OSError: pass

    def link(self):
        while True:
            i = self.info
            if not i or not i["server"].startswith(self.only):  # any other way of writing it is an error to the chip
                time.sleep(0.3); continue
            try:
                s = self.sock = socket.create_connection((i["ip"], i["port"]), 5)
                s.settimeout(None)
                if self.only == "wss://":
                    ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
                    s = self.sock = ctx.wrap_socket(s, server_hostname=i["server"].split("//")[1].split(":")[0])
                s.sendall(f"GET {i['path']} HTTP/1.1\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nHost: {i['server'].split('//')[1]}\r\nSec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\nSec-WebSocket-Version: 13\r\n\r\n".encode())
                f = s.makefile("rb")
                assert b" 101 " in f.readline()
                while f.readline().strip(): pass
                def say(d):
                    b = json.dumps(d).encode(); k = os.urandom(4); assert len(b) < 65536
                    s.sendall(bytes([0x81]) + (bytes([128 | len(b)]) if len(b) < 126 else bytes([254]) + struct.pack(">H", len(b))) + k + bytes(x ^ k[j & 3] for j, x in enumerate(b)))
                say({"method": "AUTH", "status": "normal", "timestamp": 1, "accessToken": i["token"], "id": i["sn"], "clientType": "camera", "isWsReplaceMqtt": True, "hasKeepNormal": True})
                while h := f.read(2):
                    n = h[1] & 127
                    if n == 126: n = struct.unpack(">H", f.read(2))[0]
                    d = json.loads(f.read(n))
                    if d["method"] == "AUTH_RESPONSE":
                        self.likes = self.likes or sorted(d)
                        if self.restless > 0 or sorted(d) != self.likes: self.restless -= 1; break
                        self.auths += 1; say({"method": "KEEP_ALIVE", "reply": 0, "timestamp": 2})
                    if d["method"] == "WAKE_UP":
                        self.woken += 1
                        if not self.deaf: self.on_wake()
                f.close(); s.close()
            except (OSError, AssertionError, ValueError):
                pass
            time.sleep(0.5)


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
    v2 = build_agent(W/"agent-2", [good, rsa], (f'VERSION "{VERSION}"', 'VERSION "9.9"'))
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
        for i, ip in enumerate(("192.168.50.1", HOME, CLOUD, CLOUD2, OTHER, "1.1.1.1")):
            addr("v0" + (f":{i}" if i else ""), ip, "255.255.255.0")
    cf = Cloudflare(); cf.pki = good
    for ip in (CLOUD, CLOUD2): thread_in(world, cf.serve, ip)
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
    r = api("/api/camera/setup", "POST", {"home": HOME, "url": NAME, "install": "yes", "auto_update": "no"})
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
    def film(n):  # the outline of a recording: header, pictures, index
        d = os.urandom(n); return b"\0\0\0\x18ftypisom" + bytes(12) + struct.pack(">I", n + 8) + b"mdat" + d + b"\0\0\0\x10moov" + bytes(8)
    mp4, away, bird, big = film(3_000_000), film(2_999_991), film(2_900_000), film(6_000_000)
    (card/"DCIM/a/old.mp4").write_bytes(mp4)
    with InNet(cam):
        check("before: the camera can reach the internet", reach(OTHER, 443) == "reachable")

    # ---- at home
    power_on(card/"debug.sh")
    i = until(lambda: (d := info())["online"] and d, 40) or info()
    check("connects at home", i["online"] and i["via"] == "home" and i["info"].get("agent") == VERSION, (i, clog and (W/"camera.log").read_text()[-600:]))
    with InNet(cam):
        check("internet is blocked", reach(OTHER, 443) != "reachable" and i["info"].get("internet_blocked"))
    ev = [e["event"] for e in api("/api/events")["events"]]
    check("a motion wake becomes one visit, polls do not fill the log", ev.count("pir_wake") == 1 and len(ev) < 5, ev)
    check("installed on the camera for starts without the card", until(lambda: (R/"config/app.sh").exists() and (R/"config/roost/roost-agent").read_bytes() == v1.read_bytes(), 10))
    until((card/"roost/uploaded.txt").exists, 20); time.sleep(1)  # what is there before that counts as old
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
        allowed = {socket.inet_aton(x)[::-1].hex().upper() for x in (HOME_IP, CLOUD, CLOUD2, "192.168.50.1")}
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
    (card/"DCIM/a/away.mp4").write_bytes(away)
    check("away: recordings arrive, also behind a chunking proxy", until(lambda: len(clips()) == 2 and away in [c.read_bytes() for c in clips()], 60))
    cf.chunked = False

    # ---- live video on demand
    watch = lambda: api("/api/live/connect", "POST", {"id": "e2e-test"})["live"]
    until(lambda: not api("/api/status")["recording"], 60); time.sleep(3)  # the motion wake was recorded, until the camera's own recording came
    before = rtp_camera.sessions
    time.sleep(6)
    check("no video is sent while nobody watches", rtp_camera.sessions == before and api("/api/live")["state"] in ("idle", "off"), (rtp_camera.sessions, api("/api/live")))
    until(lambda: api("/api/status") and False, 8, 1)
    check("nor when Roost is only open in a browser", rtp_camera.sessions == before, rtp_camera.sessions)
    rtp_camera.missing = "SubStream"
    live = until(lambda: watch() == "live", 60, 1)
    check("and uses the other picture when the camera does not have the small one", rtp_camera.picture == "MainStream", rtp_camera.picture)
    rtp_camera.missing = ""
    check("live video starts after Connect", live, (api("/api/live"), rtp_camera.sessions))
    pl = until(lambda: isinstance(p := api("/hls/index.m3u8"), bytes) and p.count(b"#EXTINF") > 1 and p, 30, 1)
    segs = re.findall(r"#EXTINF:([\d.]+)", pl.decode()) if isinstance(pl, bytes) else []
    check("video plays at the right speed", segs and all(1.5 < float(x) < 3 for x in segs[:-1] or segs), pl)
    jpg = api("/live.jpg")
    check("there is a live picture", isinstance(jpg, bytes) and jpg[:2] == b"\xff\xd8" and len(jpg) > 5000)
    good_ts = until(lambda: (seg := sorted((W/"data/hls").glob("*.ts"))[-2]) and subprocess.run(["ffmpeg", "-v", "error", "-i", str(seg), "-f", "null", "-"], capture_output=True, text=True).stderr == "", 15)
    check("video decodes without errors", good_ts)
    check("video stops when nobody watches", until(lambda: api("/api/live")["state"] == "idle", 75, 2), api("/api/live"))
    until(lambda: watch() == "live", 60, 1); t0 = time.time()
    api("/api/live/disconnect", "POST", {"id": "e2e-test"})
    check("and at once after Disconnect", until(lambda: api("/api/live")["state"] == "idle", 5, 0.2) and isinstance(api("/snapshot.jpg"), bytes), api("/api/live"))

    # ---- the card was emptied: nothing tells the stock program to start its video server any more
    rtp_camera.off = True; test_conf = (card/"hardware_test.conf").read_bytes()
    (card/"hardware_test.conf").unlink(); shutil.move(R/"config/hardware_test.conf", W/"hardware_test.conf"); (R/"tmp/ran").write_text("")
    ok = until(lambda: watch() and "/usr/bin/reboot" in (R/"tmp/ran").read_text(), 60, 1)
    check("a missing video server is switched on again", ok and "rtsp=1" in (R/"config/hardware_test.conf").read_text() and "starts again" in info()["info"].get("video", ""), info())
    api("/api/live/disconnect", "POST", {"id": "e2e-test"})
    power_off(); (R/"tmp/roost-agent.lock").unlink(); (R/"tmp/ran").write_text(""); (card/"hardware_test.conf").write_bytes(test_conf); rtp_camera.off = False
    power_on(card/"debug.sh"); time.sleep(3); until(lambda: info()["online"], 60)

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
    check("a good update installs", i and i["last_update"]["result"] == "finished" and i["info"]["agent"] == "9.9" and not i["new_version"], i)
    check("and is kept for the next start", all((p/"roost/roost-agent").read_bytes() == v2.read_bytes() for p in (card, R/"config")))
    power_off(); (R/"tmp/roost-agent.lock").unlink()
    (card/"roost/roost-agent").write_bytes(v1.read_bytes())  # an old card is put back in
    power_on(card/"debug.sh"); time.sleep(4)
    check("an old card does not undo the update on the camera", (R/"config/roost/roost-agent").read_bytes() == v2.read_bytes())

    # ---- buttons and settings
    stockapp = StockProgram(R)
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
    while time.time() < beat and watch() != "live": time.sleep(1)
    keep = [True]
    thread_in(world, lambda: [(watch(), time.sleep(4)) for _ in iter(lambda: keep[0], False)])
    n = len(stockapp.ops); t0 = time.time(); press("white_light", True)
    ok = until(lambda: len(stockapp.ops) > n, 15, 0.1); took = time.time() - t0
    check("and works quickly during live video", ok and took < 9 and api("/api/status")["live"] == "live", (took, api("/api/status")["live"]))
    print(f"     (while watching: {took:.1f} s)")
    n = len(stockapp.ops); t0 = time.time(); press("white_light", False)
    ok = until(lambda: len(stockapp.ops) > n, 15, 0.1); print(f"     (the next press: {time.time() - t0:.1f} s)")
    check("the video keeps running", ok and (time.sleep(5) or api("/api/status")["live"] == "live"))

    # ---- sound and talking
    req = urllib.request.Request("http://127.0.0.1:8787/live/pieces?id=e2e-test&after=-1", headers={"Authorization": "Bearer a long test password"})
    with urllib.request.urlopen(req, timeout=20) as r:
        kinds, data = r.headers["X-Live-Codecs"], r.read()
    (W/"pieces.mp4").write_bytes(data)
    check("the page's player gets video and sound", kinds.startswith("avc1.") and kinds.endswith(", mp4a.40.2"), kinds)
    time.sleep(6)
    seg = W/"seg.ts"; shutil.copy(sorted((W/"data/hls").glob("*.ts"))[-2], seg)
    streams = json.loads(sh("ffprobe", "-v", "error", "-show_entries", "stream=codec_type,codec_name,start_time,duration,sample_rate", "-of", "json", str(seg)))["streams"]
    v_, a_ = ([x for x in streams if x["codec_type"] == k] for k in ("video", "audio"))
    check("sound and picture belong together", v_ and a_ and a_[0]["sample_rate"] == "16000" and abs(float(v_[0]["start_time"]) - float(a_[0]["start_time"])) < 0.6 and abs(float(v_[0]["duration"]) - float(a_[0]["duration"])) < 0.6, streams)
    err = subprocess.run(["ffmpeg", "-v", "error", "-i", str(seg), "-af", "volumedetect", "-f", "null", "-"], capture_output=True, text=True).stderr
    freq = subprocess.run(["ffmpeg", "-v", "error", "-i", str(seg), "-vn", "-f", "s16le", "-ac", "1", "-ar", "16000", "-"], capture_output=True).stdout
    pcm = struct.unpack(f"<{len(freq)//2}h", freq); cross = sum(1 for x, y in zip(pcm, pcm[1:]) if x < 0 <= y)
    check("the sound is what the microphone heard", not err and len(pcm) > 16000 and 680 < cross / (len(pcm) / 16000) < 720, (err, len(pcm), cross))

    def mulaw(x):
        sign, x = (0x80, -x) if x < 0 else (0, x); x = min(x, 32635) + 132; e = x.bit_length() - 8
        return ~(sign | e << 4 | x >> (e + 3) & 15) & 0xff
    import math
    words = bytes(mulaw(int(9000 * math.sin(2 * math.pi * 440 * i / 8000))) for i in range(24000))
    t0 = time.time()
    for i in range(0, len(words), 2000):
        r = api("/api/live/talk", "POST", raw=words[i:i + 2000]); time.sleep(max(0, t0 + (i + 2000) / 8000 - time.time()))
    until(lambda: len(stockapp.played) >= 95000, 8)
    pcm = struct.unpack(f"<{len(stockapp.played)//2}h", stockapp.played); cross = sum(1 for x, y in zip(pcm, pcm[1:]) if x < 0 <= y)
    check("speech comes out of the camera's speaker", r.get("ok") and stockapp.talks == [(1, 0x10040, 0x10000, 16, b"/addx_audio_play")] and 47000 <= len(pcm) <= 48000 and 435 < cross / (len(pcm) / 16000) < 445 and 8000 < max(pcm) < 9500, (r, stockapp.talks, len(pcm), cross, max(pcm or [0])))
    check("and the speaker is let go afterwards", until(lambda: stockapp.talk_ended == 1, 10) and not (R/"dev/shm/addx_audio_play").exists(), stockapp.talk_ended)
    check("still the same video", api("/api/status")["live"] == "live")
    check("the battery level comes from the camera", st()["battery"] == 83 and st()["charging"] is False and info()["info"]["millivolts"] == 3987, st())
    keep[0] = False; time.sleep(4.5); api("/api/live/disconnect", "POST", {"id": "e2e-test"})
    api("/api/settings", "POST", {"pir": {"pirSensitivity": "high", "pirRecordTime": "20s", "pirCooldown": "60s", "pirSensor": True}, "image": {"mirrorFlip": 1}})
    ok = until(lambda: "/usr/bin/reboot" in (R/"tmp/ran").read_text(), 60)
    check("motion settings are stored, then the camera restarts once", ok and stockapp.settings == {"nightVisionMode": 1, "audioAlarmvol": 40, "detectSensitivity": 10, "detectPushRecPeriod": 20000, "coolDownSec": 60, "coolDownEnable": 1, "sdRecordCooldownSec": 60, "sdRecordCooldownEnable": 1, "detectEnable": 1, "mirorFlipStatus": 1}, stockapp.settings)
    power_off(); (R/"tmp/roost-agent.lock").unlink(); (R/"tmp/ran").write_text(""); power_on(card/"debug.sh")
    until(lambda: st()["controls"], 60); time.sleep(12)
    check("and not again after that", not (R/"tmp/ran").read_text() and not info()["settings_waiting"])

    # ---- sleeping, with the Wi-Fi chip there. First away from home, where everything goes through the web address
    vico = '{"keepAliveInterval":61,"signalServer":"wss://signal.example.invalid:443","address":"203.0.113.5","websocketPath":"/ws","accessToken":"private","port":443}'
    (R/"config/websocket_info.json.vico").write_text(vico)
    chip = WifiChip(R, cam)
    cf.kept = lambda: chip.info and (chip.info["ip"], chip.info["port"])
    sleeps, wake_type = [], ["1"]

    def stock_sleep():  # dev_app goes to sleep when its switch is on, and everything but the chip goes off
        while True:
            time.sleep(0.5)
            if stockapp.up and not stockapp.awake and not sleeps_off[0]:
                time.sleep(3)
                if stockapp.awake: continue
                try: sleeps.append(json.loads((R/"config/websocket_info.json").read_text()))
                except FileNotFoundError: sleeps.append(None)  # nothing to connect to
                sleeps_off[0] = True; power_off(); chip.power()
    sleeps_off = [False]
    boot = threading.Lock()

    def wake_up(kind="1"):
        with boot:
            if not sleeps_off[0]: return
            for f in ("roost-agent.lock", "roost-wake.json"): (R/"tmp"/f).unlink(missing_ok=True)
            (R/"tmp/wakeup_type").write_text(kind + "\n"); stockapp.byte(0x9211ec, 0)
            time.sleep(2); power_on(card/"debug.sh"); sleeps_off[0] = False; chip.power()
    chip.on_wake = lambda: threading.Thread(target=wake_up, daemon=True).start()
    threading.Thread(target=stock_sleep, daemon=True).start()

    chip.only = "wss://"
    check("away from home the Wi-Fi chip reaches Roost's web address", until(lambda: st()["sleep"]["chip"], 120, 1) and chip.info["server"] == f"wss://{NAME}:443" and (chip.info["ip"], chip.info["port"]) == (CLOUD2, 443), (chip.info, st()["sleep"]))
    check("it sleeps there too, and Roost can wake it", until(lambda: st()["sleep"]["proven"], 200) and chip.woken >= 1, (st()["sleep"], sleeps, chip.woken))
    check("then it sleeps for real, away from home", until(lambda: len(sleeps) == 2 and st()["sleep"]["state"] == "asleep", 150), st()["sleep"])
    t0 = time.time(); ok = until(lambda: watch() == "live", 90, 0.5)
    check("Connect wakes it there and the video starts", ok, (chip.woken, api("/api/live"), st()["sleep"]))
    print(f"     (asleep to live video, away: {time.time() - t0:.1f} s, of which 2 s are the pretend start)")
    api("/api/live/disconnect", "POST", {"id": "e2e-test"})

    # ---- motion while it is awake: Roost records the live video
    files, clips = clips, lambda: api("/api/clips")["clips"]
    api("/api/settings", "POST", {"power": {"batterySaver": "never"}, "pir": {"pirRecordTime": "10s"}})
    until(lambda: "/usr/bin/reboot" in (R/"tmp/ran").read_text(), 60)
    power_off(); (R/"tmp/roost-agent.lock").unlink(); (R/"tmp/ran").write_text(""); (R/"tmp/wakeup_type").write_text("5\n"); power_on(card/"debug.sh")
    until(lambda: st()["controls"] and chip.listeners, 60); time.sleep(8)
    was = {c["file"] for c in clips()}; chip.moved(1); time.sleep(6)
    check("the button is not motion", not st()["motion"] and not api("/api/status")["recording"])
    chip.moved()
    check("the motion sensor's signal reaches Roost", until(lambda: st()["motion"] and api("/api/status")["recording"], 15), st())
    until(lambda: {c["file"] for c in clips()} - was, 90); new = sorted({c["file"] for c in clips()} - was)
    (W/"rec.mp4").write_bytes(api("/clips/" + new[0]) if new else b"")
    rec = json.loads(sh("ffprobe", "-v", "error", "-show_entries", "stream=codec_type,duration", "-of", "json", str(W/"rec.mp4")))["streams"] if new else []
    check("and becomes a recording with picture and sound", len(new) == 1 and sorted(x["codec_type"] for x in rec) == ["audio", "video"] and all(9 <= float(x["duration"]) <= 16 for x in rec), (new, rec))
    top = api("/api/birds/visits?limit=1")["visits"][0]
    check("which is a visit in the library", top["clip_path"] == "clips/" + new[0] and abs(top["ts"] - time.time()) < 90, top)

    # ---- Wi-Fi: how good it is, and a network from the card when the camera has none
    check("the signal is reported", until(lambda: info()["info"].get("rssi") == -61, 40), info())
    check("and what the solar panel brings in", until(lambda: info()["info"].get("charge_mv") == 4489, 40) and st()["solar_state"] in ("charging", "ready"), info())
    confs = [p for p in (card/"roost/roost.conf", R/"config/roost/roost.conf") if p.is_file()]; before = {p: p.read_bytes() for p in confs}
    for p in confs: p.write_bytes(before[p] + b"\r\nwifi_name=" + "Bird=Netz ü".encode().hex().encode() + b"\r\nwifi_password=" + b"p#ss; wort".hex().encode() + b"\r\n")
    joins = lambda: [b for w, b in chip.messages if w.endswith("set.wifi.connect")]
    time.sleep(12); check("a camera that is connected keeps its network", not joins())
    chip.wifi = 0
    check("without a network it joins the one from the card", until(joins, 60) and len(joins()[0]) == 134 and (joins()[0][:65].rstrip(b"\0").decode(), joins()[0][65:130].rstrip(b"\0"), joins()[0][130]) == ("Bird=Netz ü", b"p#ss; wort", 4), joins())
    chip.wifi = 1; time.sleep(4)
    for p in confs: p.write_bytes(before[p])

    # ---- the SD card, looked at from Roost
    day = card/"DCIM/20261226"; day.mkdir()
    name = time.strftime("%Y-%m-%dT%H-%M-%S-06-00", time.gmtime(time.time() - 7200 - 6 * 3600)); at = int(time.time() - 7200)
    pic = W/"thumb.jpg"; sh("ffmpeg", "-v", "error", "-y", "-i", str(W/"rec.mp4"), "-frames:v", "1", "-vf", "scale=320:-2", str(pic))
    (day/f"{name}.thumbnail.jpg").write_bytes(pic.read_bytes())
    (day/f"{name}.mp4").write_bytes(big)
    was = {c["file"] for c in clips()}
    check("a recording on the card is uploaded under the time it was made", until(lambda: {c["file"] for c in clips()} - was, 60) and [abs(int(c["file"][:-7]) - at) <= 2 and abs(c["mtime"] - at) <= 2 for c in clips() if c["file"] not in was] == [True], clips()[:3])
    api("/api/card/refresh", "POST", {}); until(lambda: api("/api/card")["at"], 30); lst = api("/api/card")
    mine = next((f for f in lst["files"] if name in f["path"]), {})
    check("Roost lists what is on the card", mine.get("path") == f"20261226/{name}.mp4" and mine["size"] == len(big) and mine.get("thumb") and mine.get("clip") and any(f["path"].startswith("a/") for f in lst["files"]) and lst["total"] and lst["free"], lst)
    def fetch(p): return until(lambda: api("/api/card/fetch", "POST", {"path": p}).get("ready"), 60, 0.5) and api("/api/card/file?path=" + p)
    check("shows the small picture", fetch(mine["thumb"]) == pic.read_bytes())
    check("and gets the whole recording, piece by piece", fetch(mine["path"]) == big)
    (day/f"{name}.mp4").unlink()
    check("a file that is gone, or was never there, is refused", api("/api/card/fetch", "POST", {"path": "../../etc/passwd"}).get("http") == 404)
    clips = files

    # ---- behind Cloudflare the chip cannot get through: it sleeps without a connection and wakes by itself
    alarms = lambda: [struct.unpack("<BI", b[:5])[1] for w, b in chip.messages if w.endswith("set.alarm")]
    addresses = lambda: [b[:64].split(b"\0")[0] for w, b in chip.messages if w.endswith("websocket.info")]
    check("the motion sensor is switched on again now and then", any(w.endswith("set.pir.switch") and b == b"\1" for w, b in chip.messages))
    with InNet(world): addr("v0:9", "192.168.50.77", "255.255.255.0")
    with InNet(cam): probe = socket.create_server(("0.0.0.0", 5540))
    def from_network():
        with InNet(world):
            try: socket.create_connection(("192.168.50.20", 5540), 2, ("192.168.50.77", 0)).close(); return True  # not the router
            except OSError: return False
    check("the network cannot open the camera's video", info()["info"]["lan_closed"] and not from_network(), info())
    api("/api/camera/setup", "POST", {"lan_feed": "yes"})
    check("unless Roost is told to allow it", until(lambda: not info()["info"]["lan_closed"] and from_network(), 30), info())
    api("/api/camera/setup", "POST", {"lan_feed": "no"})
    check("and then not again", until(lambda: info()["info"]["lan_closed"] and not from_network() and info()["online"], 30), info())
    cf.long = True; chip.only = "none"; sleeps.clear(); chip.messages.clear(); n0 = chip.woken
    api("/api/camera/retry-sleep", "POST", {}); api("/api/settings", "POST", {"power": {"batterySaver": "always"}})
    check("it sleeps without being given an address", until(lambda: len(sleeps) == 1, 120) and sleeps == [None] and set(addresses()) == {b""} and set(alarms()) == {120} and len(alarms()) > 3, (sleeps, addresses(), alarms(), st()["sleep"]))
    check("and says so", until(lambda: st()["sleep"]["state"] == "asleep", 30) and st()["sleep"]["alone"] and "every 15 minutes" in st()["sleep"]["why"], st()["sleep"])
    wake_up("6")
    check("it came back by itself, so that works", until(lambda: st()["sleep"]["proven"], 40), st()["sleep"])
    check("then it sleeps for longer", until(lambda: len(sleeps) == 2, 120) and alarms()[-1] == 900 and (R/"config/roost/saver").read_text() == "a", (alarms(), st()["sleep"]))
    until(lambda: st()["sleep"]["state"] == "asleep", 30)
    check("Connect waits for it", not until(lambda: watch() == "live", 12, 1) and chip.woken == n0 and st()["sleep"]["state"] == "asleep", st()["sleep"])
    keep_on = [True]; threading.Thread(target=lambda: [watch() or time.sleep(1) for _ in iter(lambda: keep_on[0], False)], daemon=True).start()
    wake_up("6")
    check("and starts when it next looks in", until(lambda: api("/api/status")["live"] == "live", 60), api("/api/live"))
    keep_on[0] = False; time.sleep(2); api("/api/live/disconnect", "POST", {"id": "e2e-test"})
    until(lambda: len(sleeps) == 3 and st()["sleep"]["state"] == "asleep", 150); ev = [e["event"] for e in api("/api/events")["events"]].count("pir_wake")
    wake_up("0")
    check("motion wakes it", until(lambda: [e["event"] for e in api("/api/events")["events"]].count("pir_wake") == ev + 1, 60), st()["sleep"])
    api("/api/settings", "POST", {"power": {"batterySaver": "never"}}); time.sleep(8)

    # ---- the status light, which the stock program keeps in memory
    lit, why = lambda: stockapp.byte(0x9217ee), lambda: stockapp.byte(0x9116b0) & 4
    stockapp.byte(0x9217ee, 1); stockapp.byte(0x9217ed, 0); time.sleep(3)
    check("the status light is left alone", lit() == 1 and not why())
    api("/api/camera/setup", "POST", {"lamp": "off"})
    check("the status light goes dark", until(lambda: lit() == 0 and why() and stockapp.byte(0x9217ed) == 1, 30))
    stockapp.byte(0x9217ee, 1)
    check("also when the camera program lights it again", until(lambda: lit() == 0, 10))
    api("/api/camera/setup", "POST", {"lamp": "on"})
    check("and can be lit again", until(lambda: lit() == 1 and not why(), 30))

    # ---- hours in which nothing wakes it
    until(lambda: not sleeps_off[0], 60); n = len(sleeps); chip.messages.clear()
    sensor = lambda: [b for w, b in chip.messages if w.endswith("set.pir.switch")]
    clock = lambda add: time.strftime("%H:%M", time.gmtime(time.time() + add))
    api("/api/camera/setup", "POST", {"night": {"on": True, "mode": "times", "from": clock(-120), "to": clock(420)}})
    check("it sleeps through the hours that were set", until(lambda: len(sleeps) == n + 1, 120) and sleeps[-1] is None, (sleeps, st()["sleep"]))
    check("with its motion sensor off", sensor() and sensor()[-1] == b"\0" and (R/"config/roost/dark").exists() and 60 <= alarms()[-1] <= 420, (sensor(), alarms()))
    check("Roost knows", until(lambda: st()["sleep"]["state"] == "asleep", 30) and "sleeps through" in st()["sleep"]["why"], st()["sleep"])
    chip.messages.clear(); wake_up("6")
    check("it looks in and sleeps on", until(lambda: len(sleeps) == n + 2, 90) and sensor()[-1] == b"\0", (sleeps, sensor()))
    api("/api/camera/setup", "POST", {"night": {"on": False}}); chip.messages.clear(); wake_up("6")
    check("in the morning the motion sensor is on again", until(lambda: b"\1" in sensor() and not (R/"config/roost/dark").exists(), 40) and sensor()[-1] == b"\1", sensor())
    srv.kill(); srv.wait(); (R/"config/roost/dark").write_text("1"); chip.messages.clear()
    power_off(); (R/"tmp/roost-agent.lock").unlink(missing_ok=True); power_on(card/"debug.sh")
    check("even when Roost is not there to say so", until(lambda: b"\1" in sensor() and not (R/"config/roost/dark").exists(), 60), sensor())
    srv = roost(); until(lambda: info()["online"], 60)

    # ---- a direct address, for a camera on another router: the chip gets through again
    DIRECT = "192.168.50.78"
    with InNet(world): addr("v0:8", DIRECT, "255.255.255.0")
    api("/api/camera/setup", "POST", {"direct": DIRECT}); chip.only = "ws://"; sleeps.clear(); chip.messages.clear(); n0 = chip.woken
    check("the camera takes over a direct address", until(lambda: info()["via"] == "home" and info()["online"], 60) and (R/"config/roost/home").read_text().endswith(f" {DIRECT}:8787"), info())
    check("while the network still cannot open its video", info()["info"]["lan_closed"] and not from_network(), info())
    api("/api/settings", "POST", {"power": {"batterySaver": "always"}})
    ok = until(lambda: chip.info and chip.info["server"] == f"ws://{DIRECT}:8788" and st()["sleep"]["chip"], 60)
    check("the Wi-Fi chip connects there", ok, (chip.info, st()["sleep"]))
    ok = until(lambda: st()["sleep"]["proven"] and not st()["sleep"]["alone"] and chip.woken > n0, 200)
    check("it sleeps, and Roost can wake it", ok, st()["sleep"])
    until(lambda: len(sleeps) == 2 and st()["sleep"]["state"] == "asleep", 200); t0 = time.time()
    check("Connect starts the video right away", until(lambda: watch() == "live", 60, 0.5), st()["sleep"])
    print(f"     (asleep to live video, direct: {time.time() - t0:.1f} s, of which 2 s are the pretend start)")
    api("/api/live/disconnect", "POST", {"id": "e2e-test"})
    with InNet(world):
        subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); from net import *; io(0x8914, 'v0:8', struct.pack('<H', 0))", str(HERE)])
    api("/api/settings", "POST", {"power": {"batterySaver": "never"}}); wake_up("5")
    check("without it the web address does again", until(lambda: info()["via"] == "tunnel" and info()["online"], 120), info())
    if os.environ.get("ROOST_TEST_UNTIL") == "alone": return
    cf.long = False; time.sleep(12); api("/api/camera/retry-sleep", "POST", {}); api("/api/settings", "POST", {"power": {"batterySaver": "always"}})

    # ---- at home again
    with InNet(world):
        addr("v0:1", HOME_IP, "255.255.255.0")
    chip.only = "ws://"
    api("/api/camera/setup", "POST", {"direct": ""})
    check("a direct address that is taken away is forgotten", until(lambda: (R/"config/roost/home").read_text().endswith(f" {HOME_IP}:8787"), 60))
    until(lambda: info()["via"] == "home", 150, 1)
    api("/api/settings", "POST", {"power": {"batterySaver": "always"}})
    ok = until(lambda: st()["sleep"]["chip"] and chip.info["server"].startswith("ws://"), 120, 1)
    sleeps.clear(); chip.messages.clear(); n0 = chip.woken
    check("the Wi-Fi chip connects to Roost, whichever way it wants the address", ok and chip.info["server"] == f"ws://{HOME_IP}:8788" and chip.info["port"] == 8788 and len(chip.info["token"]) == 32, (chip.info, st()["sleep"]))
    check("it sleeps once nobody needs it, with a timer as a backstop", until(lambda: len(sleeps) == 1, 120) and [b for w, b in chip.messages if w.endswith("set.alarm")] == [struct.pack("<BIBB", 1, 600, 0, 3)], (sleeps, chip.messages[-2:], st()["sleep"]))
    check("the camera's own program finds Roost's address", sleeps and sleeps[0]["address"] == HOME_IP and sleeps[0]["signalServer"] == chip.info["server"], sleeps)
    check("Roost sees it is asleep, not lost", until(lambda: st()["sleep"]["state"] in ("asleep", "waking"), 20) and st()["online"] and st()["controls"], st()["sleep"])
    ok = until(lambda: st()["sleep"]["proven"], 60)
    check("the first time, Roost wakes it to see that this works", ok and chip.woken > n0, (st()["sleep"], chip.woken))
    check("then it sleeps for real", until(lambda: len(sleeps) == 2, 150) and [b for w, b in chip.messages if w.endswith("set.alarm")][-1] == struct.pack("<BIBB", 1, 21600, 0, 3) and until(lambda: st()["sleep"]["state"] == "asleep", 20), st()["sleep"])
    n = chip.woken; time.sleep(25); [api("/api/status") for _ in range(5)]
    check("and is left alone while nobody asks for it", chip.woken == n and st()["sleep"]["state"] == "asleep", (chip.woken, n))
    check("the VicoHome session is still where it was", (R/"config/websocket_info.json.vico").read_text() == vico)
    t0 = time.time(); ok = until(lambda: watch() == "live", 60, 0.5)
    check("Connect wakes it and the video starts", ok and chip.woken > n, (chip.woken, api("/api/live"), st()["sleep"]))
    print(f"     (asleep to live video: {time.time() - t0:.1f} s, of which 2 s are the pretend start)")
    check("it stays awake while somebody watches", not until(lambda: watch() and not stockapp.awake, 60, 3))
    api("/api/live/disconnect", "POST", {"id": "e2e-test"})
    check("after that it sleeps again", until(lambda: len(sleeps) == 3, 120) and until(lambda: st()["sleep"]["state"] == "asleep", 20), st()["sleep"])
    srv.kill(); srv.wait(); srv = roost()
    check("Roost restarts and still knows how to reach it", until(lambda: st()["sleep"]["state"] == "asleep" and st()["online"], 60), st()["sleep"])
    n = len(stockapp.ops); press("audible_alarm")
    check("a button wakes it too", until(lambda: stockapp.ops[n:] == [(0x712, b"")], 60), (stockapp.ops[n:], st()["sleep"]))
    until(lambda: len(sleeps) == 4 and st()["sleep"]["state"] == "asleep", 150)
    was = len(clips()); ev = [e["event"] for e in api("/api/events")["events"]].count("pir_wake")
    (card/"DCIM/a/bird.mp4").write_bytes(bird); wake_up("0")
    check("motion wakes it and the recording arrives before it sleeps again", until(lambda: len(clips()) == was + 1, 60) and len(sleeps) == 4 and [e["event"] for e in api("/api/events")["events"]].count("pir_wake") == ev + 1)
    api("/api/settings", "POST", {"power": {"batterySaver": "never"}})
    check("the chip never took the camera's own connection to Roost", cf.cut == 0, cf.cut)
    check("the battery saver can be switched off", not until(lambda: len(sleeps) > 4, 75) and stockapp.awake and not (R/"config/websocket_info.json").is_symlink(), st()["sleep"])
    chip.deaf = True; (W/"data/camera.json").write_text(json.dumps({k: v for k, v in json.loads((W/"data/camera.json").read_text()).items() if k not in ("wake", "proofs")}))
    srv.kill(); srv.wait(); srv = roost(); api("/api/settings", "POST", {"power": {"batterySaver": "always"}})
    ok = until(lambda: len(sleeps) == 5, 200)
    check("a chip that never wakes the camera is noticed", ok and until(lambda: st()["sleep"]["failed"], 150), st()["sleep"])
    wake_up("5"); until(lambda: st()["sleep"]["state"] == "awake", 60)
    check("and the camera stays awake from then on", not until(lambda: len(sleeps) > 5, 80) and "stays awake" in st()["sleep"]["why"], st()["sleep"])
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
