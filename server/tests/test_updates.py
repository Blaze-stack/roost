"""New versions: asking for them, installing them, and going back."""
import hashlib
import io
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from test_camera import Base  # noqa: E402 (also finds the server's modules)

import launch  # noqa: E402


def release(version, files, image=1, listed=None):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("release.json", json.dumps({"version": version, "image": image, "files": listed or {n: hashlib.sha256(b).hexdigest() for n, b in files.items()}}))
        for n, b in files.items():
            z.writestr(n, b)
    return out.getvalue()


def small(version, body):
    return {"server.py": body.encode(), "ha_api.py": f'SERVER_VERSION = "{version}"\n'.encode()}


class TestUpdates(Base):
    def setUp(self):
        super().setUp()
        self.u = self.state.updates
        self.u.can_install, self.u.version = True, "0.3.0"
        self.u.quit = mock.Mock()
        self.publish("0.4.0", release("0.4.0", small("0.4.0", "print('hi')")))

    def publish(self, version, blob, digest=None):
        self.blob = blob
        answer = {"tag_name": f"v{version}", "body": "Better", "assets": [{"name": f"roost-server-{version}.zip", "browser_download_url": "https://x/y.zip", "size": len(blob),
                                                                           "digest": "sha256:" + (digest or hashlib.sha256(blob).hexdigest())}]}
        self.u.open = lambda url, most: json.dumps(answer).encode() if "api.github.com" in url else self.blob

    def test_install(self):
        self.assertEqual(self.admin("/api/updates/install", {})[0], 400)  # nothing known yet
        got = self.admin("/api/updates/check", {})[1]
        self.assertTrue(got["newer"])
        self.assertNotIn("url", got["latest"])
        self.assertEqual(self.admin("/api/updates/install", {})[0], 200)
        self.u.quit.assert_called_once()
        data = Path(self.tmp.name)
        self.assertEqual(len(list((data / "backups").glob("*.sqlite3"))), 1)
        with mock.patch.object(launch, "HERE", HERE.parent):
            self.assertEqual(launch.choose(data / "releases"), (data / "releases" / "0.4.0", "0.4.0"))
        self.u.version = "0.4.0"
        self.u.started()
        self.assertTrue(launch.read(data / "releases" / "current.json")["good"])

    def refused(self, blob, digest=None):
        self.publish("0.4.0", blob, digest)
        self.u.ask()
        status, got = self.admin("/api/updates/install", {})[:2]
        self.assertEqual(status, 400, got)
        self.u.quit.assert_not_called()
        self.assertFalse((self.u.releases / "current.json").exists())
        return got["error"]

    def test_what_is_refused(self):
        good = small("0.4.0", "print(1)")
        self.assertIn("checksum", self.refused(release("0.4.0", good), "0" * 64))
        self.assertIn("another version", self.refused(release("0.5.0", good)))
        self.assertIn("Docker image", self.refused(release("0.4.0", good, image=99)))
        self.assertIn("server.py is damaged", self.refused(release("0.4.0", good, listed={n: "0" * 64 for n in good})))
        self.assertIn("not complete", self.refused(release("0.4.0", good, listed={"server.py": "x", "b": "y"})))
        self.assertIn("not allowed", self.refused(release("0.4.0", {**good, "../../evil.py": b""})))
        self.assertIn("damaged", self.refused(release("0.4.0", {**good, "bad.py": b"def ("})))
        self.assertIn("damaged", self.refused(b"no zip"))
        self.u.can_install = False
        self.assertIn("launcher", self.admin("/api/updates/install", {})[1]["error"])

    def test_by_itself(self):
        self.state.alerts.send = mock.Mock(return_value=0)
        self.u.tick()
        self.u.tick()
        self.assertEqual([c.args[0] for c in self.state.alerts.send.call_args_list], ["update"])
        self.u.quit.assert_not_called()
        self.admin("/api/updates", {"auto": True, "hour": time.localtime().tm_hour})
        self.u.state.db.tz = None
        self.state.in_use = lambda: True
        self.u.tick()
        self.u.quit.assert_not_called()
        self.state.in_use = lambda: False
        self.u.tick()
        self.u.quit.assert_called_once()

    def test_no_release_yet(self):
        import urllib.error
        self.u.open = mock.Mock(side_effect=urllib.error.HTTPError("u", 404, "", {}, None))
        self.assertIn("No release", self.admin("/api/updates/check", {})[1]["error"])

    def test_the_release_file(self):
        sys.path.insert(0, str(HERE.parent.parent / "tools"))
        import make_release
        with tempfile.TemporaryDirectory() as tmp:
            path = make_release.pack(Path(tmp))
            version = launch.version_of(HERE.parent)
            self.assertEqual(path.name, f"roost-server-{version}.zip")
            self.u.unpack(path.read_bytes(), version)
        folder = self.u.releases / version
        image = (HERE.parent / "Dockerfile").read_text()
        for name in re.findall(r"tools/\S+\.py", image):
            self.assertTrue((folder / name).is_file(), name)
        for name in ("server.py", "launch.py", "static/app.js", "models/birds.tflite", "camera_files/roost/roost-agent"):
            self.assertEqual((folder / name).read_bytes(), (HERE.parent / name).read_bytes())


