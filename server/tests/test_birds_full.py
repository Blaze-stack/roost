#!/usr/bin/env python3
"""Tests for the full Birds API (birds_api.BirdsRouter)."""
import csv
import io
import json
import sys
import tempfile
import unittest
from unittest import mock
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bird_id import BirdIdentifier
from birds_api import BirdsResponse, BirdsRouter, handle_birds, required_role
from db import VisitDB

TZ = "America/Chicago"
JPEG = bytes.fromhex(
    "ffd8ffe000104a46494600010100000100010000"
    "ffdb004300080606070605080707070909080a0c140d0c0b0b0c191213"
    "0f141d1a1f1e1d1a1c1c20242e2720222c231c1c2837292c30313434341f"
    "27393d38323c2e333432ffc0000b080001000101011100ffc40014100100"
    "00000000000000000000000000000000ffda0008010100003f00d2cf20ffd9"
)


def decode(resp):
    return json.loads(resp[2].decode("utf-8"))


class Base(unittest.TestCase):
    def setUp(self):
        without = mock.patch("bird_look.available", return_value=False)  # as if NumPy were missing
        without.start()
        self.addCleanup(without.stop)
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name)
        self.db = VisitDB(self.data / "roost.sqlite3", TZ)
        self.cfg = {"data_dir": str(self.data), "bird_backend": "auto", "timezone": TZ}
        self.clf = BirdIdentifier(self.cfg)
        self.api = BirdsRouter(self.db, self.clf, self.cfg)
        self.tz = ZoneInfo(TZ)

    def tearDown(self):
        self.tmp.cleanup()

    def call(self, method, path, query=None, body=None, content_type=""):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
            content_type = content_type or "application/json"
        resp = self.api.handle(method, path, query, body or b"", content_type)
        self.assertIsInstance(resp, tuple)
        self.assertEqual(len(resp), 3)
        return resp

    def add(self, species=None, *, days_ago=0, hour=12, minute=0, confidence=None, detections=None,
            camera="feeder", notes="", source="test", snapshot=None):
        now = datetime.now(self.tz)
        day = (now - timedelta(days=days_ago)).date()
        ts = datetime(day.year, day.month, day.day, hour, minute, tzinfo=self.tz).timestamp()
        if ts > now.timestamp():
            # Early in the local day the requested hour is still ahead; use an earlier moment today instead.
            midnight = datetime(day.year, day.month, day.day, tzinfo=self.tz).timestamp()
            ts = midnight + (now.timestamp() - midnight) * (hour * 60 + minute) / 1440.0
        visit = self.db.create_visit(camera=camera, species=species, confidence=confidence,
                                     detections=detections, source=source, notes=notes, ts=ts,
                                     snapshot_path=snapshot,
                                     status="identified" if species else "pending")
        return visit["id"]

    def set_flags(self, visit_id, *, verified=None, empty=None, status=None):
        with self.db.lock, self.db._connect() as conn:
            if verified is not None:
                conn.execute("UPDATE visits SET verified = ? WHERE id = ?", (int(verified), visit_id))
            if empty is not None:
                conn.execute("UPDATE visits SET empty = ? WHERE id = ?", (int(empty), visit_id))
            if status is not None:
                conn.execute("UPDATE visits SET status = ? WHERE id = ?", (status, visit_id))


class ResponseShapeTests(Base):
    def test_response_is_three_tuple_with_headers(self):
        resp = self.call("GET", "/api/birds/review")
        status, ctype, body = resp
        self.assertEqual(status, 200)
        self.assertEqual(ctype, "application/json")
        self.assertIsInstance(body, bytes)
        self.assertIsInstance(resp, BirdsResponse)
        self.assertEqual(resp.headers, {})

    def test_query_string_inside_path(self):
        for i in range(3):
            self.add()
        resp = self.call("GET", "/api/birds/review?limit=2")
        data = decode(resp)
        self.assertEqual(len(data["visits"]), 2)
        self.assertEqual(data["pending_count"], 3)

    def test_unknown_route_404_and_method_405(self):
        self.assertEqual(self.call("GET", "/api/birds/nope")[0], 404)
        self.assertEqual(self.call("GET", "/api/status")[0], 404)
        resp = self.call("DELETE", "/api/birds/review")
        self.assertEqual(resp[0], 405)
        self.assertIn("GET", resp.headers.get("Allow", ""))

    def test_required_role(self):
        self.assertEqual(required_role("GET", "/api/birds/gallery"), "viewer")
        self.assertEqual(required_role("POST", "/api/birds/review/1/confirm"), "operator")
        self.assertEqual(required_role("PUT", "/api/birds/model"), "operator")

    def test_stateless_wrapper(self):
        resp = handle_birds(self.db, self.clf, self.cfg, "GET", "/api/birds/dataset")
        self.assertEqual(resp[0], 200)


