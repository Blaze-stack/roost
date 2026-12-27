#!/usr/bin/env python3
"""Build a flashable Roost firmware from YOUR OWN stock VicoHome .fw.

    python tools/build_roost_fw.py stock.fw [-o roost.fw] [--card roost-sd-card.zip] [--scrub]

Roost's own page does the same: User > Firmware.
Standard library only, so it runs on Windows, Linux and macOS without squashfs-tools or zip.
Checked against T23ZN-Aiw4211L 1.19.900. It refuses other images unless --any-version is given.

What changes, and only this:
  * system.bin: adds /roost and two small scripts in /bin. The stock dev_app is moved to
    /roost/dev_app; its compressed bytes and everybody else's are kept exactly as they were.
    With --scrub, VicoHome's addresses are taken out of dev_app as well (see scrub_dev_app.py).
  * FW.md5: the new checksum of system.bin.
  * header: length of the upgrade archive, and the build number of "system".

The recovery updater compares one build number per part and skips parts that are equal. Because
only the number for "system" changes, a camera already on 1.19.900 gets nothing but the /system
partition rewritten. Boot loader, kernel, root file system, recovery and battery/Wi-Fi chip are
left alone. (An image with unchanged numbers is skipped as "system same version".)

--card builds the settings and key from Roost's SD card download into the image, so the camera finds
Roost even after a factory reset. Such a file is private. Without it the settings come from the SD
card, or from the camera when Roost was installed there.

This tool does not flash anything. Send the file from Roost (Camera Connection), or put it on the SD
card as upgrade.fw.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import lzma
import re
import struct
import sys
import zipfile
import zlib
from io import BytesIO
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scrub_dev_app import scrub as scrub_dev_app  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
FILES = next((p for p in (REPO / "server" / "camera_files", REPO / "camera_files") if p.is_dir()), REPO / "server" / "camera_files")
PASSWORD = b"cg121~20"  # literal in the stock updater: miniunz -p cg121~20
HEADER = 200
MAGIC = 0x11AB6689
SYSTEM_PARTITION = 6432 * 1024
KNOWN_MD5 = "764524c6474246cd3b374634a8804949"
NONE = 0xFFFFFFFF

# ---- SquashFS 4.0 (xz) --------------------------------------------------------------------------


def xz(data: bytes) -> bytes:
    # The kernel's decoder only knows CRC32 and a dictionary up to one block.
    return lzma.compress(data, lzma.FORMAT_XZ, lzma.CHECK_CRC32,
                         filters=[{"id": lzma.FILTER_LZMA2, "preset": 9 | lzma.PRESET_EXTREME, "dict_size": 131072}])


class Squash:
    """Reads the directory tree. File contents stay as references into the original image."""

    def __init__(self, raw: bytes):
        self.raw, self.cache = raw, {}
        f = struct.unpack_from("<IIIIIHHHHHHQQQQQQQQ", raw, 0)
        (magic, self.count, self.mtime, self.bs, self.nfrag, comp, self.blog, self.flags, self.nids, major, _,
         root, self.used, self.idt, self.xat, self.inot, self.dirt, self.fragt, self.expt) = f
        if (magic, comp, major) != (0x73717368, 4, 4):
            raise SystemExit("system.bin is not an xz SquashFS 4 image")
        self.frags = self._table(self.fragt, self.nfrag, 16)
        self.ids = self._table(self.idt, self.nids, 4)
        self.root = self._inode(root)

    def _meta(self, off: int):
        if off not in self.cache:
            h = struct.unpack_from("<H", self.raw, off)[0]
            b = self.raw[off + 2:off + 2 + (h & 0x7FFF)]
            self.cache[off] = (b if h & 0x8000 else lzma.decompress(b), off + 2 + (h & 0x7FFF))
        return self.cache[off]

    def _table(self, start: int, n: int, size: int) -> bytes:
        out = b""
        for i in range((n * size + 8191) // 8192):
            out += self._meta(struct.unpack_from("<Q", self.raw, start + 8 * i)[0])[0]
        return out[:n * size]

    def _reader(self, base: int, ref: int):
        pos = [base + (ref >> 16), ref & 0xFFFF]

        def read(fmt):
            n = fmt if isinstance(fmt, int) else struct.calcsize("<" + fmt)
            out = b""
            while len(out) < n:
                b, nxt = self._meta(pos[0])
                if pos[1] >= len(b):
                    pos[:] = [nxt, 0]
                    continue
                part = b[pos[1]:pos[1] + n - len(out)]
                pos[1] += len(part)
                out += part
            return out if isinstance(fmt, int) else struct.unpack("<" + fmt, out)
        return read

    def _inode(self, ref: int) -> dict:
        rd = self._reader(self.inot, ref)
        t, mode, uid, gid, mtime, _ = rd("HHHHII")
        node = {"mode": mode, "uid": uid, "gid": gid, "mtime": mtime}
        if t == 1:
            block, _, size, off, _ = rd("IIHHI")
            node["kids"], left = {}, size - 3
            dr = self._reader(self.dirt, block << 16 | off)
            while left > 0:
                n, start, _ = dr("III")
                left -= 12
                for _ in range(n + 1):
                    o, _, _, ln = dr("HhHH")
                    name = dr(ln + 1).decode("latin1")
                    left -= 9 + ln
                    node["kids"][name] = self._inode(start << 16 | o)
        elif t == 2:
            start, frag, foff, size = rd("IIII")
            n = size // self.bs if frag != NONE else (size + self.bs - 1) // self.bs
            node.update(start=start, frag=frag, foff=foff, size=size, blocks=rd("I" * n) if n else ())
        elif t == 3:
            _, n = rd("II")
            node["link"] = rd(n)
        else:
            raise SystemExit(f"unexpected inode type {t} in system.bin")
        return node


    def content(self, node: dict) -> bytes:
        """A file's contents. Only for files that do not share their last block with others."""
        if node["frag"] != NONE:
            raise SystemExit("unexpected layout of system.bin")
        out, at = b"", node["start"]
        for size in node["blocks"]:
            raw = self.raw[at:at + (size & 0xFFFFFF)]
            out += raw if size >> 24 else lzma.decompress(raw)
            at += size & 0xFFFFFF
        return out[:node["size"]]


