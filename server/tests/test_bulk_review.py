#!/usr/bin/env python3
"""Confirming several visits at once, and the classifier thresholds."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_birds_full import Base, decode


class BulkConfirmTests(Base):
    def bulk(self, **body):
        return self.call("POST", "/api/birds/review/bulk-confirm", body=body)

    def test_confirms_only_that_species_at_that_confidence(self):
        sure = [self.add("Blue Jay", confidence=c) for c in (0.9, 0.97)]
        unsure = self.add("Blue Jay", confidence=0.89)
        other = self.add("House Finch", confidence=0.99)
        unknown = self.add()
        groups = decode(self.call("GET", "/api/birds/review/groups?min_confidence=0.9"))
        self.assertEqual([(g["species"], g["count"]) for g in groups["groups"]], [("Blue Jay", 2), ("House Finch", 1)])
        done = decode(self.bulk(species="Blue Jay", min_confidence=0.9, up_to_id=groups["groups"][0]["up_to_id"]))
        self.assertEqual(sorted(done["ids"]), sorted(sure))
        self.assertEqual(done["pending_count"], 3)
        self.assertEqual(self.db.get(sure[0])["status"], "verified")
        self.assertEqual(self.db.get(sure[0])["confidence"], 0.9)
        for i in (unsure, other, unknown):
            self.assertFalse(self.db.get(i)["verified"])

    def test_leaves_visits_that_arrived_later(self):
        first = self.add("Blue Jay", confidence=0.95)
        later = self.add("Blue Jay", confidence=0.95)
        self.assertEqual(decode(self.bulk(species="Blue Jay", min_confidence=0.9, up_to_id=first))["ids"], [first])
        self.assertFalse(self.db.get(later)["verified"])

    def test_undo(self):
        ids = [self.add("Blue Jay", confidence=0.95) for _ in range(3)]
        self.bulk(species="Blue Jay", min_confidence=0.9, up_to_id=ids[-1])
        self.db.update_visit(ids[0], {"empty": True})  # changed since: undo must not touch it
        back = decode(self.call("POST", "/api/birds/review/bulk-reopen", body={"ids": ids}))
        self.assertEqual((back["reopened"], back["pending_count"]), (2, 2))
        self.assertEqual(self.db.get(ids[1])["status"], "identified")
        self.assertEqual(self.db.get(ids[0])["status"], "empty")

    def test_bad_requests(self):
        for body in ({}, {"species": "Blue Jay"}, {"species": "", "min_confidence": 0.9, "up_to_id": 1},
                     {"species": "Blue Jay", "min_confidence": 2, "up_to_id": 1},
                     {"species": "Blue Jay", "min_confidence": 0.9, "up_to_id": "1"}):
            self.assertEqual(self.bulk(**body)[0], 400, body)
        for ids in (None, [], ["1"], [True]):
            self.assertEqual(self.call("POST", "/api/birds/review/bulk-reopen", body={"ids": ids})[0], 400, ids)
        self.assertEqual(self.call("GET", "/api/birds/review/bulk-confirm")[0], 405)


class ThresholdTests(Base):
    def result(self, confidence):
        ranked = [{"species": "Blue Jay", "confidence": confidence}]
        return {"species": "Blue Jay", "confidence": confidence, "detections": ranked, "status": "identified", "backend": "onnx"}

    def save(self, **body):
        self.assertEqual(self.call("PUT", "/api/birds/model", body=body)[0], 200)

    def test_weak_guess_becomes_a_suggestion(self):
        self.save(confidence_threshold=0.6)
        visit = self.add()
        r = self.api.apply_thresholds(self.result(0.4))
        self.db.set_identification(visit, **{k: r[k] for k in ("species", "confidence", "detections", "status", "backend")})
        queued = decode(self.call("GET", "/api/birds/review"))["visits"][0]
        self.assertIsNone(queued["species"])
        self.assertEqual(queued["suggested"][0]["species"], "Blue Jay")

    def test_auto_verify_is_off_until_enabled(self):
        self.assertFalse(decode(self.call("GET", "/api/birds/model"))["auto_verify_enabled"])
        self.assertEqual(self.api.apply_thresholds(self.result(0.99))["status"], "identified")
        self.save(auto_verify_enabled=True, auto_verify_threshold=0.95)
        self.assertEqual(self.api.apply_thresholds(self.result(0.94))["status"], "identified")
        r = self.api.apply_thresholds(self.result(0.95))
        visit = self.add()
        self.db.set_identification(visit, **{k: r[k] for k in ("species", "confidence", "detections", "status", "backend")})
        self.assertTrue(self.db.get(visit)["verified"])
        self.assertEqual(self.call("PUT", "/api/birds/model", body={"auto_verify_enabled": "yes"})[0], 400)

    def test_result_without_a_confidence_is_left_alone(self):
        self.save(auto_verify_enabled=True)
        r = self.result(None)
        self.assertEqual(self.api.apply_thresholds(r), r)


del Base  # imported for its helpers; it has no tests of its own

if __name__ == "__main__":
    unittest.main()