class ReviewTests(Base):
    def test_review_queue_only_unverified_non_empty_newest_first(self):
        old = self.add("Blue Jay", days_ago=3)
        mid = self.add(None, days_ago=1)
        new = self.add("Northern Cardinal", days_ago=0,
                       detections=[{"species": "Northern Cardinal", "confidence": 0.8},
                                   {"species": "Pyrrhuloxia", "confidence": 0.1}])
        verified = self.add("Tufted Titmouse", days_ago=0)
        self.db.update_visit(verified, {"verified": True})
        empty = self.add(None, days_ago=0)
        self.call("POST", f"/api/birds/review/{empty}/empty")

        resp = self.call("GET", "/api/birds/review")
        self.assertEqual(resp[0], 200)
        data = decode(resp)
        ids = [v["id"] for v in data["visits"]]
        self.assertEqual(ids, [new, mid, old])
        self.assertEqual(data["pending_count"], 3)
        self.assertIn("Blue Jay", data["suggested_species"])
        self.assertIn("Northern Cardinal", data["suggested_species"])
        top = data["visits"][0]
        self.assertEqual(top["suggested"][0]["species"], "Northern Cardinal")
        self.assertEqual(len(top["suggested"]), 2)
        for v in data["visits"]:
            self.assertFalse(v["verified"])
            self.assertFalse(v["empty"])

    def test_review_limit_and_bad_limit(self):
        for _ in range(5):
            self.add()
        data = decode(self.call("GET", "/api/birds/review", {"limit": "2"}))
        self.assertEqual(len(data["visits"]), 2)
        self.assertEqual(data["pending_count"], 5)
        self.assertEqual(self.call("GET", "/api/birds/review", "limit=abc")[0], 400)

    def test_confirm_marks_verified(self):
        vid = self.add("Blue Jay", confidence=0.6)
        resp = self.call("POST", f"/api/birds/review/{vid}/confirm")
        self.assertEqual(resp[0], 200)
        data = decode(resp)
        self.assertTrue(data["ok"])
        self.assertTrue(data["visit"]["verified"])
        self.assertFalse(data["visit"]["empty"])
        self.assertEqual(data["visit"]["species"], "Blue Jay")
        self.assertEqual(data["visit"]["status"], "verified")
        self.assertEqual(data["pending_count"], 0)
        stored = self.db.get(vid)
        self.assertTrue(stored["verified"])

    def test_confirm_with_species_and_notes(self):
        vid = self.add(None)
        resp = self.call("POST", f"/api/birds/review/{vid}/confirm",
                         body={"species": "  House Finch ", "notes": "male at feeder"})
        data = decode(resp)
        self.assertEqual(resp[0], 200)
        self.assertEqual(data["visit"]["species"], "House Finch")
        self.assertEqual(data["visit"]["notes"], "male at feeder")
        self.assertTrue(data["visit"]["verified"])
        self.assertFalse(data["visit"]["empty"])
        observed = [r["species"] for r in self.db.species_list()["observed"]]
        self.assertIn("House Finch", observed)

    def test_confirm_previously_empty_visit(self):
        vid = self.add("Blue Jay")
        self.call("POST", f"/api/birds/review/{vid}/empty")
        data = decode(self.call("POST", f"/api/birds/review/{vid}/confirm", body={"species": "Blue Jay"}))
        self.assertFalse(data["visit"]["empty"])
        self.assertTrue(data["visit"]["verified"])
        self.assertEqual(data["visit"]["species"], "Blue Jay")

    def test_mark_empty(self):
        vid = self.add("Blue Jay", confidence=0.7)
        resp = self.call("POST", f"/api/birds/review/{vid}/empty", body={"notes": "squirrel? no, wind"})
        self.assertEqual(resp[0], 200)
        v = decode(resp)["visit"]
        self.assertTrue(v["empty"])
        self.assertTrue(v["verified"])
        self.assertEqual(v["species"], "")
        self.assertEqual(v["status"], "empty")
        self.assertEqual(v["notes"], "squirrel? no, wind")
        self.assertEqual(decode(self.call("GET", "/api/birds/review"))["pending_count"], 0)

    def test_reopen_returns_to_queue(self):
        vid = self.add("Blue Jay")
        self.call("POST", f"/api/birds/review/{vid}/empty")
        data = decode(self.call("POST", f"/api/birds/review/{vid}/reopen"))
        self.assertFalse(data["visit"]["verified"])
        self.assertFalse(data["visit"]["empty"])
        self.assertEqual(data["pending_count"], 1)

    def test_review_errors(self):
        self.assertEqual(self.call("POST", "/api/birds/review/999/confirm")[0], 404)
        self.assertEqual(self.call("POST", "/api/birds/review/999/empty")[0], 404)
        self.assertEqual(self.call("POST", "/api/birds/review/abc/confirm")[0], 400)
        vid = self.add()
        self.assertEqual(self.call("POST", f"/api/birds/review/{vid}/confirm", body=b"{bad")[0], 400)
        self.assertEqual(self.call("POST", f"/api/birds/review/{vid}/confirm", body=b"[1]")[0], 400)
        self.assertEqual(self.call("GET", f"/api/birds/review/{vid}/confirm")[0], 405)
        self.assertFalse(self.db.get(vid)["verified"])


