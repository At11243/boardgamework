import unittest

from rules.zoi import (
    evaluate_zoi_movement_cost,
    modify_zoi_across_hexside,
    resolve_contested_zoi,
    supply_zoi_permission,
    unit_projected_zoi,
)


class ZOIRulesTests(unittest.TestCase):
    def test_contest_and_distinct_supply_negation_requirements(self):
        self.assertEqual(resolve_contested_zoi("Full", "Full"), ("Reduced", True))
        self.assertEqual(resolve_contested_zoi("Full", "Reduced"), ("None", False))
        self.assertEqual(resolve_contested_zoi("Reduced", "Full"), ("Full", False))
        self.assertEqual(resolve_contested_zoi("Unknown", "Full"), ("Unknown", False))
        self.assertEqual(supply_zoi_permission("Full", False, 3, overland=True), "blocked")
        self.assertEqual(supply_zoi_permission("Full", False, 4, overland=True), "allowed")
        self.assertEqual(supply_zoi_permission("Reduced", True, 0, overland=True), "allowed")
        self.assertEqual(supply_zoi_permission("Reduced", False, 0, overland=True, reduced_exception=True), "allowed")
        self.assertEqual(supply_zoi_permission("Reduced", True, 0), "blocked")
        self.assertEqual(supply_zoi_permission("Reduced", False, 1), "allowed")
        self.assertEqual(supply_zoi_permission("Full", False, None), "pending")

    def test_unit_projected_zoi_matrix(self):
        div = {"unit_size_symbol": "XX", "is_support_unit": False}
        bde = {"unit_size_symbol": "X", "is_support_unit": False}
        reg = {"unit_size_symbol": "III", "is_support_unit": False}
        hq = {"unit_size_symbol": "XX", "is_support_unit": True}

        # Non-mountain, General zone
        self.assertEqual(unit_projected_zoi(div), "Full")
        self.assertEqual(unit_projected_zoi(bde), "Reduced")
        self.assertEqual(unit_projected_zoi(reg), "None")
        self.assertEqual(unit_projected_zoi(hq), "None")  # Support units never exert ZOI

        # Mountain terrain upgrades Regiment to Reduced
        self.assertEqual(unit_projected_zoi(reg, is_mountain_hex=True), "Reduced")

        # Arctic/Sub-Arctic upgrades Brigade to Full, Regiment to Reduced
        self.assertEqual(unit_projected_zoi(bde, is_arctic_zone=True), "Full")
        self.assertEqual(unit_projected_zoi(reg, is_arctic_zone=True), "Reduced")

        # Out of supply lowers ZOI by one level
        self.assertEqual(unit_projected_zoi(div, supply_status="E1"), "Reduced")
        self.assertEqual(unit_projected_zoi(bde, supply_status="U1"), "None")

    def test_major_river_zoi_degradation(self):
        self.assertEqual(modify_zoi_across_hexside("Full", hexside_waterway="Major River"), "Reduced")
        self.assertEqual(modify_zoi_across_hexside("Reduced", hexside_waterway="Major River"), "None")
        self.assertEqual(modify_zoi_across_hexside("Full", hexside_waterway="Minor River"), "Full")

    def test_zoi_movement_costs(self):
        # Regular: leave Full = +4, leave Reduced = +3; EZOI to EZOI Full = +5, Reduced = +3
        self.assertEqual(evaluate_zoi_movement_cost("leave_ezoi", "Full")["value"], 4)
        self.assertEqual(evaluate_zoi_movement_cost("leave_ezoi", "Reduced")["value"], 3)
        self.assertEqual(evaluate_zoi_movement_cost("ezoi_to_ezoi", "Full")["value"], 5)
        self.assertEqual(evaluate_zoi_movement_cost("ezoi_to_ezoi", "Reduced")["value"], 3)

        # Special Forces (Commandos/Partisans) pay reduced costs
        self.assertEqual(evaluate_zoi_movement_cost("leave_ezoi", "Full", is_special_forces=True)["value"], 2)
        self.assertEqual(evaluate_zoi_movement_cost("ezoi_to_ezoi", "Full", is_special_forces=True)["value"], 3)

        # None EZOI has 0 cost
        self.assertEqual(evaluate_zoi_movement_cost("leave_ezoi", "None")["value"], 0)


if __name__ == "__main__":
    unittest.main()