class TestLauncher(unittest.TestCase):
    def run_it(self, *versions, current, seconds=20):
        """The launcher with little servers instead of Roost: each writes its name and does what it is told."""
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        app, rel = tmp / "app", tmp / "data" / "releases"
        for version, folder, do in versions:
            to = app if folder == "app" else rel / version
            to.mkdir(parents=True)
            (to / "ha_api.py").write_text(f'SERVER_VERSION = "{version}"\n')
            (to / "server.py").write_text(f"import os,time\nopen({str(tmp / 'log')!r}, 'a').write('{version} ')\n{do}\n")
        rel.mkdir(parents=True, exist_ok=True)
        (app / "launch.py").write_bytes((HERE.parent / "launch.py").read_bytes())
        (rel / "current.json").write_text(json.dumps(current))
        p = subprocess.Popen([sys.executable, str(app / "launch.py")], env={**os.environ, "ROOST_DATA_DIR": str(tmp / "data")}, stdout=subprocess.DEVNULL)
        end = time.time() + seconds
        while time.time() < end and "stays" not in (log := (tmp / "log").read_text() if (tmp / "log").exists() else "") and p.poll() is None:
            time.sleep(0.1)
        p.send_signal(signal.SIGTERM)
        return log.split(), p.wait(10), launch.read(rel / "current.json")

    STAY = "open(os.path.join(os.environ['ROOST_DATA_DIR'], '..', 'log'), 'a').write('stays '); time.sleep(60)"

    def test_a_good_one(self):
        log, code, now = self.run_it(("0.3.0", "app", "raise SystemExit(75)"), ("0.4.0", "", self.STAY), current={"version": "0.4.0", "good": False, "tries": 0})
        self.assertEqual((log, code, now["tries"]), (["0.4.0", "stays"], 0, 1))

    def test_a_bad_one_is_taken_back(self):
        log, _, now = self.run_it(("0.3.0", "app", "raise SystemExit(3)"), ("0.4.0", "", self.STAY), ("0.5.0", "", "raise SystemExit(1)"),
                                  current={"version": "0.5.0", "before": "0.4.0", "good": False, "tries": 0})
        self.assertEqual(log, ["0.5.0", "0.5.0", "0.4.0", "stays"])
        self.assertEqual((now["version"], now["failed"]), ("0.4.0", "0.5.0"))

    def test_a_newer_image_wins(self):
        log, _, _ = self.run_it(("0.6.0", "app", self.STAY), ("0.5.0", "", self.STAY), current={"version": "0.5.0", "good": True})
        self.assertEqual(log, ["0.6.0", "stays"])


if __name__ == "__main__":
    unittest.main()
