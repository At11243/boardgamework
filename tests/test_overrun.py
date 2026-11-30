import unittest
from fractions import Fraction

from rules.overrun import overrun_loss, overrun_odds, overrun_roll_type, overrun_surcharge


class OverrunRulesTests(unittest.TestCase):
    def test_automatic_and_chart_entry_boundaries(self):
        self.assertEqual(overrun_odds(2, 0), 15)
        self.assertEqual(overrun_odds(2, 0, operational=True), 12)
        self.assertIsNone(overrun_roll_type(12, weak_defence=True))
        self.assertEqual(overrun_roll_type(11, weak_defence=True), "percentile")
        self.assertEqual(overrun_surcharge(10), 6)
        self.assertEqual(overrun_surcharge(Fraction(21, 2)), 4)
        self.assertEqual(overrun_surcharge(15, special=True), 0)

    def test_loss_thresholds_and_rounding_follow_rule_7e(self):
        for odds, threshold, required, annihilation in (
            (15, 97, 0, False), (12, 90, 0, False), (10, 87, 2, False), (7, 80, 2, True),
            (5, 70, 3, True), (4, 60, 3, True), (3, 45, 5, True), (2, 15, 9, True),
        ):
            with self.subTest(odds=odds):
                just_below = {"roll_type": "percentile", "value": threshold - 1}
                at_threshold = {"roll_type": "percentile", "value": threshold}
                self.assertEqual(overrun_loss(odds, 12, just_below), (0, annihilation))
                self.assertEqual(overrun_loss(odds, 12, at_threshold), (required, annihilation))
        self.assertEqual(overrun_loss(1, 6, {"roll_type": "2D10", "value": 12}), (6, True))
        self.assertEqual(overrun_loss(20, 6), (0, False))

