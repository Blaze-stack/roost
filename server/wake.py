"""Keeps in touch with the camera while it sleeps, and wakes it.

While the camera is off, its Wi-Fi chip stays on and holds one web socket open. As delivered that
goes to VicoHome; roost-agent points it at Roost (GET /roost-wake, at home on the port after the normal one). The chip
says AUTH, repeats KEEP_ALIVE, and switches the camera on when it is told WAKE_UP.

The chip's own program is closed. What it expects was read from the camera's main program, which
shares the code, so a few details are tried out: the answer to AUTH comes in more than one shape,
and the next one is used when the chip hangs up on the last. If the chip insists on encryption it
gets it, with a certificate made here (it has no way to know a home server's certificate anyway).
Nothing secret goes over this connection and nothing but "wake up" can be done with it.
"""
from __future__ import annotations

import base64
import collections
import hashlib
import hmac
import json
import re
import socket
import ssl
import struct
import subprocess
import threading
import time
from pathlib import Path

PATH = "/roost-wake"
SILENCE = 200  # seconds without a word before the connection counts as dead (the chip speaks every 60)
MAX_FRAME = 64 * 1024
LIKED = 10  # seconds a connection has to last for the answer to count as the right one
PATIENCE = 8  # how many short connections in a row it takes to doubt an answer that has worked

LOG: collections.deque = collections.deque(maxlen=160)  # what the chip did lately, for /api/camera/wake-log


def note(what: str) -> None:
    LOG.append({"at": round(time.time(), 1), "what": what})


def _answers(method: str, stamp: int, uid: str) -> list[dict]:
    base = {"method": method, "id": uid, "timestamp": stamp}
    return [
        {**base, "code": 0, "result": 0, "msg": "Success", "data": {"code": 0, "result": 0}},
        {**base, "code": 200, "msg": "success"},
        {**base, "result": 0, "msg": "Success", "data": {}},
        {**base, "status": "success"},
        base,
    ]


class WakeLink:
    """At most one connection: the newest one wins."""

    def __init__(self, token):
        self.token = token  # function: the word the chip has to say, or "" when no camera is paired
        self.lock = threading.Lock()
        self.sock = None
        self.uid = ""
        self.status, self.told = "", 0.0  # what the chip said about the camera last, and when
        self.since = self.heard = 0.0
        self.shape = 0
        self.good = None  # the shape that has worked
        self.short = 0  # connections in a row that ended right away
        self.secure = False
        self.last = ""  # what went wrong last, for the connection page
        self.changed = lambda: None

    # ---- the connection ------------------------------------------------------

    def connected(self) -> bool:
        if self.sock is not None and time.monotonic() - self.since > LIKED:
            self.good, self.short = self.shape, 0
        return self.sock is not None and time.monotonic() - self.heard < SILENCE

    def _hung_up(self, lasted: float) -> None:
        """Called with the lock held. The chip also hangs up when the camera goes to sleep or starts, so an answer that
        has worked is not given up for that."""
        if lasted >= LIKED:
            self.good, self.short = self.shape, 0
            return
        self.short += 1
        self.last = "the camera's Wi-Fi chip connected but hung up"
        if self.good is None or self.short >= PATIENCE:
            self.good, self.short, self.shape = None, 0, (self.shape + 1) % 5

    def serve(self, handler) -> None:
        serve(handler, [self])

    @staticmethod
    def _drop(sock) -> None:
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            sock.close()
        except OSError:
            pass

    def _read(self, f, sock) -> str | None:
        """The next text message. Answers pings along the way."""
        parts = b""
        while True:
            head = f.read(2)
            if len(head) < 2:
                return None
            size = head[1] & 127
            if size == 126:
                size = struct.unpack(">H", f.read(2))[0]
            elif size == 127:
                size = struct.unpack(">Q", f.read(8))[0]
            if size + len(parts) > MAX_FRAME:
                return None
            mask = f.read(4) if head[1] & 128 else b""
            body = f.read(size)
            if len(body) < size:
                return None
            if mask:
                body = bytes(b ^ mask[i & 3] for i, b in enumerate(body))
            kind = head[0] & 15
            if kind == 8:
                return None
            if kind == 9:
                self._frame(sock, 10, body[:125])
                self.heard = time.monotonic() if sock is self.sock else self.heard
                continue
            if kind == 10:
                continue
            parts += body
            if head[0] & 128:
                return parts.decode("utf-8", "replace")

    @staticmethod
    def _frame(sock, kind: int, body: bytes) -> None:
        size = struct.pack(">BB", 128 | kind, len(body)) if len(body) < 126 else struct.pack(">BBH", 128 | kind, 126, len(body))
        sock.sendall(size + body)

    def _send(self, sock, data: dict) -> None:
        self._frame(sock, 1, json.dumps(data, separators=(",", ":")).encode())

    # ---- waking --------------------------------------------------------------

    def wake(self, attempt: int = 0) -> bool:
        """Send WAKE_UP. The third try also says it the way VicoHome's live view does."""
        with self.lock:
            sock = self.sock
        if sock is None:
            return False
        stamp = int(time.time() * 1000)
        try:
            note(f"Roost says WAKE_UP (try {attempt + 1})")
            self._send(sock, {"method": "WAKE_UP", "id": self.uid, "messageId": f"wake{stamp}", "timestamp": stamp})
            if attempt % 4 == 2:
                self._send(sock, {"messageType": "SDP_OFFER", "method": "SDP_OFFER", "id": self.uid, "sessionId": f"roost{stamp}",
                                  "recipientClientId": self.uid, "senderClientId": "roost", "timestamp": stamp, "messagePayload": ""})
            return True
        except OSError:
            self._drop(sock)
            return False

    def close(self) -> None:
        with self.lock:
            sock = self.sock
        if sock is not None:
            self._drop(sock)


