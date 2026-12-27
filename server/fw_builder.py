"""Build a Roost firmware for this camera from the user's own stock .fw.

The work is done by tools/build_roost_fw.py: it adds the Roost agent and starts it at every boot. Here
the addresses the camera should use are checked, and this Roost's key is filled in.
"""
from __future__ import annotations

import sys
import threading
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUSY = threading.Lock()  # a build takes a while and a good part of one processor


class BuilderError(ValueError):
    """The request is not valid, or the build failed. The text is shown to the user."""


def _tool():
    for root in (HERE.parent, HERE):
        if (root / "tools" / "build_roost_fw.py").is_file():
            if str(root / "tools") not in sys.path:
                sys.path.insert(0, str(root / "tools"))
            import build_roost_fw
            return build_roost_fw
    raise BuilderError("this Roost was installed without the firmware builder")


def target(cam, mode: str, home: str, url: str) -> tuple[str, str]:
    """The two addresses to build in. In local mode the camera gets no web address at all."""
    if mode not in ("remote", "local"):
        raise BuilderError("mode must be remote or local")
    try:
        home, url = cam.clean_home(home), cam.clean_url(url) if mode == "remote" else ""
    except ValueError as exc:
        raise BuilderError(str(exc)) from None
    if mode == "remote" and not url:
        raise BuilderError("enter the web address of this Roost, like https://roost.example.com")
    if mode == "local" and not home:
        raise BuilderError("enter the home address of this Roost, like 192.168.7.20:8787")
    return home, url


def build_custom_fw(cam, camera_name: str, stock: bytes, mode: str, home: str, url: str, scrub: bool) -> tuple[bytes, dict]:
    home, url = target(cam, mode, home, url)
    tool = _tool()
    if not BUSY.acquire(blocking=False):
        raise BuilderError("another build is still running")
    try:
        if not cam.paired():
            cam.setup({"home": home, "url": url})
        conf = cam.conf(camera_name, home, url).encode()
        data, report = tool.build(stock, conf, scrub=scrub)
    except SystemExit as exc:
        raise BuilderError(str(exc) or "the build failed") from None
    finally:
        BUSY.release()
    return data, {"mode": mode, "target": url or "http://" + home, "build": report["build"], "key_id": cam.key_id(),
                  "scrubbed": int(scrub)}
