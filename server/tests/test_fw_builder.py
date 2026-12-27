"""The web firmware builder. Set ROOST_TEST_STOCK_FW to a stock 1.19.900 file for the real thing."""
import os
import re
import sys
import unittest
from pathlib import Path
from urllib.parse import urlencode

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path[:0] = [str(HERE.parent), str(HERE), str(REPO / "tools")]

import build_roost_fw as tool  # noqa: E402
import fw_builder  # noqa: E402
from test_camera import Base, firmware  # noqa: E402

STOCK = os.environ.get("ROOST_TEST_STOCK_FW")
HOME, URL = "192.168.7.20:8787", "https://roost.example.com"


class TestBuilder(Base):
    def build(self, raw=b"", **q):
        return self.admin("/api/ota/build?" + urlencode({"mode": "remote", "home": HOME, "url": URL, **q}), raw=raw)

    def test_addresses(self):
        for q, why in (({"mode": "x"}, "mode"), ({"url": ""}, "web address"), ({"url": "http://roost.example.com"}, "https"),
                       ({"url": "https://a.b/$(reboot)"}, "https"), ({"home": "192.168.7.20;reboot"}, "IP address"),
                       ({"home": "300.1.1.1"}, "IP address"), ({"mode": "local", "home": ""}, "home address"),
                       ({"url": "https://roost.example.com\nkey=1"}, "https")):
            code, d = self.build(b"x", **q)
            self.assertEqual(code, 400, q)
            self.assertIn(why, d["error"])
        cam = self.state.camera
        self.assertEqual(fw_builder.target(cam, "local", "192.168.7.20", URL), (HOME, ""))
        self.assertEqual(fw_builder.target(cam, "remote", "", "roost.example.com"), ("", URL))

    def test_needs_a_stock_file(self):
        self.assertIn("choose your stock", self.build()[1]["error"])
        self.assertIn("not the stock 1.19.900", self.build(firmware())[1]["error"])
        self.assertEqual(self.build(base="0123456789abcdef")[0], 404)
        self.assertFalse(fw_builder.BUSY.locked())

    def test_one_at_a_time(self):
        with fw_builder.BUSY:
            self.assertIn("still running", self.build(firmware())[1]["error"])

    def test_dockerfile_has_every_module(self):
        docker = (REPO / "server" / "Dockerfile").read_text()
        local = {p.stem for p in (REPO / "server").glob("*.py")} | {p.stem for p in (REPO / "tools").glob("*.py")}
        todo, seen = ["server", "build_roost_fw"], set()
        while todo:
            name = todo.pop()
            if name in seen:
                continue
            seen.add(name)
            path = next(p for p in (REPO / "server" / f"{name}.py", REPO / "tools" / f"{name}.py") if p.is_file())
            self.assertTrue(f"{path.parent.name}/{name}.py" in docker or f"{path.parent.name}/*.py" in docker, name)
            todo += [m for m in re.findall(r"^\s*(?:from|import) (\w+)", path.read_text(encoding="utf-8"), re.M) if m in local]

    @unittest.skipUnless(STOCK, "ROOST_TEST_STOCK_FW is not set")
    def test_real_build(self):
        stock = Path(STOCK).read_bytes()
        _, _, up = tool.split(stock)
        original = tool.Squash(tool.read_zip(up)["upgrade/system.bin"]).root["kids"]["bin"]["kids"]["dev_app"]
        code, d = self.admin("/api/ota/firmware?filename=stock.fw", raw=stock)
        self.assertEqual(code, 200, d)
        for q, scrub in (({"mode": "remote"}, False), ({"mode": "local", "scrub": "1"}, True)):
            code, made = self.build(base=d["firmware"]["id"], **q)
            self.assertEqual(code, 200, made)
            fw = made["firmware"]
            self.assertTrue(fw["private"] and not fw["old_key"])
            self.assertEqual(fw["scrubbed"], scrub)
            data = self.req(f"/api/ota/firmware/{fw['id']}/file")[1]
            sq = tool.Squash(tool.read_zip(tool.split(data)[2])["upgrade/system.bin"])
            roost, bin_ = sq.root["kids"]["roost"]["kids"], sq.root["kids"]["bin"]["kids"]
            conf = sq.content(roost["roost.conf"]).decode()
            self.assertIn("\nserver=192.168.7.20\n", conf)
            self.assertIn(f"\nurl={'' if q['mode'] == 'local' else URL}\n", conf)
            self.assertIn(f"\nkey={self.state.camera.saved['key']}\n", conf)
            self.assertEqual(sq.content(roost["build"]).decode(), fw["build"])
            self.assertIn(b"start.sh", sq.content(bin_["dev_app"]))  # the program the camera starts at boot starts Roost
            app = sq.content(roost["dev_app"])
            self.assertEqual(len(app), original["size"])
            for name in (b"node-matcher-prod.vicohome.io", b"ntp-new.vicoo.tech", b"223.5.5.5", b"wss://ap.addx.live/websocket"):
                self.assertEqual(b"\0" + name + b"\0" in app, not scrub, name)


if __name__ == "__main__":
    unittest.main()