class GalleryTests(Base):
    def seed(self):
        self.ids = {}
        self.ids["card_v"] = self.add("Northern Cardinal", days_ago=0, notes="bright red male")
        self.db.update_visit(self.ids["card_v"], {"verified": True})
        self.ids["card_p"] = self.add("Northern Cardinal", days_ago=2)
        self.ids["jay"] = self.add("Blue Jay", days_ago=5, camera="side-feeder")
        self.ids["pending"] = self.add(None, days_ago=1)
        self.ids["empty"] = self.add(None, days_ago=1)
        self.call("POST", f"/api/birds/review/{self.ids['empty']}/empty", body={"notes": "leaves"})
        self.ids["old"] = self.add("Mourning Dove", days_ago=40)
        return self.ids

    def ids_of(self, data):
        return {v["id"] for v in data["visits"]}

    def test_gallery_all(self):
        ids = self.seed()
        data = decode(self.call("GET", "/api/birds/gallery"))
        self.assertEqual(data["total"], 6)
        self.assertEqual(len(data["visits"]), 6)
        self.assertEqual(data["limit"], 60)
        self.assertEqual(data["offset"], 0)
        self.assertEqual(set(data["species"]), {"Northern Cardinal", "Blue Jay", "Mourning Dove"})
        self.assertEqual(data["species"][0], "Northern Cardinal")
        ts = [v["ts"] for v in data["visits"]]
        self.assertEqual(ts, sorted(ts, reverse=True))
        self.assertIn(ids["old"], self.ids_of(data))

    def test_gallery_by_species(self):
        ids = self.seed()
        data = decode(self.call("GET", "/api/birds/gallery", "species=Northern%20Cardinal"))
        self.assertEqual(self.ids_of(data), {ids["card_v"], ids["card_p"]})
        self.assertEqual(data["total"], 2)

    def test_gallery_by_status(self):
        ids = self.seed()
        verified = decode(self.call("GET", "/api/birds/gallery", {"status": "verified"}))
        self.assertEqual(self.ids_of(verified), {ids["card_v"]})
        pending = decode(self.call("GET", "/api/birds/gallery", {"status": "pending"}))
        self.assertEqual(self.ids_of(pending), {ids["card_p"], ids["jay"], ids["pending"], ids["old"]})
        empty = decode(self.call("GET", "/api/birds/gallery", {"status": "empty"}))
        self.assertEqual(self.ids_of(empty), {ids["empty"]})
        self.assertEqual(self.call("GET", "/api/birds/gallery", {"status": "bogus"})[0], 400)

    def test_gallery_date_range_local_days(self):
        ids = self.seed()
        today = datetime.now(self.tz).date()
        start = (today - timedelta(days=3)).isoformat()
        data = decode(self.call("GET", "/api/birds/gallery", {"from": start}))
        self.assertEqual(self.ids_of(data), {ids["card_v"], ids["card_p"], ids["pending"], ids["empty"]})
        end = (today - timedelta(days=2)).isoformat()
        data = decode(self.call("GET", "/api/birds/gallery", {"from": start, "to": end}))
        # 'to' as a date is inclusive of that whole local day
        self.assertEqual(self.ids_of(data), {ids["card_p"]})
        self.assertEqual(self.call("GET", "/api/birds/gallery", {"from": "not-a-date"})[0], 400)

    def test_gallery_date_range_unix(self):
        ids = self.seed()
        cutoff = self.db.get(ids["jay"])["ts"]
        data = decode(self.call("GET", "/api/birds/gallery", {"from": str(cutoff)}))
        self.assertNotIn(ids["old"], self.ids_of(data))
        self.assertIn(ids["jay"], self.ids_of(data))

    def test_gallery_search(self):
        ids = self.seed()
        data = decode(self.call("GET", "/api/birds/gallery", {"q": "cardinal"}))
        self.assertEqual(self.ids_of(data), {ids["card_v"], ids["card_p"]})
        data = decode(self.call("GET", "/api/birds/gallery", {"q": "bright red"}))
        self.assertEqual(self.ids_of(data), {ids["card_v"]})
        data = decode(self.call("GET", "/api/birds/gallery", {"q": "side-feeder"}))
        self.assertEqual(self.ids_of(data), {ids["jay"]})
        data = decode(self.call("GET", "/api/birds/gallery", {"q": "leaves", "status": "empty"}))
        self.assertEqual(self.ids_of(data), {ids["empty"]})
        # LIKE wildcards in the query are literal
        data = decode(self.call("GET", "/api/birds/gallery", {"q": "%"}))
        self.assertEqual(data["total"], 0)

    def test_gallery_pagination(self):
        for i in range(7):
            self.add("Blue Jay", days_ago=i)
        p1 = decode(self.call("GET", "/api/birds/gallery", {"limit": "3", "offset": "0"}))
        p2 = decode(self.call("GET", "/api/birds/gallery", {"limit": "3", "offset": "3"}))
        p3 = decode(self.call("GET", "/api/birds/gallery", {"limit": "3", "offset": "6"}))
        self.assertEqual([p1["total"], p2["total"], p3["total"]], [7, 7, 7])
        self.assertEqual([len(p1["visits"]), len(p2["visits"]), len(p3["visits"])], [3, 3, 1])
        self.assertEqual(p2["offset"], 3)
        all_ids = [v["id"] for v in p1["visits"] + p2["visits"] + p3["visits"]]
        self.assertEqual(len(set(all_ids)), 7)
        combined = decode(self.call("GET", "/api/birds/gallery", {"species": "Blue Jay", "status": "pending",
                                                                   "limit": "2"}))
        self.assertEqual(combined["total"], 7)
        self.assertEqual(len(combined["visits"]), 2)


