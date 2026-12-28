"""Weather, the feeder log, and the page anybody may see."""
import json
import subprocess
import sys
import time
import unittest
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_camera import Base  # noqa: E402 (also finds the server's modules)

DAY = 86400
JAY, WREN = "Blue Jay", "Carolina Wren"


class GardenBase(Base):
    def setUp(self):
        super().setUp()
        self.db, self.g, self.now = self.state.db, self.state.garden, time.time()
        self.asked = []
        self.g.get = self.service

    def service(self, url):
        self.asked.append(url)
        q = {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
        if "geocoding" in url:
            return {"results": [{"name": "Springfield", "admin1": "Missouri", "country_code": "US", "latitude": 37.21533, "longitude": -93.29824}]}
        first = int((self.now - int(q["past_days"]) * DAY) // DAY * DAY)
        hours = [first + 3600 * i for i in range((int(q["past_days"]) + 1) * 24)]
        cold = [datetime.fromtimestamp(h, self.db.tz).day % 2 == 0 for h in hours]
        return {"hourly": {"time": hours, "temperature_2m": [-5.0 if c else 15.0 for c in cold], "rain": [0.0] * len(hours), "snowfall": [0.4 if c else 0.0 for c in cold],
                           "wind_speed_10m": [5.0] * len(hours), "cloud_cover": [50.0] * len(hours)}}

    def visits(self, ts, n, species=JAY, **more):
        for i in range(n):
            v = self.db.create_visit(camera="birdfeeder", ts=ts + i * 60, **more)
            self.db.set_identification(v["id"], species=species, confidence=0.9, detections=[], status="identified", backend="roost")


class TestWeather(GardenBase):
    def test_nothing_is_asked_without_a_place(self):
        self.g.tick()
        self.assertEqual(self.asked, [])
        self.assertIsNone(self.admin("/api/garden")[1]["weather"])

    def test_visits_by_weather(self):
        place = self.admin("/api/garden/places?q=spring")[1]["places"][0]
        self.assertEqual(place, {"name": "Springfield, Missouri, US", "lat": 37.22, "lon": -93.3})  # not the exact spot
        for d in range(9):
            noon = datetime.fromtimestamp(self.now - d * DAY, self.db.tz).replace(hour=12, minute=0, second=0, microsecond=0)
            if noon.timestamp() + 3600 > self.now:
                continue
            self.visits(noon.timestamp(), 6 if noon.day % 2 == 0 else 2)
        self.admin("/api/garden", {"place": place})
        self.g.last = 0
        self.g.tick()
        w = self.admin("/api/garden")[1]["weather"]
        self.assertEqual([(t["from"], t["per_hour"]) for t in w["temps"]], [(20, 6.0), (50, 2.0)])
        self.assertEqual({k["kind"]: k["per_hour"] for k in w["kinds"]}, {"Dry": 2.0, "Snow": 6.0})
        self.assertEqual([t["from"] for t in self.admin("/api/garden", {"fahrenheit": False})[1]["weather"]["temps"]], [-5, 15])
        self.assertIsNone(self.admin("/api/garden", {"place": None})[1]["place"])
        with self.db.lock, self.db._connect() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM weather").fetchone()[0], 0)
        self.assertEqual(self.admin("/api/garden", {"place": {"lat": 200, "lon": 0}})[0], 400)

    def test_a_service_that_is_down(self):
        self.g.place = {"name": "x", "lat": 1, "lon": 1}
        self.g.get = lambda url: (_ for _ in ()).throw(OSError("down"))
        self.g.tick()
        self.assertIn("could not be reached", self.admin("/api/garden")[1]["error"])
        self.assertEqual(self.admin("/api/garden/places?q=spring")[0], 400)


class TestFeeder(GardenBase):
    def test_which_seed_brings_what(self):
        for ago, seed in ((10, "Safflower"), (5, "Suet")):
            self.assertEqual(self.admin("/api/garden/log", {"what": "refill", "seed": seed, "ts": self.now - ago * DAY})[0], 200)
        self.visits(self.now - 9 * DAY, 5)
        self.visits(self.now - 4 * DAY, 20, WREN)
        got = self.admin("/api/garden")[1]
        self.assertEqual([(s["seed"], s["per_day"], s["species"][0]["species"]) for s in got["by_seed"]], [("Suet", 4.0, WREN), ("Safflower", 1.0, JAY)])
        self.assertEqual(set(got["seeds"][:2]), {"Safflower", "Suet"})
        self.assertEqual(len(self.admin("/api/garden/unlog", {"id": got["log"][0]["id"]})[1]["log"]), 1)
        self.assertEqual(self.admin("/api/garden/unlog", {"id": 99})[0], 404)
        self.assertEqual(self.admin("/api/garden/log", {"what": "eat"})[0], 400)

    def test_maybe_empty(self):
        self.pair()
        self.state.camera.called({"agent": "3.6"}, False)
        self.g.log({"what": "refill", "ts": self.now - 6 * DAY}, "birdfeeder")
        for d in range(1, 6):
            self.visits(self.now - d * DAY - 7200, 15)
        self.assertTrue(self.g.maybe_empty(self.now))
        at = datetime.fromtimestamp(self.now, self.db.tz).replace(hour=12).timestamp()
        self.g.maybe_empty = lambda now: True
        self.g.watch_feeder(at)
        self.g.watch_feeder(at + 600)
        self.assertEqual([e["event"] for e in self.state.events].count("feeder_quiet"), 1)
        del self.g.maybe_empty
        self.visits(self.now - 3600, 12)
        self.assertFalse(self.g.maybe_empty(self.now))


    def feeder(self, i=0):
        return self.admin("/api/garden")[1]["feeders"][i]

    def test_how_long_a_fill_lasts(self):
        day = lambda ago: self.now - ago * DAY
        fill = lambda ago, seed="Safflower", **more: self.admin("/api/garden/log", {"what": "refill", "seed": seed, "ts": day(ago), **more})
        self.assertIsNone(self.feeder()["seed"])
        fill(20)
        self.visits(day(19), 40)
        self.assertEqual((self.feeder()["seed"], self.feeder()["birds"], self.feeder()["left"]), ("Safflower", 40, None))  # nobody knows yet
        fill(15, left=50)  # half was eaten by 40, so a full one lasts 80
        self.assertEqual((self.feeder()["lasts"], self.feeder()["left"], self.feeder()["from"]), (80, 100, 1))
        self.visits(day(14), 100)
        self.admin("/api/garden/log", {"what": "empty", "ts": day(12)})
        got = self.feeder()
        self.assertEqual((got["left"], got["empty"], got["lasts"]), (0, True, 93))  # 140 birds for one and a half
        fill(10)
        self.visits(day(9), 30)
        fill(8, "Suet")  # nobody said how much was left: that does not count, and suet is not known yet
        self.visits(day(2), 60)
        got = self.feeder()
        self.assertEqual((got["seed"], got["lasts"], got["left"], got["from"]), ("Suet", 93, 35, 2))
        self.assertAlmostEqual(got["days"], 33 / 20, delta=0.2)
        self.assertEqual(self.admin("/api/garden", {"lasts": {"birdfeeder": 200}})[1]["feeders"][0]["left"], 70)
        self.assertEqual(self.admin("/api/garden", {"lasts": {"birdfeeder": None}})[1]["feeders"][0]["left"], 35)
        for bad in ({"lasts": {"birdfeeder": 2}}, {"low": 12}, {"feeds": []}, {"feeds": "x"}):
            self.assertEqual(self.admin("/api/garden", bad)[0], 400, bad)
        self.assertEqual(fill(1, left=120)[0], 400)

    def test_every_camera_has_its_own(self):
        two = self.admin("/api/cameras", {"name": "Window"})[1]
        key = [u for u in self.state.units.all.values() if not u.main][0].key
        self.assertEqual(self.admin("/api/garden/log", {"what": "refill", "seed": "nyjer", "camera": key, "ts": self.now - DAY})[0], 200, two)
        self.admin("/api/garden/log", {"what": "refill", "seed": "Suet", "ts": self.now - DAY})
        self.visits(self.now - 7200, 12)
        got = self.admin("/api/garden")[1]
        self.assertEqual([(f["name"], f["seed"], f["birds"]) for f in got["feeders"]], [("Bird Feeder", "Suet", 12), ("Window", "Nyjer", 0)])
        self.assertEqual({s["seed"]: s["visits"] for s in got["by_seed"]}, {"Suet": 12, "Nyjer": 0})
        self.assertEqual(self.admin("/api/garden/log", {"what": "refill", "camera": "nowhere"})[0], 400)

    def test_kinds_of_feed_of_ones_own(self):
        self.admin("/api/garden/log", {"what": "refill", "seed": "Grandma's mix"})
        got = self.admin("/api/garden")[1]
        self.assertEqual(got["seeds"][0], "Grandma's mix")
        self.admin("/api/garden", {"feeds": ["Suet", " Grandma's  mix ", "suet", "Woodpecker blend"]})
        self.assertEqual(self.admin("/api/garden")[1]["feeds"], ["Suet", "Grandma's mix", "Woodpecker blend"])
        self.assertEqual(type(self.g)(self.state).feeds, ["Suet", "Grandma's mix", "Woodpecker blend"])

    def test_it_says_so_before_it_is_empty(self):
        sent = []
        self.state.alerts.send = lambda event, about, *a, **k: sent.append((event, about["message"]))
        self.admin("/api/garden", {"lasts": {"birdfeeder": 50}, "low": 25})
        self.g.log({"what": "refill", "seed": "Safflower", "ts": self.now - 2 * DAY}, "birdfeeder")
        self.visits(self.now - DAY, 30)
        self.g.running_low(self.now)
        self.assertEqual(sent, [])
        self.visits(self.now - 7200, 10)
        self.g.running_low(self.now)
        self.g.running_low(self.now)
        self.assertEqual(len(sent), 1)
        self.assertIn("The safflower at Bird Feeder is about 20% full: 40 birds since the refill, and one lasts about 50.", sent[0][1])
        type(self.g)(self.state).running_low(self.now)  # also not again after a restart
        self.assertEqual(len(sent), 1)
        self.g.log({"what": "refill", "seed": "Safflower", "ts": self.now - 3600}, "birdfeeder")
        self.visits(self.now - 3500, 45)
        self.g.running_low(self.now)
        self.assertEqual(len(sent), 2)


class TestPublicPage(GardenBase):
    def test_only_with_the_address_and_only_the_birds(self):
        jpg = Path(self.tmp.name) / "snapshots"
        (jpg / "1.jpg").write_bytes(b"\xff\xd8one")
        (jpg / "2.jpg").write_bytes(b"\xff\xd8two")
        self.visits(self.now - 30, 1, "<b>Jay</b>", snapshot_path="snapshots/1.jpg")
        other = self.db.create_visit(camera="birdfeeder", ts=self.now, snapshot_path="snapshots/2.jpg")  # nobody knows yet what this is
        self.assertFalse(self.admin("/api/public-page")[1]["on"])
        path = self.admin("/api/public-page", {"on": True, "title": "My <birds>"})[1]["path"]
        status, page, head = self.req(path)
        self.assertEqual(status, 200)
        self.assertIn(b"My &lt;birds&gt;", page)
        self.assertIn(b"&lt;b&gt;Jay&lt;/b&gt;", page)
        self.assertNotIn(b"<b>Jay</b>", page)
        self.assertIn("noindex", head["X-Robots-Tag"])
        self.assertEqual(self.req(path + "/1.jpg")[1], b"\xff\xd8one")
        self.assertEqual(self.req(f"{path}/{other['id']}.jpg")[0], 404)
        self.assertEqual(self.req(path + "/recap.mp4")[0], 404)
        self.assertEqual(self.req("/p/" + "x" * 22)[0], 404)
        new = self.admin("/api/public-page", {"new_address": True})[1]["path"]
        self.assertEqual((self.req(path)[0], self.req(new)[0]), (404, 200))
        self.admin("/api/public-page", {"on": False})
        self.assertEqual((self.req(new)[0], self.req(new + "/1.jpg")[0]), (404, 404))

    def test_small_pictures(self):
        folder = Path(self.tmp.name) / "snapshots"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=2304x1296", "-frames:v", "1", "-q:v", "2", str(folder / "5.jpg")], check=True)
        status, body, head = self.req("/media/small/5.jpg")[:3]
        self.assertEqual((status, head["Content-Type"]), (200, "image/jpeg"))
        self.assertLess(len(body), (folder / "5.jpg").stat().st_size / 5)
        made = Path(self.tmp.name) / "small" / "5.jpg"
        before = made.stat().st_mtime_ns
        self.req("/media/small/5.jpg")
        self.assertEqual(made.stat().st_mtime_ns, before)
        (folder / "6.jpg").write_bytes(b"not a picture")
        self.assertEqual(self.req("/media/small/6.jpg")[1], b"not a picture")
        for name in ("7.jpg", "..%2F..%2Froost.sqlite3", "../roost.sqlite3", ".5.jpg", ""):
            self.assertEqual(self.req("/media/small/" + name)[0], 404, name)

    def test_it_opens_nothing_else(self):
        self.stop()
        self.start(auth_token="secret-token", api_token="secret-token")
        self.state.public.save({"on": True}, lambda p, d: None)
        self.assertEqual(self.req(self.state.public.describe()["path"])[0], 200)
        if self.state.auth_enabled():
            self.assertEqual({self.req(p)[0] for p in ("/api/status", "/api/public-page", "/api/garden", "/media/snapshots/1.jpg")}, {401})


if __name__ == "__main__":
    unittest.main()
