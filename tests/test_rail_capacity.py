"""Exact military rail load and continuous-route accounting."""

from fractions import Fraction
import unittest

from rules.rail_capacity import capacity_load, extend_journey


class RailCapacityTests(unittest.TestCase):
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