# ---- a request for PATH ---------------------------------------------------------------------------


def serve(handler, links: list[WakeLink]) -> None:
    """Take over a request for /roost-wake. Which camera's chip it is follows from the word it says.
    Returns when the connection ends."""
    handler.close_connection = True
    key = handler.headers.get("Sec-WebSocket-Key") or ""
    if (handler.headers.get("Upgrade") or "").lower() != "websocket" or not re.fullmatch(r"[A-Za-z0-9+/=]{8,64}", key):
        handler.send_error(400)
        return
    accept = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
    sock = handler.connection
    sock.sendall(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                  f"Sec-WebSocket-Accept: {accept}\r\n\r\n").encode())
    sock.settimeout(20)  # AUTH has to come soon
    link, answered = None, 0.0
    now = lambda: int(time.time() * 1000)
    try:
        while True:
            message = (link or links[0])._read(handler.rfile, sock)
            if message is None:
                break
            if link:
                link.heard = time.monotonic()
            try:
                data = json.loads(message)
            except ValueError:
                continue
            if not isinstance(data, dict):
                continue
            method = str(data.get("method") or "")
            if link:
                note(f"chip says {method[:40]} {str(data.get('status') or '')[:20]}".strip())
            if method == "AUTH":
                said = str(data.get("accessToken") or "").encode()
                link = next((k for k in links if k.token() and hmac.compare_digest(said, k.token().encode())), None)
                if link is None:
                    for k in links:
                        k.last = "something else tried to connect as the camera's Wi-Fi chip"
                    break
                link.uid = str(data.get("id") or "")[:64]
                answered = time.monotonic()
                link._send(sock, _answers("AUTH_RESPONSE", now(), link.uid)[link.shape])
                with link.lock:
                    old, link.sock = link.sock, sock
                    link.since = link.heard = time.monotonic()
                    link.status = str(data.get("status") or "")[:20]
                    link.secure, link.last = isinstance(sock, ssl.SSLSocket), ""
                note(f"chip connected {'encrypted' if link.secure else 'plain'}, status {link.status!r}, answer {link.shape}{', instead of the one before' if old else ''}")
                if old is not None and old is not sock:
                    link._drop(old)
                sock.settimeout(SILENCE)
                link.changed()
            elif not link:
                break
            elif method == "STATUS_CHANGE":
                link.status, link.told = str(data.get("status") or "")[:20], time.time()
                link._send(sock, _answers("STATUS_CHANGE_RESPONSE", now(), link.uid)[link.shape])
            elif data.get("reply") not in (None, 0, "0", False):
                link._send(sock, _answers(method + "_RESPONSE", now(), link.uid)[link.shape])
    except (OSError, ValueError):
        pass
    finally:
        if link:
            with link.lock:
                if link.sock is sock:
                    link.sock = None
                    link._hung_up(time.monotonic() - answered)
                    note(f"chip hung up after {time.monotonic() - answered:.1f} s")
            link.changed()
        WakeLink._drop(sock)


# ---- encryption on the same port, only for a client that starts with it -------------------------


class Sniffer:
    """Tells encrypted from plain connections by their first byte."""

    def __init__(self, data: Path):
        self.pem = Path(data) / "wake.pem"
        self.lock = threading.Lock()
        self.context = None

    def _make(self) -> None:
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-sha256", "-days", "7300", "-subj", "/CN=roost",
                        "-keyout", str(self.pem) + ".key", "-out", str(self.pem) + ".crt"], check=True, capture_output=True, timeout=60)
        key, crt = Path(str(self.pem) + ".key"), Path(str(self.pem) + ".crt")
        self.pem.touch(mode=0o600)
        self.pem.write_bytes(key.read_bytes() + crt.read_bytes())
        key.unlink()
        crt.unlink()

    def wrap(self, sock):
        """Returns the socket to use. Raises OSError when the handshake fails."""
        if sock.recv(1, socket.MSG_PEEK) != b"\x16":
            return sock
        with self.lock:
            if self.context is None:
                try:
                    if not self.pem.exists():
                        self._make()
                    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                    context.load_cert_chain(self.pem)
                    context.set_ciphers("DEFAULT:@SECLEVEL=1")  # small devices offer older choices
                    self.context = context
                except (OSError, subprocess.SubprocessError) as exc:
                    raise OSError(f"no certificate: {exc}") from exc
        sock.settimeout(20)
        secure = self.context.wrap_socket(sock, server_side=True)
        secure.settimeout(None)
        return secure
