"""Exact R16a branch arithmetic and C16 rows used by Ground Replacements."""

from fractions import Fraction
import unittest

from rules.replacements import BRANCHES, chart_cost, combat_credit, rebuild_cost


class ReplacementRulesTests(unittest.TestCase):
    def test_s02_special_ground_rebuild_prices(self):
        self.assertEqual(chart_cost({"unit_type": "Art HQ"}, "front", 0),
                         dict(zip(BRANCHES, map(Fraction, ("0", "1/2", "1/2", "0")))))
        self.assertEqual(chart_cost({"unit_type": "Transport"}, "front", 2),
                         dict(zip(BRANCHES, map(Fraction, ("0", "2", "0", "0")))))

    def test_standard_fraction_optional_and_excluded_credit(self):
        basis = dict(zip(BRANCHES, ("5/2", "1/2", "1", "0")))
        self.assertEqual(combat_credit(basis, "standard", "4", "1/2", "review_required"),
                         dict(zip(BRANCHES, map(Fraction, ("5/16", "1/16", "1/8", "0")))))
        self.assertEqual(combat_credit(basis, "standard", "8", "1", "review_required")["infantry"],
                         Fraction(5, 16))
        self.assertEqual(combat_credit(basis, "quarter", "4", "1", "attacker_advanced"),
                         dict(zip(BRANCHES, map(Fraction, ("1/4", "0", "0", "0")))))
        self.assertEqual(sum(combat_credit(basis, "excluded", "3", "1", "annihilated").values()), 0)
        self.assertEqual(combat_credit(basis, "direct", "3", "1", "retreat_stacking")["armour"], Fraction(1, 2))
        with self.assertRaisesRegex(ValueError, "combat|casualty"):
            combat_credit(basis, "standard", "3", "1", "attacker_advanced")

    def test_reviewed_chart_rows_and_heavy_armour_limits(self):
        division = {
            "nationality": "Soviet Union", "unit_size": "Division", "unit_type": "Infantry",
            "faces": {"front": {"descriptors": ["Semi Motorized"]}},
            "ground": {"front": {"combat_strength": "10"}},
        }
        self.assertEqual(chart_cost(division, "front", 4)["armour"], 1)
        self.assertEqual(chart_cost({**division, "nationality": "Germany"}, "front", 4)["armour"], Fraction(1, 2))
        price = dict(zip(BRANCHES, ("1", "2", "1", "0")))
        self.assertEqual(rebuild_cost(price, "dead_to_reduced", "1/4", "panzer16", "germany"),
                         dict(zip(BRANCHES, map(Fraction, ("1/2", "3/4", "1/2", "1/4")))))
        for nation, kind, heavy in (("germany", "panzer16", "1/2"), ("germany", "none", "1/4"),
                                    ("soviet union", "battalion", "1/4")):
            with self.subTest(nation=nation, kind=kind):
                with self.assertRaisesRegex(ValueError, "Heavy Armour"):
                    rebuild_cost(price, "dead_to_full", heavy, kind, nation)
