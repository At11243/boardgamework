from fractions import Fraction
import unittest

from rules import (
    PLAYER_TURN_SUBSTEPS,
    advance_turn_state,
    ceil_whole,
    current_substep,
    default_rules_profile,
    default_turn_state,
    evaluate_hex_stacking,
    floor_whole,
    non_phasing_side,
    parse_printed_combat_rating,
    phasing_side,
    pursuit_movement_allowance,
    to_fraction,
    turn_label,
    unit_stacking_points,
    validate_rules_profile,
    check_turn_advance_legality,
    PHASE_END_STACKING_SUBSTEPS,
)


class FoundationsAndTurnSequenceTests(unittest.TestCase):
    def test_exact_fractions_and_counter_symbols(self):
        self.assertEqual(to_fraction("*"), Fraction(1, 2))
        self.assertEqual(to_fraction("#"), Fraction(1, 4))
        self.assertEqual(to_fraction("1*"), Fraction(3, 2))
        self.assertEqual(parse_printed_combat_rating("(1)"), Fraction(1, 2))
        self.assertEqual(parse_printed_combat_rating("(1)", vs_partisan_or_special_forces=True), Fraction(1))
        self.assertEqual(parse_printed_combat_rating("(0)"), Fraction(0))
        self.assertEqual(parse_printed_combat_rating("(0)", vs_partisan_or_special_forces=True), Fraction(1, 2))
        self.assertEqual(floor_whole("1*"), 1)
        self.assertEqual(ceil_whole("1.8"), 2)

    def test_rules_profile_validation(self):
        profile = default_rules_profile()
        self.assertEqual(validate_rules_profile(profile), profile)
        bad = default_rules_profile()
        bad["options"]["fog_of_war"] = "invalid_mode"
        with self.assertRaises(ValueError):
            validate_rules_profile(bad)

    def test_two_player_turns_complete_one_game_turn_and_weather_runs_once(self):
        state = default_turn_state(year=1941, month=6, half="II")
        self.assertEqual(turn_label(state), "June II 1941 (GT 1)")
        self.assertTrue(state["at_game_turn_start"])
        self.assertEqual(current_substep(state)["phase"], "Game Turn Start")

        # Step past Game Turn Start (Weather & Initiative) into Axis Player Turn 1
        state = advance_turn_state(state)
        self.assertFalse(state["at_game_turn_start"])
        self.assertTrue(state["weather_determined"])
        self.assertEqual(phasing_side(state), "axis")
        self.assertEqual(non_phasing_side(state), "allied")

        # Verify pre-movement airbase attacks come before ground movement (SRC-04)
        ids = [s["substep_id"] for s in PLAYER_TURN_SUBSTEPS]
        self.assertLess(ids.index("movement_pre_airbase_attacks"), ids.index("movement_ground_and_air"))
        self.assertLess(ids.index("combat_declare_all_attacks"), ids.index("combat_resolution"))

        # Advance through all substeps of Axis Player Turn 1
        for _ in range(len(PLAYER_TURN_SUBSTEPS)):
            state = advance_turn_state(state)

        # Now in Allied Player Turn 2 of the SAME Game Turn (no second weather roll!)
        self.assertEqual(state["game_turn"], 1)
        self.assertFalse(state["at_game_turn_start"])
        self.assertEqual(phasing_side(state), "allied")
        self.assertEqual(state["substep_index"], 0)

        # Advance through all substeps of Allied Player Turn 2 -> rolls over to July I 1941 (GT 2)
        for _ in range(len(PLAYER_TURN_SUBSTEPS)):
            state = advance_turn_state(state)
        self.assertEqual(state["game_turn"], 2)
        self.assertTrue(state["at_game_turn_start"])
        self.assertEqual(turn_label(state), "July I 1941 (GT 2)")

    def test_pursuit_allowances_and_rounding_down(self):
        # R16a 7.C.2.b.ii example: Infantry with MA 6 in General Supply -> 1/4 of 6 = 1.5 -> floors to 1 MP
        res = pursuit_movement_allowance("6", "General", is_cavalry_or_motorised=False)
        self.assertEqual(res["status"], "allowed")
        self.assertEqual(res["value"]["movement_points"], 1)
        self.assertEqual(res["value"]["exact_before_floor"], "1.5")

        # Special Semi-Mot Armour/Mech in supply -> 1 hex only
        spec = pursuit_movement_allowance("12", "Offensive", is_special_semi_mot_arm_mech=True)
        self.assertTrue(spec["value"]["one_hex_only"])
        self.assertFalse(spec["value"]["can_overrun"])

        # E2 / U1 -> prohibited
        out = pursuit_movement_allowance("16", "E2", is_cavalry_or_motorised=True)
        self.assertEqual(out["status"], "prohibited")

    def test_stacking_points_and_hex_limits(self):
        div = {
            "review_status": "Verified", "counter_category": "Ground unit",
            "unit_type": "Infantry", "unit_size": "Division",
            "faces": {"front": {"status": "Full strength", "printed_size_status": "XX"},
                      "back": {"status": "Reduced", "printed_size_status": "Reduced"}},
        }
        art_reg = {
            "review_status": "Verified", "counter_category": "Ground unit",
            "unit_type": "Artillery", "unit_size": "Regiment",
            "faces": {"front": {"status": "Full strength", "printed_size_status": "[III]"}},
        }
        self.assertEqual(unit_stacking_points(div, active_face="front")["value"]["sp"], "4")
        self.assertEqual(unit_stacking_points(div, active_face="back")["value"]["sp"], "2")

        mtn_hex = {"review_status": "Verified", "terrain": ["Mountain"]}
        # 2 divisions (8 SP) + 4 artillery regiments (4 SP) = 12 SP total in Mountain (limit 11 + 4 = 15) -> Allowed
        units = [{"definition": div, "active_face": "front"} for _ in range(2)] + [
            {"definition": art_reg, "active_face": "front"} for _ in range(4)
        ]
        self.assertEqual(evaluate_hex_stacking(mtn_hex, units)["status"], "allowed")

        # Add a 3rd division -> 12 SP normal > 11 SP Mountain normal limit -> Prohibited
        units.append({"definition": div, "active_face": "front"})
        self.assertEqual(evaluate_hex_stacking(mtn_hex, units)["status"], "prohibited")

    def test_phase_end_stacking_hard_gate(self):
        state = default_turn_state()
        # Game Turn Start is not a phase-end stacking checkpoint
        self.assertEqual(
            check_turn_advance_legality(state, overstacked_refs=["FB-PH:1435"])["status"],
            "allowed",
        )
        self.assertEqual(
            check_turn_advance_legality(state, require_weather=True)["status"],
            "prohibited",
        )
        # Step to Movement Phase end ("movement_ground_and_air")
        while current_substep(state)["substep_id"] != "movement_ground_and_air":
            state = advance_turn_state(state)
        blocked = check_turn_advance_legality(state, overstacked_refs=["FB-PH:1435"])
        self.assertEqual(blocked["status"], "prohibited")
        self.assertIn("FB-PH:1435", blocked["explanation"])
        self.assertEqual(check_turn_advance_legality(state, overstacked_refs=[])["status"], "allowed")

if __name__ == "__main__":
    unittest.main()