def meta_blocks(data: bytes) -> tuple[bytes, list[int]]:
    """Pack bytes into 8 KiB metadata blocks. Returns the packed bytes and each block's offset."""
    out, offs = bytearray(), []
    for i in range(0, len(data), 8192):
        part = data[i:i + 8192]
        c = xz(part)
        offs.append(len(out))
        out += struct.pack("<H", len(c)) + c if len(c) < len(part) else struct.pack("<H", 0x8000 | len(part)) + part
    return bytes(out), offs


def drop_data(sq: Squash, root: dict, old: dict) -> None:
    """Cut the blocks of a file that is being replaced out of the image, so its new version fits."""
    start, size = old["start"], sum(b & 0xFFFFFF for b in old["blocks"])

    def shift(node):
        for k in node.get("kids", {}).values():
            shift(k)
        if node.get("blocks") and node is not old:
            if start <= node["start"] < start + size:
                raise SystemExit("unexpected layout of system.bin")
            if node["start"] > start:
                node["start"] -= size
    shift(root)
    frags = bytearray(sq.frags)
    for i in range(0, len(frags), 16):
        at = struct.unpack_from("<Q", frags, i)[0]
        if at > start:
            struct.pack_into("<Q", frags, i, at - size)
    sq.frags = bytes(frags)
    sq.raw = sq.raw[:start] + sq.raw[start + size:sq.inot]
    sq.inot = len(sq.raw)


