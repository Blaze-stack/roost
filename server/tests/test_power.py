"""The battery planner: level from the voltage, days left, and recording less often when it is low."""
import json
import math
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_camera import Base  # noqa: E402 (also finds the server's modules)
import power  # noqa: E402

DAY = 86400


class TestPower(Base):
    def setUp(self):
        super().setUp()
        self.pair()
        self.unit, self.p, self.now = self.state.unit, self.state.power, time.time()

    def run_for(self, days, mv):
        """mv: what the battery has, for a time in days before now."""
        with self.state.db.lock, self.state.db._connect() as conn:
            conn.execute("DELETE FROM power")
            n = int(days * 96)
            conn.executemany("INSERT INTO power VALUES (?, ?, ?, 1, NULL, NULL)", [(self.now - DAY * days * (n - i) / n, self.unit.key, int(mv(days * (n - i) / n))) for i in range(n + 1)])

    def test_level(self):
        self.assertEqual([round(power.level(mv - power.SAG)) for mv in (2900, 3000, 3600, 3650, 4200, 4300)], [0, 0, 22, 32, 100, 100])
        steps = [power.level(mv) for mv in range(3000, 4201, 10)]
        self.assertEqual(steps, sorted(steps))

    def test_a_steady_loss_under_a_changing_sun(self):
        sun = lambda ago: 60 * math.sin(2 * math.pi * ago)
        self.run_for(6, lambda ago: 3700 + 20 * ago + sun(ago))
        got = self.p.outlook(self.unit, self.now)
        self.assertFalse(got["early"])
        self.assertAlmostEqual(got["per_day"], -4.0, delta=1.0)
        self.assertAlmostEqual(got["days_left"], got["level"] / -got["per_day"], delta=0.5)
        self.run_for(6, lambda ago: 3800 + sun(ago))
        self.assertEqual(self.p.outlook(self.unit, self.now)["text"], "Holding steady.")
        self.run_for(6, lambda ago: 3900 - 20 * ago)
        self.assertIn("Gaining", self.p.outlook(self.unit, self.now)["text"])

    def test_the_first_hours(self):
        self.assertIsNone(self.p.outlook(self.unit)["level"])
        self.run_for(0.05, lambda ago: 3700)
        self.assertIsNone(self.p.outlook(self.unit, self.now)["per_day"])
        self.run_for(0.5, lambda ago: 3700 + 40 * ago)
        got = self.p.outlook(self.unit, self.now)
        self.assertTrue(got["early"])
        self.assertLess(got["per_day"], -5)

    def test_saves_power_when_low(self):
        said = lambda mv, n=3: [self.p.note(self.unit, {"millivolts": mv}, self.now - 3000 + 1000 * i + self.shift) for i in range(n)]
        self.shift = 0
        self.unit.settings["pir"]["pirCooldown"] = "60s"
        said(3800)
        self.assertNotIn("coolDownSec", self.state.camera.saved.get("wanted", {}))
        self.shift = 4000
        said(3500)
        self.assertEqual((self.state.camera.saved["wanted"]["coolDownSec"], self.p.pause(self.unit)), (300, 300))
        self.shift = 8000
        said(3565)  # a little better is not enough to go back
        self.assertEqual(self.p.pause(self.unit), 300)
        self.shift = 12000
        said(3750)
        self.assertEqual((self.state.camera.saved["wanted"]["coolDownSec"], self.p.pause(self.unit)), (60, 60))
        self.assertEqual([e["on"] for e in self.state.events if e["event"] == "battery_plan"], [True, False])
        self.unit.settings["power"]["planOn"] = False
        self.shift = 16000
        said(3500)
        self.assertEqual(self.p.pause(self.unit), 60)

    def test_api(self):
        self.state.camera_called(self.state.camera.called({"agent": "3.6", "millivolts": 3750, "charging": True, "charge_mv": 5100, "rssi": -61}, False))
        got = self.admin("/api/power")[1]
        self.assertEqual((got["level"], got["charging"], got["in_mv"], got["saving"]), (59, True, 5100, False))
        self.assertEqual((got["sun"], got["sun_hours"]), ("charging", 0.0))
        status = self.admin("/api/status")[1]["status"]
        self.assertEqual((status["rssi"], status["solar"], status["solar_state"], status["solar_voltage"]), (-61, True, "charging", 5.1))
        self.assertEqual([power.sun(mv, True) for mv in (0, 900, 3000, 4489)] + [power.sun(4489, False)], ["dark", "dark", "weak", "charging", "ready"])
        ha = self.admin("/api/ha/state")
        self.assertEqual(ha[0], 200)
        self.assertIn("5.1", json.dumps(ha[1]))


if __name__ == "__main__":
    unittest.main()