class PatternsTests(Base):
    def test_patterns_hourly_daily_species(self):
        # Cardinals at 07:00 and 08:00 today, jays at 08:00 yesterday, one empty, one old outside window
        c1 = self.add("Northern Cardinal", days_ago=1, hour=7, confidence=0.9)
        self.db.update_visit(c1, {"verified": True})
        self.add("Northern Cardinal", days_ago=1, hour=8, confidence=0.7)
        j1 = self.add("Blue Jay", days_ago=2, hour=8, confidence=0.5)
        self.add("Blue Jay", days_ago=2, hour=8)
        e = self.add(None, days_ago=1, hour=9)
        self.call("POST", f"/api/birds/review/{e}/empty")
        self.add("Mourning Dove", days_ago=45, hour=10)

        resp = self.call("GET", "/api/birds/patterns", {"days": "7"})
        self.assertEqual(resp[0], 200)
        data = decode(resp)
        self.assertEqual(data["days"], 7)
        self.assertEqual(data["timezone"], TZ)
        self.assertEqual(len(data["hourly"]), 24)
        self.assertEqual([h["hour"] for h in data["hourly"]], list(range(24)))
        hourly = {h["hour"]: h["count"] for h in data["hourly"]}
        self.assertEqual(hourly[7], 1)
        self.assertEqual(hourly[8], 3)
        self.assertEqual(hourly[9], 0)  # empty visits are not bird activity
        self.assertEqual(sum(hourly.values()), 4)

        self.assertEqual(len(data["daily"]), 7)
        today = datetime.now(self.tz).date()
        self.assertEqual(data["daily"][-1]["date"], today.isoformat())
        self.assertEqual(data["daily"][0]["date"], (today - timedelta(days=6)).isoformat())
        by_date = {d["date"]: d for d in data["daily"]}
        self.assertEqual(by_date[today.isoformat()]["count"], 0)
        yday = (today - timedelta(days=1)).isoformat()
        self.assertEqual(by_date[yday]["count"], 2)
        self.assertEqual(by_date[yday]["unique_species"], 1)
        d2 = (today - timedelta(days=2)).isoformat()
        self.assertEqual(by_date[d2]["count"], 2)
        self.assertEqual(by_date[d2]["unique_species"], 1)
        self.assertEqual(sum(d["count"] for d in data["daily"]), 4)

        stats = {s["species"]: s for s in data["species_stats"]}
        self.assertEqual(set(stats), {"Northern Cardinal", "Blue Jay"})
        card = stats["Northern Cardinal"]
        self.assertEqual(card["count"], 2)
        self.assertEqual(card["verified_count"], 1)
        self.assertAlmostEqual(card["avg_confidence"], 0.8)
        self.assertIn(card["peak_hour"], (7, 8))
        jay = stats["Blue Jay"]
        self.assertEqual(jay["count"], 2)
        self.assertEqual(jay["verified_count"], 0)
        self.assertEqual(jay["avg_confidence"], 0.5)
        self.assertEqual(jay["peak_hour"], 8)
        self.assertEqual(jay["first_seen"], jay["last_seen"])
        self.assertEqual(jay["first_seen"], self.db.get(j1)["time"])
        self.assertEqual(data["species_stats"][0]["count"], 2)

        self.assertEqual(data["totals"], {"visits": 5, "verified": 1, "pending": 3, "empty": 1,
                                          "unique_species": 2})
        self.assertIn(data["busiest_hour"], (7, 8))

    def test_patterns_default_window_and_empty_db(self):
        data = decode(self.call("GET", "/api/birds/patterns"))
        self.assertEqual(data["days"], 30)
        self.assertEqual(len(data["daily"]), 30)
        self.assertEqual(len(data["hourly"]), 24)
        self.assertEqual(data["species_stats"], [])
        self.assertEqual(data["totals"]["visits"], 0)
        self.assertIsNone(data["busiest_hour"])
        self.assertEqual(self.call("GET", "/api/birds/patterns", {"days": "x"})[0], 400)
        self.assertEqual(decode(self.call("GET", "/api/birds/patterns", {"days": "0"}))["days"], 1)

    def test_patterns_peak_hour_tie_prefers_earlier(self):
        self.add("Blue Jay", days_ago=1, hour=6)
        self.add("Blue Jay", days_ago=2, hour=15)
        data = decode(self.call("GET", "/api/birds/patterns", {"days": "3"}))
        self.assertEqual(data["species_stats"][0]["peak_hour"], 6)


