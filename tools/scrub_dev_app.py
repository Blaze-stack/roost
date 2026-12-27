"""Take VicoHome's addresses out of the stock camera program (dev_app 1.19.900).

Second line of defence. The Roost agent already blocks every internet address except Roost; with
this, the program itself no longer knows where VicoHome is either. All of its cloud names, the
stored cloud addresses in /config and the fallback DNS servers are pointed at "roost.invalid", a name
that by definition never exists (RFC 2606), or at the camera itself.

The addresses and instructions were worked out by Joni for a version of dev_app that talks to Roost
directly. Every original byte is compared first, so any other build is refused. Length and layout of
the program stay the same.
"""
from __future__ import annotations

import struct

TEXT = 0x400000  # the program is mapped here from file offset 0
NOWHERE = b"roost.invalid"
HOST_VA, URL_VA = 0x7E9C94, 0x809880  # slots that hold the bare name and https://name afterwards

HOSTS = (b"node-matcher-prod.vicohome.io", b"node-matcher-pre.vicohome.io", b"node-matcher-staging.vicohome.io",
         b"node-matcher-test.addx.live", b"api-%s.vicohome.io", b"api-local.vicohome.io", b"api-stage.addx.live",
         b"api-test.addx.live", b"api-local.safemo.com", b"api.addx.live", b"api-%s.addx.live", b"ntp-new.vicoo.tech")
URLS = (b"https://api-stage.addx.live/device/direct/uploadLog", b"https://api-test.addx.live/device/direct/uploadLog",
        b"https://api.addx.live/device/direct/uploadLog", b"https://api-%s.addx.live/device/direct/uploadLog",
        b"wss://ap.addx.live/websocket", b"https://api.safemo.com", b"https://api-us.safemo.com",
        b"https://api-%s.safemo.com", b"https://api-stage.safemo.com", b"https://api-test.safemo.com",
        b"https://us-prod-log-sandbox.theunismart.com", b"https://us-test-log.theunismart.com")
DNS = (b"223.5.5.5", b"223.6.6.6", b"114.114.114.114", b"180.76.76.76")

CODE = [  # (address, instruction before, instruction after)
    (0x7582B8, 0x3C070097, 0x3C070081), (0x7582C0, 0x24E7E368, 0x24E79880),  # stored cloudUrl
    (0x53EB7C, 0x3C070097, 0x3C070081), (0x53EB80, 0x24E7E728, 0x24E79880),  # stored analyticsUrl
    (0x490A08, 0x13C00156, 0x00000000), (0x490A10, 0x0C233DD8, 0x02801025),  # node matcher: use the name,
    (0x490A14, 0x03C02025, 0x00000000),                                      # not a stored address
]
for _lui, _addiu in ((0x4F78F0, 0x4F78F8), (0x501F18, 0x501F28), (0x5A61F8, 0x5A6200),  # MQTT server name
                     (0x75851C, 0x758540), (0x767C00, 0x767C08), (0x7682BC, 0x7682C8)):
    CODE += [(_lui, 0x3C060080, 0x3C06007F), (_addiu, 0x24C6719C, 0x24C69C94)]


def scrub(program: bytes) -> bytes:
    out = bytearray(program)

    def replace(old: bytes, new: bytes) -> None:
        at, seen = 0, 0
        while (at := out.find(b"\0" + old + b"\0", at)) >= 0:
            out[at + 1:at + 1 + len(old)] = new.ljust(len(old), b"\0")
            seen += 1
            at += len(old)
        if not seen:
            raise ValueError(f"{old.decode()} is not in this camera program; only 1.19.900 is supported")

    for name in HOSTS:
        replace(name, NOWHERE)
    for url in URLS:
        replace(url, url[:url.index(b"//") + 2] + NOWHERE)
    for ip in DNS:
        replace(ip, b"127.0.0.1")
    for va, text in ((HOST_VA, NOWHERE), (URL_VA, b"https://" + NOWHERE)):
        if out[va - TEXT:va - TEXT + len(text) + 1] != text + b"\0":
            raise ValueError("this camera program is laid out differently; only 1.19.900 is supported")
    for va, old, new in CODE:
        if out[va - TEXT:va - TEXT + 4] != struct.pack("<I", old):
            raise ValueError("this camera program has different code; only 1.19.900 is supported")
        out[va - TEXT:va - TEXT + 4] = struct.pack("<I", new)
    return bytes(out)
