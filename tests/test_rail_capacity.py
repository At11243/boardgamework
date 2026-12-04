"""Exact military rail load and continuous-route accounting."""

from fractions import Fraction
import unittest

from rules.rail_capacity import CAPACITY_EVENT, CapacityLedger, capacity_load, extend_journey


class RailCapacityTests(unittest.TestCase):
    def test_g04_yard_damage_penalizes_only_traced_network_below_half(self):
        window = [1, 0, "movement_ground_and_air"]
        ruling = {"kind": CAPACITY_EVENT, "payload": {"window": window, "network": "reviewed:yard",
                  "gauge": "broad", "side": "allied", "limit": "4", "sites": []}}
        strike = {"kind": "infrastructure_strike", "payload": {"target_kind": "yard", "window": window,
                  "site": ["Map 5", "HP-A", 10, 44], "yard_network": "reviewed:yard", "yard_hits": 2}}
        at_half = CapacityLedger([ruling, strike])
        self.assertEqual(at_half.supply_cev_factor(["reviewed:yard"], window), 1)
        damage = {**strike, "payload": {**strike["payload"], "yard_hits": 3}}
        damaged = CapacityLedger([ruling, damage])
        self.assertEqual(damaged.supply_cev_factor(["reviewed:yard"], window), Fraction(9, 10))
        self.assertEqual(damaged.supply_cev_factor(["ussr_on_map"], window), 1)

    def test_exact_load_multipliers(self):
        points = Fraction(1, 2)
        self.assertEqual(capacity_load(points), Fraction(1, 2))
        self.assertEqual(capacity_load(points, cavalry=True), 1)
        self.assertEqual(capacity_load(points, semi_motorised=True, motorised=True), 1)
        self.assertEqual(capacity_load(points, motorised=True), Fraction(3, 2))
        self.assertEqual(capacity_load(points, exempt=True, motorised=True), 0)

    def test_origin_transit_and_destination_remain_distinct_on_one_train(self):
        self.assertEqual(extend_journey([], ["a", "b", "c"]), (["a", "b", "c"], ["a", "b"]))
        self.assertEqual(extend_journey(["a", "b"], ["b", "b"]), (["a", "b"], []))
        self.assertEqual(extend_journey(["a", "b"], ["b", "a"]), (["a", "b", "a"], ["b"]))
        self.assertEqual(extend_journey([], ["b", "b"]), (["b"], ["b"]))