class DatasetTests(Base):
    def seed(self):
        v = self.add("Northern Cardinal", days_ago=1, confidence=0.95, snapshot="snapshots/a.jpg")
        self.db.update_visit(v, {"verified": True, "notes": 'said "hi", ok'})
        ident = self.add("Blue Jay", days_ago=2, confidence=0.6)  # labeled by classifier, not verified
        pend = self.add(None, days_ago=0)
        emp = self.add("Blue Jay", days_ago=0)
        self.call("POST", f"/api/birds/review/{emp}/empty")
        return v, ident, pend, emp

    def test_dataset_summary(self):
        self.seed()
        data = decode(self.call("GET", "/api/birds/dataset"))
        self.assertEqual(data["total_visits"], 4)
        self.assertEqual(data["verified_count"], 1)
        self.assertEqual(data["empty_count"], 1)
        self.assertEqual(data["pending_count"], 2)  # identified-but-unverified + unlabeled
        self.assertEqual(data["labeled_count"], 3)  # verified + identified + reviewed empty
        breakdown = {r["species"]: r for r in data["species_breakdown"]}
        self.assertEqual(breakdown["Northern Cardinal"]["count"], 1)
        self.assertEqual(breakdown["Northern Cardinal"]["verified_count"], 1)
        self.assertEqual(breakdown["Blue Jay"]["count"], 1)
        self.assertEqual(breakdown["Blue Jay"]["verified_count"], 0)

    def test_export_json(self):
        v, ident, pend, emp = self.seed()
        resp = self.call("GET", "/api/birds/dataset/export", {"format": "json"})
        self.assertEqual(resp[0], 200)
        self.assertEqual(resp[1], "application/json")
        self.assertEqual(resp.headers["Content-Disposition"],
                         'attachment; filename="roost-bird-dataset.json"')
        data = decode(resp)
        ids = {x["id"] for x in data["visits"]}
        self.assertEqual(ids, {v, ident, emp})
        self.assertEqual(data["count"], 3)

    def test_export_default_is_json(self):
        self.seed()
        resp = self.call("GET", "/api/birds/dataset/export")
        self.assertEqual(resp[1], "application/json")

    def test_export_csv(self):
        v, ident, pend, emp = self.seed()
        resp = self.call("GET", "/api/birds/dataset/export", "format=csv")
        self.assertEqual(resp[0], 200)
        self.assertTrue(resp[1].startswith("text/csv"))
        self.assertEqual(resp.headers["Content-Disposition"],
                         'attachment; filename="roost-bird-dataset.csv"')
        rows = list(csv.DictReader(io.StringIO(resp[2].decode("utf-8"))))
        self.assertEqual({int(r["id"]) for r in rows}, {v, ident, emp})
        card = next(r for r in rows if int(r["id"]) == v)
        self.assertEqual(card["species"], "Northern Cardinal")
        self.assertEqual(card["verified"], "1")
        self.assertEqual(card["notes"], 'said "hi", ok')
        self.assertEqual(card["snapshot_url"], "/media/snapshots/a.jpg")
        empty_row = next(r for r in rows if int(r["id"]) == emp)
        self.assertEqual(empty_row["empty"], "1")

    def test_export_bad_format(self):
        self.assertEqual(self.call("GET", "/api/birds/dataset/export", {"format": "xml"})[0], 400)


