"""Several birds in one recording: who counts as another bird, and how such visits are counted, found and corrected."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_empties import EmptiesBase, decode  # noqa: E402 (also finds the server's modules)
from bird_look import Looker  # noqa: E402

LEFT, RIGHT, MIDDLE = (0, 200, 200, 400), (600, 200, 800, 400), (150, 200, 420, 400)
CARDINAL, SPARROW, HARRIS = "Northern Cardinal", "White-crowned Sparrow", "Harris's Sparrow"


class TestCompany(unittest.TestCase):
    def test_two_kinds_side_by_side(self):
        votes = [(3, LEFT, CARDINAL, 0.95), (3, RIGHT, SPARROW, 0.9), (4, LEFT, CARDINAL, 0.9), (4, RIGHT, SPARROW, 0.8)]
        self.assertEqual(Looker.company(CARDINAL, votes), (1, [{"species": SPARROW, "confidence": 0.9, "count": 1}]))

    def test_two_of_a_kind(self):
        votes = [(i, box, CARDINAL, 0.8) for i in (3, 4) for box in (LEFT, RIGHT)]
        self.assertEqual(Looker.company(CARDINAL, votes), (2, []))
        self.assertEqual(Looker.company(CARDINAL, votes[:2])[0], 1)  # once is not enough, unless it is very clear
        self.assertEqual(Looker.company(CARDINAL, [(3, LEFT, CARDINAL, 0.9), (3, RIGHT, CARDINAL, 0.9)])[0], 2)

    def test_one_bird_that_looks_like_two_kinds(self):
        votes = [(1, LEFT, SPARROW, 0.9), (2, LEFT, HARRIS, 0.9), (3, LEFT, HARRIS, 0.9), (4, MIDDLE, HARRIS, 0.9), (5, LEFT, SPARROW, 0.9)]
        self.assertEqual(Looker.company(SPARROW, votes), (1, []))

    def test_two_names_for_one_bird_next_to_another(self):
        votes = [(i, LEFT, CARDINAL, 0.99) for i in (3, 4, 5)] + [(3, RIGHT, SPARROW, 0.9), (4, RIGHT, "Wild Turkey", 0.88), (5, RIGHT, SPARROW, 0.8)]
        self.assertEqual([o["species"] for o in Looker.company(CARDINAL, votes)[1]], [SPARROW])

    def test_a_surprise_needs_more(self):
        votes = [(i, LEFT, CARDINAL, 0.99) for i in (3, 4, 5, 6)] + [(i, RIGHT, "Northern Flicker", 0.92) for i in (3, 4, 5)]
        here = {CARDINAL, SPARROW}
        self.assertEqual(Looker.company(CARDINAL, votes, here)[1], [])
        self.assertEqual(len(Looker.company(CARDINAL, votes + [(6, RIGHT, "Northern Flicker", 0.92)], here)[1]), 1)
        self.assertEqual(len(Looker.company(CARDINAL, votes, here | {"Northern Flicker"})[1]), 1)

    def test_one_after_the_other(self):
        votes = [(1, LEFT, CARDINAL, 0.9), (2, LEFT, CARDINAL, 0.9), (6, LEFT, SPARROW, 0.9), (7, LEFT, SPARROW, 0.8), (8, LEFT, SPARROW, 0.8)]
        self.assertEqual([o["species"] for o in Looker.company(CARDINAL, votes)[1]], [SPARROW])
        self.assertEqual(Looker.company(CARDINAL, votes[:4])[1], [])  # too little to go by


class TestVisits(EmptiesBase):
    def get(self, path, **q):
        return decode(self.call("GET", path, {k: [v] for k, v in q.items()}))

    def both(self):
        v = self.visit(1, species=CARDINAL, guess=0.9)
        self.db.set_identification(v, species=CARDINAL, confidence=0.9, detections=[], status="identified", backend="roost",
                                   count=2, also=[{"species": SPARROW, "confidence": 0.8, "count": 1}, {"species": CARDINAL}])
        return v

    def test_counted_and_found_under_both(self):
        v = self.both()
        self.visit(2, species=CARDINAL, guess=0.9)
        seen = self.db.get(v)
        self.assertEqual((seen["count"], [b["species"] for b in seen["also"]]), (2, [SPARROW]))
        self.assertEqual([x["id"] for x in self.get("/api/birds/gallery", species=SPARROW)["visits"]], [v])
        self.assertEqual(self.get("/api/birds/gallery", species=CARDINAL)["total"], 2)
        self.assertEqual({s["species"]: s["count"] for s in self.db.summary()["today"]["species"]}, {CARDINAL: 2, SPARROW: 1})
        self.assertEqual({s["species"]: s["count"] for s in self.get("/api/birds/patterns")["species_stats"]}, {CARDINAL: 2, SPARROW: 1})
        self.assertEqual(self.get("/api/birds/patterns")["totals"]["visits"], 2)

    def test_corrected(self):
        v = self.both()
        got = decode(self.call("POST", f"/api/birds/review/{v}/confirm", body={"also": ["Blue Jay", SPARROW, "Blue Jay", " "], "count": 1}))["visit"]
        self.assertEqual((got["count"], [b["species"] for b in got["also"]]), (1, ["Blue Jay", SPARROW]))
        got = decode(self.call("POST", f"/api/birds/review/{v}/confirm", body={"species": "Blue Jay"}))["visit"]
        self.assertEqual([b["species"] for b in got["also"]], [SPARROW])  # not twice
        self.call("POST", f"/api/birds/review/{v}/empty", body={})
        self.assertEqual((self.db.get(v)["also"], self.db.summary()["today"]["species"]), ([], []))

    def test_older_visits_get_a_look(self):
        v = self.visit(1, species=CARDINAL, guess=0.9)
        self.e.stopping.wait = lambda t: False
        self.e.company = lambda i: self.db.set_company(i, 1, [{"species": SPARROW, "confidence": 0.8, "count": 1}])
        self.e.look_for_company()
        self.assertEqual([b["species"] for b in self.db.get(v)["also"]], [SPARROW])
        self.e.company = lambda i: self.fail("only once")
        self.e.look_for_company()


if __name__ == "__main__":
    unittest.main()
