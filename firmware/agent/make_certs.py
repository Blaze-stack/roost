#!/usr/bin/env python3
"""Write certs.h: the certificate authorities Cloudflare uses for visitors' connections.

Usage: python3 make_certs.py [folder with .pem files]   (default /etc/ssl/certs)
"""
import base64
import re
import sys
from pathlib import Path

NAMES = ["ISRG_Root_X1", "ISRG_Root_X2", "GTS_Root_R1", "GTS_Root_R4", "SSL.com_TLS_ECC_Root_CA_2022",
         "SSL.com_TLS_RSA_Root_CA_2022", "Sectigo_Public_Server_Authentication_Root_E46",
         "Sectigo_Public_Server_Authentication_Root_R46"]
folder = Path(sys.argv[1] if len(sys.argv) > 1 else "/etc/ssl/certs")
out = ["/* Written by make_certs.py. Let's Encrypt, Google, SSL.com and Sectigo roots. */"]
for i, name in enumerate(NAMES):
    pem = (folder / f"{name}.pem").read_text()
    der = base64.b64decode(re.search(r"-----BEGIN CERTIFICATE-----(.+?)-----END", pem, re.S)[1])
    out.append(f"static const unsigned char ca{i}[] = {{ /* {name} */")
    out += ["    " + ",".join(map(str, der[j:j + 24])) + "," for j in range(0, len(der), 24)]
    out.append("};")
out.append("static const struct { const unsigned char *der; int len; } ROOTS[] = {")
out += [f"    {{ca{i}, sizeof ca{i}}}," for i in range(len(NAMES))]
out.append("};")
Path(__file__).with_name("certs.h").write_text("\n".join(out) + "\n")