class ModelTests(Base):
    def test_model_get_defaults_without_weights(self):
        resp = self.call("GET", "/api/birds/model")
        self.assertEqual(resp[0], 200)
        data = decode(resp)
        self.assertEqual(data["backend"], "auto")
        self.assertEqual(data["model_path"], "")
        self.assertEqual(data["endpoint_url"], "")
        self.assertEqual(data["confidence_threshold"], 0.5)
        self.assertEqual(data["auto_verify_threshold"], 0.9)
        self.assertEqual(data["active_backend"], "pending")
        self.assertIn("onnx", data["supports"])
        self.assertIn("pending", data["supports"])
        self.assertEqual(data["status"]["active"], "pending")
        self.assertFalse(data["persisted"])
        self.assertNotIn("bird_openai_api_key", data)

    def test_model_put_persists_and_applies_live(self):
        resp = self.call("PUT", "/api/birds/model", body={
            "backend": "onnx",
            "model_path": "/models/does-not-exist.onnx",
            "confidence_threshold": 0.6,
            "auto_verify_threshold": 0.95,
        })
        self.assertEqual(resp[0], 200)
        data = decode(resp)
        self.assertTrue(data["ok"])
        self.assertEqual(data["backend"], "onnx")
        self.assertEqual(data["model_path"], "/models/does-not-exist.onnx")
        self.assertEqual(data["confidence_threshold"], 0.6)
        self.assertEqual(data["auto_verify_threshold"], 0.95)
        # Missing weights never crash: it falls back to pending review.
        self.assertEqual(data["active_backend"], "pending")
        self.assertEqual(self.clf.cfg["bird_backend"], "onnx")
        self.assertEqual(self.clf.identify(JPEG)["status"], "pending")

        saved = json.loads((self.data / "birds_model.json").read_text())
        self.assertEqual(saved["backend"], "onnx")
        self.assertEqual(saved["confidence_threshold"], 0.6)

        # A fresh router (server restart) reloads the saved settings.
        cfg2 = {"data_dir": str(self.data), "bird_backend": "auto"}
        clf2 = BirdIdentifier(cfg2)
        api2 = BirdsRouter(self.db, clf2, cfg2)
        data2 = decode(api2.handle("GET", "/api/birds/model"))
        self.assertEqual(data2["backend"], "onnx")
        self.assertEqual(data2["model_path"], "/models/does-not-exist.onnx")
        self.assertEqual(data2["auto_verify_threshold"], 0.95)
        self.assertTrue(data2["persisted"])
        self.assertEqual(clf2.cfg["bird_model_path"], "/models/does-not-exist.onnx")

    def test_model_put_partial_and_endpoint(self):
        self.call("PUT", "/api/birds/model", body={"confidence_threshold": 0.4})
        resp = self.call("PUT", "/api/birds/model", body={"backend": "openai",
                                                          "endpoint_url": "http://vision.example.invalid/v1",
                                                          "endpoint_model": "vision"})
        data = decode(resp)
        self.assertEqual(data["confidence_threshold"], 0.4)
        self.assertEqual(data["endpoint_url"], "http://vision.example.invalid/v1")
        self.assertEqual(data["active_backend"], "openai")
        self.assertEqual(decode(self.call("POST", "/api/birds/model", body={"backend": "pending"}))["backend"],
                         "pending")

    def test_model_put_validation(self):
        self.assertEqual(self.call("PUT", "/api/birds/model", body={"backend": "magic"})[0], 400)
        self.assertEqual(self.call("PUT", "/api/birds/model", body={"confidence_threshold": 1.5})[0], 400)
        self.assertEqual(self.call("PUT", "/api/birds/model", body={"confidence_threshold": "high"})[0], 400)
        self.assertEqual(self.call("PUT", "/api/birds/model", body={"model_path": 5})[0], 400)
        self.assertEqual(self.call("PUT", "/api/birds/model", body={"api_key": "x"})[0], 400)
        self.assertEqual(self.call("PUT", "/api/birds/model",
                                   body={"confidence_threshold": 0.8, "auto_verify_threshold": 0.5})[0], 400)
        self.assertEqual(self.call("PUT", "/api/birds/model", body=b"{oops")[0], 400)
        self.assertFalse((self.data / "birds_model.json").exists())
        self.assertEqual(self.call("DELETE", "/api/birds/model")[0], 405)

    def test_corrupt_saved_file_is_ignored(self):
        (self.data / "birds_model.json").write_text("{not json")
        api = BirdsRouter(self.db, BirdIdentifier({}), {"data_dir": str(self.data)})
        self.assertEqual(api.handle("GET", "/api/birds/model")[0], 200)


