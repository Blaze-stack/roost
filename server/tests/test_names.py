"""One bird, one spelling."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_camera import Base  # noqa: E402 (also finds the server's modules)

import names  # noqa: E402


class TestNames(Base):
    def test_proper(self):
        for typed, meant in (("black capped chickadee", "Black-capped Chickadee"), (" BLUE  jay", "Blue Jay"), ("coopers hawk", "Cooper's Hawk"), ("Cooper’s Hawk", "Cooper's Hawk"), ("squirrel", "Squirrel"), ("Harris sparrow", "Harris's Sparrow"), ("harris's sparrow", "Harris's Sparrow"),
                             ("My Parrot Bob", "My Parrot Bob"), ("", "")):
            self.assertEqual(names.proper(typed), meant)

    def test_labels_are_spelled_properly(self):
        v = self.state.db.create_visit(camera="birdfeeder", ts=1.7e9)
        status, got = self.admin(f"/api/birds/review/{v['id']}/confirm", {"species": "northern cardinal", "also": ["dark eyed junco", "Dark-eyed Junco", "northern cardinal"]})[:2]
        self.assertEqual((status, got["visit"]["species"], [b["species"] for b in got["visit"]["also"]]), (200, "Northern Cardinal", ["Dark-eyed Junco"]))
        with self.state.db.lock, self.state.db._connect() as conn:  # from before
            conn.execute("UPDATE visits SET species = 'Harris sparrow', also = '[{\"species\": \"blue jay\", \"confidence\": null, \"count\": 2}]'")
            self.state.db._spell(conn)
        self.assertEqual([(s["species"], s["most"]) for s in sorted(self.state.db.life_list(), key=lambda s: s["species"])], [("Blue Jay", 2), ("Harris's Sparrow", 1)])
        known = self.admin("/api/birds/species")[1]["known"]
        self.assertIn("Bald Eagle", known)
        self.assertGreater(len(known), 900)
        self.assertEqual(len(known), len({names.fold(n) for n in known}))


if __name__ == "__main__":
    unittest.main()