def write_squash(sq: Squash, root: dict) -> bytes:
    """Append new file data after the stock data and write fresh tables. Stock data is not touched."""
    img = bytearray(sq.raw[:sq.inot])

    def store(node):
        for k in node.get("kids", {}).values():
            store(k)
        if "data" in node:
            data, blocks, start = node.pop("data"), [], len(img)
            for i in range(0, len(data), sq.bs):
                part = data[i:i + sq.bs]
                c = xz(part)
                blocks.append(len(c) if len(c) < len(part) else len(part) | 1 << 24)
                img.extend(c if len(c) < len(part) else part)
            node.update(start=start, frag=NONE, foff=0, size=len(data), blocks=tuple(blocks))
    store(root)

    # Offsets of compressed metadata blocks are only known once they are packed, and directories
    # point at inodes while directory inodes point at directories. Children are written first, so
    # everything a directory needs is known by then; block offsets are patched in by position.
    inodes, dirs = bytearray(), bytearray()
    fix_dir, fix_ino = [], []  # (position of a u32 block number, uncompressed position it means)
    counter = [0]

    def emit(node, parent) -> tuple[int, int]:
        """Returns (position in the inode table, inode number)."""
        kids = node.get("kids")
        me = None
        if kids is not None:
            counter[0] += 1
            me = counter[0]
            made = {n: emit(k, me) for n, k in kids.items()}
            dpos = len(dirs)
            names = sorted(kids, key=lambda s: s.encode("latin1"))
            i = 0
            while i < len(names):
                pos0, num0 = made[names[i]]
                run = []
                for n in names[i:i + 256]:
                    pos, num = made[n]
                    if pos // 8192 != pos0 // 8192 or not -32768 <= num - num0 <= 32767:
                        break
                    run.append(n)
                fix_dir.append((len(dirs) + 4, pos0 // 8192))
                dirs.extend(struct.pack("<III", len(run) - 1, 0, num0))
                for n in run:
                    k = kids[n]
                    kind = 1 if "kids" in k else 3 if "link" in k else 2
                    raw = n.encode("latin1")
                    dirs.extend(struct.pack("<HhHH", made[n][0] % 8192, made[n][1] - num0, kind, len(raw) - 1) + raw)
                i += len(run)
            size = len(dirs) - dpos + 3
            if size > 0xFFFF:
                raise SystemExit("directory too large")
            body = struct.pack("<IIHHI", 0, 2 + sum("kids" in k for k in kids.values()), size, dpos % 8192, parent)
            kind = 1
        else:
            counter[0] += 1
            me = counter[0]
            if "link" in node:
                kind, body = 3, struct.pack("<II", 1, len(node["link"])) + node["link"]
            else:
                kind = 2
                body = struct.pack("<IIII", node["start"], node["frag"], node["foff"], node["size"])
                body += struct.pack(f"<{len(node['blocks'])}I", *node["blocks"])
        pos = len(inodes)
        if kind == 1:
            fix_ino.append((pos + 16, dpos // 8192))
        inodes.extend(struct.pack("<HHHHII", kind, node["mode"], node["uid"], node["gid"], node["mtime"], me) + body)
        return pos, me

    root_pos, _ = emit(root, 0)
    # The kernel expects the root's parent to be one past the last inode, as mksquashfs writes it.
    struct.pack_into("<I", inodes, root_pos + 16 + 12, counter[0] + 1)

    def offsets(buf, fixes, target_offs):
        for pos, block in fixes:
            struct.pack_into("<I", buf, pos, target_offs[block] if block < len(target_offs) else 0)

    # Block numbers change the compressed sizes a little, so directories (which need inode offsets)
    # and inodes (which need directory offsets) are repeated until they agree.
    ino_offs, dir_offs = [0] * (len(inodes) // 8192 + 1), [0] * (len(dirs) // 8192 + 1)
    for _ in range(20):
        offsets(inodes, fix_ino, dir_offs)
        ino_packed, new_ino = meta_blocks(bytes(inodes))
        offsets(dirs, fix_dir, new_ino)
        dir_packed, new_dir = meta_blocks(bytes(dirs))
        if new_ino == ino_offs and new_dir == dir_offs:
            break
        ino_offs, dir_offs = new_ino, new_dir
    else:
        raise SystemExit("could not lay out the file system tables")

    inot = len(img)
    img += ino_packed
    dirt = len(img)
    img += dir_packed

    def lookup(data: bytes) -> int:
        packed, offs = meta_blocks(data)
        base = len(img)
        img.extend(packed)
        at = len(img)
        img.extend(b"".join(struct.pack("<Q", base + o) for o in offs))
        return at
    fragt = lookup(sq.frags)
    idt = lookup(sq.ids)
    ref = ino_offs[root_pos // 8192] << 16 | root_pos % 8192
    none = 0xFFFFFFFFFFFFFFFF
    struct.pack_into("<IIIIIHHHHHHQQQQQQQQ", img, 0, 0x73717368, counter[0], sq.mtime, sq.bs, sq.nfrag, 4, sq.blog,
                     sq.flags & ~0x80, sq.nids, 4, 0, ref, len(img), idt, none, inot, dirt, fragt, none)
    img += b"\0" * (-len(img) % 4096)
    return bytes(img)


# ---- update archive (ZipCrypto) -----------------------------------------------------------------

CRC = [0] * 256
for _i in range(256):
    _c = _i
    for _ in range(8):
        _c = _c >> 1 ^ (0xEDB88320 if _c & 1 else 0)
    CRC[_i] = _c


def zip_encrypt(data: bytes) -> bytes:
    k0, k1, k2, crc = 0x12345678, 0x23456789, 0x34567890, CRC
    out = bytearray(len(data))
    for i, p in enumerate(PASSWORD + data):
        if i >= len(PASSWORD):
            t = (k2 | 2) & 0xFFFF
            out[i - len(PASSWORD)] = p ^ ((t * (t ^ 1)) >> 8 & 0xFF)
        k0 = k0 >> 8 ^ crc[(k0 ^ p) & 0xFF]
        k1 = ((k1 + (k0 & 0xFF)) * 134775813 + 1) & 0xFFFFFFFF
        k2 = k2 >> 8 ^ crc[(k2 ^ k1 >> 24) & 0xFF]
    return bytes(out)


def replace_in_zip(raw: bytes, new: dict[str, bytes]) -> bytes:
    """Swap some entries. All others are copied byte for byte, still encrypted, in the same order."""
    end = raw.rfind(b"PK\5\6")
    count, cd_size, cd = struct.unpack_from("<HII", raw, end + 10)
    entries, p = [], cd
    for _ in range(count):
        f = list(struct.unpack_from("<IHHHHHHIIIHHHHHII", raw, p))
        n, x, c = f[10], f[11], f[12]
        entries.append((f, raw[p + 46:p + 46 + n], raw[p + 46 + n:p + 46 + n + x + c]))
        p += 46 + n + x + c
    starts = sorted(f[16] for f, _, _ in entries) + [cd]
    out, table = bytearray(), bytearray()
    for f, name, tail in entries:
        at = f[16]
        f[16] = len(out)
        data = new.pop(name.decode(), None)
        if data is None:
            out += raw[at:starts[starts.index(at) + 1]]
        else:
            z = zlib.compressobj(9, zlib.DEFLATED, -15)
            body = z.compress(data) + z.flush()
            crc = zlib.crc32(data)
            salt = hashlib.sha256(data).digest()[:11] + bytes([crc >> 24])  # last byte is the password check
            body = zip_encrypt(salt + body)
            f[3], f[4], f[7], f[8], f[9] = 1, 8, crc, len(body), len(data)
            extra = raw[at + 30 + len(name):][:struct.unpack_from("<H", raw, at + 28)[0]]
            out += struct.pack("<IHHHHHIIIHH", 0x04034B50, 20, 1, 8, f[5], f[6], crc, len(body), len(data),
                               len(name), len(extra)) + name + extra + body
        table += struct.pack("<IHHHHHHIIIHHHHHII", *f) + name + tail
    if new:
        raise SystemExit(f"not in the stock archive: {', '.join(new)}")
    where = len(out)
    return bytes(out + table) + struct.pack("<IHHHHIIH", 0x06054B50, 0, 0, count, count, len(table), where, 0)


def read_zip(raw: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(BytesIO(raw)) as z:
        return {i.filename: z.read(i, PASSWORD) for i in z.infolist() if not i.is_dir()}


# ---- putting it together ------------------------------------------------------------------------

DEV_APP = b"""#!/bin/sh
# Roost: runs before the stock camera program, then becomes it.
# Whatever goes wrong in here, the camera program must still start.
[ -f /config/hardware_test.conf ] || cp /system/roost/hardware_test.conf /config/hardware_test.conf
[ -f /config/websocket_info.json ] && [ ! -h /config/websocket_info.json ] && mv /config/websocket_info.json /config/websocket_info.json.vico
( ROOST_HOME=/system/roost; . /system/roost/start.sh )
exec /system/roost/dev_app "$@"
"""
NO_WEBRTC = b"""#!/bin/sh
# Roost: VicoHome's remote-viewing service is switched off in this firmware.
exit 0
"""


def add_roost(sq: Squash, conf: bytes, scrub: bool = False) -> tuple[dict, str]:
    root = sq.root
    bin_ = root["kids"].get("bin", {}).get("kids", {})
    if "dev_app" not in bin_ or "roost" in root["kids"]:
        raise SystemExit("this is not a stock system.bin")

    def file(data: bytes, mode=0o755):
        return {"mode": mode, "uid": 0, "gid": 0, "mtime": sq.mtime, "data": data}

    def text(p: Path) -> bytes:
        return p.read_bytes().replace(b"\r\n", b"\n")
    agent = (FILES / "roost" / "roost-agent").read_bytes()
    if agent[:6] != b"\x7fELF\x01\x01" or agent[18:20] != b"\x08\x00":
        raise SystemExit("roost-agent is not a little-endian MIPS program")
    files = {
        "roost-agent": file(agent),
        "start.sh": file(text(FILES / "roost" / "start.sh")),
        "roost.conf": file(conf, 0o600),
        "hardware_test.conf": file(text(FILES / "hardware_test.conf"), 0o644),
    }
    stock_app = bin_["dev_app"]
    if scrub:
        try:
            clean = scrub_dev_app(sq.content(stock_app))
        except ValueError as exc:
            raise SystemExit(str(exc))
        drop_data(sq, root, stock_app)
        stock_app = file(clean)
    # Shown in Roost, and changes whenever something in here changes.
    mark = hashlib.sha256(b"".join(files[k]["data"] for k in sorted(files)) + DEV_APP + b"scrub" * scrub).hexdigest()[:8]
    files["build"] = file(f"roost-{mark}".encode(), 0o644)
    root["kids"]["roost"] = {"mode": 0o755, "uid": 0, "gid": 0, "mtime": sq.mtime,
                             "kids": {"dev_app": stock_app, **files}}
    bin_["dev_app"] = file(DEV_APP)
    bin_["addx_webrtc_run"] = file(NO_WEBRTC)  # /system/bin comes first in PATH, so this one wins
    return root, f"roost-{mark}"


def split(fw: bytes) -> tuple[bytes, bytes, bytes]:
    rec, up = struct.unpack_from("<II", fw, 0x80)
    if struct.unpack_from("<I", fw, 0x88)[0] != MAGIC or HEADER + rec + up != len(fw):
        raise SystemExit("not a VicoHome firmware package")
    return fw[:HEADER], fw[HEADER:HEADER + rec], fw[HEADER + rec:]


def build(fw: bytes, conf: bytes, scrub: bool = False, any_version: bool = False) -> tuple[bytes, dict]:
    """Returns the finished firmware and a short report. Raises SystemExit with the reason if it cannot."""
    if hashlib.md5(fw).hexdigest() != KNOWN_MD5 and not any_version:
        raise SystemExit("this is not the stock 1.19.900 firmware file this builder was checked against")
    header, recovery, upgrade = split(fw)
    stock = read_zip(upgrade)
    sq = Squash(stock["upgrade/system.bin"])
    tree, name = add_roost(sq, conf, scrub)
    system = write_squash(sq, tree)
    if len(system) > SYSTEM_PARTITION:
        raise SystemExit("system.bin does not fit the partition")
    sums = stock["upgrade/FW.md5"].decode()
    sums, n = re.subn(r"(?m)^[0-9a-f]{32}(\s+system\.bin)$", hashlib.md5(system).hexdigest() + r"\1", sums)
    if n != 1:
        raise SystemExit("unexpected FW.md5")
    new_up = replace_in_zip(upgrade, {"upgrade/system.bin": system, "upgrade/FW.md5": sums.encode()})
    head = bytearray(header)
    struct.pack_into("<I", head, 0x84, len(new_up))
    # A number of its own for every image, or the updater would skip it as "system same version".
    struct.pack_into("<I", head, 0x9C, 0x0D000000 | int(hashlib.md5(system).hexdigest()[:6], 16))
    result = bytes(head) + recovery + new_up

    # Read the finished file back the way the camera will.
    h, r, u = split(result)
    back = read_zip(u)
    changed = sorted(k for k in back if back[k] != stock.get(k))
    listed = dict(reversed(line.split(None, 1)) for line in back["upgrade/FW.md5"].decode().splitlines() if line.strip())
    bad = [n for n, m in listed.items() if hashlib.md5(back["upgrade/" + n]).hexdigest() != m]
    diff = [i for i in range(HEADER) if h[i] != header[i]]
    if (r != recovery or bad or changed != ["upgrade/FW.md5", "upgrade/system.bin"] or back.keys() != stock.keys()
            or any(not (0x84 <= i < 0x88 or 0x9C <= i < 0xA0) for i in diff) or h[0xA4]):
        raise SystemExit("self-check failed, nothing written")
    return result, {"md5": hashlib.md5(result).hexdigest(), "size": len(result), "system_bytes": len(system),
                    "system_free": SYSTEM_PARTITION - len(system), "changed": changed, "build": name, "scrubbed": scrub}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stock", type=Path)
    ap.add_argument("-o", "--out", type=Path)
    ap.add_argument("--card", type=Path, help="roost-sd-card.zip from Roost: build its settings and key in")
    ap.add_argument("--scrub", action="store_true", help="also take VicoHome's addresses out of the camera program")
    ap.add_argument("--any-version", action="store_true", help="accept an image this tool was not checked against")
    a = ap.parse_args()
    if a.card:
        with zipfile.ZipFile(a.card) as z:
            conf = z.read("roost/roost.conf").replace(b"\r\n", b"\n")
        if not re.search(rb"(?m)^key=[0-9a-f]{64}$", conf):
            raise SystemExit("that zip file has no camera key in it")
    else:
        conf = (FILES / "roost" / "roost.conf").read_bytes().replace(b"\r\n", b"\n")
    out = a.out or a.stock.with_name("roost-firmware.fw")
    if out.resolve() == a.stock.resolve():
        raise SystemExit("refusing to overwrite the stock firmware")
    result, report = build(a.stock.read_bytes(), conf, a.scrub, a.any_version)
    out.write_bytes(result)
    print(json.dumps({"output": str(out), **report, "contains_key": bool(a.card)}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
