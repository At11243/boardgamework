"""Rule calculations and ferry damage timing independent of Qt."""

import unittest
from fractions import Fraction

from rules.water_transport import WaterLedger, ferry_load, river_mp


class WaterTransportRulesTests(unittest.TestCase):
    def test_exact_cargo_and_hexside_costs(self):
        self.assertEqual(ferry_load({"lp_thirds": 4, "gsp": "1/2"}), Fraction(57, 8))
        self.assertEqual(river_mp(20, 6), 1)
        self.assertEqual(river_mp(21, 6), 2)

    def test_river_damage_reduces_capacity_and_last_hit_needs_paid_repair(self):
        service = {"service": "river", "kind": "river_general", "group": "reach", "theatre": "east",
                   "side": "axis", "ends": [("a",), ("b",)], "path": [(("a",), ("b",))]}
        ledger = WaterLedger()
        ledger.register(service)
        hit = {"service": "river", "side": "allied", "window": [4, 1, "movement_naval_segments"],
               "action": "hit", "nms": 1, "hits": 1}
        ledger.record_damage(hit)
        with self.assertRaisesRegex(ValueError, "one hit"):
            ledger.record_damage(hit)
        ledger.record_damage({**hit, "nms": 2})
        self.assertEqual(ledger.allowance(service, {"window": [4], "side": "axis"})[1], 2)
        ledger.starts["axis"] = 6
        self.assertEqual(ledger.hits(service), 1)
        ledger.record_damage({**hit, "side": "axis", "window": [6, 0, "initial_administration"], "action": "repair_last"})
        self.assertEqual(ledger.hits(service), 0)

    def test_sunk_rail_ferries_keep_their_recovery_delays(self):
        for kind, delay in (("river_rail", 6), ("open_rail", 12)):
            with self.subTest(kind=kind):
                service = {"service": kind, "kind": kind, "group": "rail", "theatre": "east",
                           "side": "axis", "ends": [("a",), ("b",)], "path": [("a",), ("b",)]}
                ledger = WaterLedger()
                ledger.register(service)
                hit = {"service": kind, "side": "allied", "window": [4, 1, "movement_naval_segments"],
                       "action": "hit", "nms": 1, "hits": 3}
                ledger.record_damage(hit)
                if kind == "open_rail":
                    ledger.record_damage({**hit, "side": "axis", "action": "order_replacement"})
                recovery = {**hit, "side": "axis", "action": "restore_service"}
                with self.assertRaisesRegex(ValueError, "Game Turns"):
                    ledger.record_damage({**recovery, "window": [4 + delay - 1, 0, "initial_administration"]})
                ledger.record_damage({**recovery, "window": [4 + delay, 0, "initial_administration"]})
                self.assertEqual(ledger.hits(service), 0)