class ExistingEndpointTests(Base):
    def test_summary_visits_species_classifier(self):
        a = self.add("Blue Jay", confidence=0.5)
        self.add(None)
        summary = decode(self.call("GET", "/api/birds/summary"))
        self.assertIn("today", summary)
        self.assertEqual(summary["classifier"]["active"], "pending")

        visits = decode(self.call("GET", "/api/birds/visits", {"limit": "1"}))
        self.assertEqual(len(visits["visits"]), 1)
        visits = decode(self.call("GET", "/api/birds/visits", {"species": "Blue Jay"}))
        self.assertEqual([v["id"] for v in visits["visits"]], [a])

        one = decode(self.call("GET", f"/api/birds/visits/{a}"))
        self.assertEqual(one["visit"]["id"], a)
        self.assertEqual(self.call("GET", "/api/birds/visits/999")[0], 404)
        self.assertEqual(self.call("GET", "/api/birds/visits/zz")[0], 400)

        patched = decode(self.call("PATCH", f"/api/birds/visits/{a}",
                                   body={"species": "Northern Cardinal", "verified": True}))
        self.assertEqual(patched["visit"]["species"], "Northern Cardinal")
        self.assertTrue(patched["visit"]["verified"])
        emptied = decode(self.call("PATCH", f"/api/birds/visits/{a}", body={"empty": True}))
        self.assertTrue(emptied["visit"]["empty"])
        self.assertEqual(emptied["visit"]["species"], "")

        species = decode(self.call("GET", "/api/birds/species"))
        self.assertIn("suggestions", species)
        clf = decode(self.call("GET", "/api/birds/classifier"))
        self.assertEqual(clf["active"], "pending")
        self.assertEqual(clf["confidence_threshold"], 0.5)

    def test_identify(self):
        resp = self.call("POST", "/api/birds/identify", body=JPEG, content_type="image/jpeg")
        self.assertEqual(resp[0], 200)
        data = decode(resp)
        self.assertTrue(data["ok"])
        self.assertEqual(data["result"]["status"], "pending")
        self.assertEqual(self.call("POST", "/api/birds/identify")[0], 400)

        boundary = "roostboundary"
        body = (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"image\"; filename=\"a.jpg\"\r\n"
            f"Content-Type: image/jpeg\r\n\r\n"
        ).encode() + JPEG + f"\r\n--{boundary}--\r\n".encode()
        resp = self.call("POST", "/api/birds/identify", body=body,
                         content_type=f"multipart/form-data; boundary={boundary}")
        self.assertEqual(resp[0], 200)


if __name__ == "__main__":
    unittest.main()
