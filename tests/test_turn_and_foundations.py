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
from rules.turn_sequence import (
    apply_initiative_check, declare_ground_attack, initiative_rule,
    pending_ground_attacks, record_ground_combat_complete,
)
from rules.combat_odds import (
    concentric_attack_modifier,
    decisive_loss_side,
    exchange_loss,
    ground_combat_losses,
    ground_combat_odds,
    ground_combat_row,
    supply_adjusted_attack_strength,
)
from rules.combat_modifiers import terrain_combat_factor, hexside_combat_factors


class FoundationsAndTurnSequenceTests(unittest.TestCase):
    def test_exchange_ties_distinguish_ex_from_hx_and_use_actual_loss(self):
        self.assertEqual(decisive_loss_side("EX", 4, 4), "both")
        self.assertEqual(decisive_loss_side("HX", 4, 4), "defender")
        self.assertEqual(decisive_loss_side("EX", 2, 4), "attacker")
        self.assertEqual(decisive_loss_side("HX", 6, 4), "defender")
        self.assertEqual(exchange_loss("EX", 2), 2)
        self.assertEqual(exchange_loss("HX", 2), 1)
        self.assertEqual(exchange_loss("HX", Fraction(3, 2)), Fraction(1, 2))

    def test_common_combat_terrain_and_hexside_factors_match_tec(self):
        self.assertEqual(terrain_combat_factor("Woods", "G", "Cavalry"), Fraction(5, 4))
        self.assertEqual(terrain_combat_factor("Steppe", "G", "Motorised"), Fraction(3, 2))
        self.assertEqual(terrain_combat_factor("Wooded Hills", "P", "Others"), Fraction(1, 2))
        self.assertIsNone(terrain_combat_factor("Unsupported terrain", "G", "Others"))
        river = {key: "Absent" for key in ("escarpment", "coastal_cliff", "fortification", "high_mountain")}
        river["waterway"] = "Major River"
        self.assertEqual(hexside_combat_factors(river, "P", "C", "Cavalry"), (Fraction(1, 10), -2))
        self.assertEqual(hexside_combat_factors(river, "S", "F", "Cavalry", frozen=True), (Fraction(1), -1))
        self.assertIsNone(hexside_combat_factors({**river, "fortification": "Unknown"}, "G", "C", "Others"))

    def test_ground_odds_follow_written_rounding_and_inclusive_percentile(self):
        odds = ground_combat_odds(34, 9)
        self.assertEqual((odds.ratio, odds.lower, odds.upper), (Fraction(34, 9), 3, 4))
        self.assertEqual((odds.threshold, odds.column), (78, None))
        self.assertEqual(ground_combat_odds(34, 9, 78).column, 4)
        self.assertEqual(ground_combat_odds(34, 9, 79).column, 3)
        self.assertEqual(ground_combat_odds("3/2", "1/2").column, 3)
        self.assertEqual(ground_combat_odds("399/100", 2, 100).column, 2)
        for attacker, defender, result in ((1, 0, None), (0, 1, None), (3, 2, 0), (3, 2, 101)):
            with self.assertRaises(ValueError):
                ground_combat_odds(attacker, defender, result)

    def test_ground_odds_use_table_bounds_and_supply_round_down(self):
        self.assertEqual(ground_combat_odds(12, 1).column, 9)
        self.assertEqual(ground_combat_odds(1, 12).column, Fraction(1, 4))
        for denominator in (2, 3, 4):
            self.assertEqual(ground_combat_odds(1, denominator).column, Fraction(1, denominator))

        provisional = ground_combat_odds(2, 5, 50)
        self.assertEqual((provisional.lower, provisional.upper), (Fraction(1, 3), Fraction(1, 2)))
        self.assertIsNone(provisional.column)
        self.assertIsNone(provisional.threshold)

        self.assertEqual(ground_combat_odds(2, 5, round_down=True).column, Fraction(1, 3))
        self.assertEqual(ground_combat_odds(34, 9, round_down=True).column, 3)
        self.assertEqual(ground_combat_odds("399/100", 2, round_down=True).column, 1)

    def test_ground_combat_row_and_quarter_or_half_losses(self):
        self.assertEqual(ground_combat_row(0, -1), (9, 9))
        self.assertEqual(ground_combat_row(9, 9), (18, 15))
        self.assertEqual(ground_combat_row(1, -7), (-6, -4))
        with self.assertRaises(ValueError):
            ground_combat_row(10, 0)
        self.assertEqual(ground_combat_losses("AH", "15/4"), (Fraction(3, 2), 0, False))
        self.assertEqual(ground_combat_losses("QH", "9/2", "3/4"), (Fraction(1, 2), 2, True))
        self.assertEqual(ground_combat_losses("HQ", 6), (3, Fraction(3, 2), True))
        self.assertEqual(ground_combat_losses("HQ", 6, hold=True), (3, 3, False))
        self.assertEqual(ground_combat_losses("DQ", "3/4"), (0, 0, True))
        with self.assertRaises(ValueError):
            ground_combat_losses("QH", 2, 3)
        with self.assertRaises(ValueError):
            ground_combat_losses("HX", 4)

    def test_concentric_attack_applies_once_for_nonadjacent_sides(self):
        for sides in ([], [2], [1, 2], [5, 0, 0]):
            self.assertEqual(concentric_attack_modifier(sides), 0)
        for sides in ([0, 2], [0, 3], [1, 5], [4, 5, 0], range(6)):
            self.assertEqual(concentric_attack_modifier(sides), 1)

    def test_supply_strength_penalty_uses_verified_active_face_and_preserves_fractions(self):
        unit = {
            "review_status": "Verified",
            "counter_category": "Ground unit",
            "ground": {
                "front": {"format": "Separate attack / defense / movement", "attack": "7", "defense": "11"},
                "back": {"format": "Combined combat strength / movement", "combat_strength": "3"},
            },
        }
        for status, expected in (
            ("Offensive", 7), ("General", 7), ("E1", Fraction(7, 2)), ("E2", Fraction(7, 4)),
            ("U1", Fraction(7, 2)), ("U2", Fraction(7, 4)), ("U3", 0),
        ):
            self.assertEqual(supply_adjusted_attack_strength(unit, "front", status), expected)
        self.assertEqual(supply_adjusted_attack_strength(unit, "back", "E2"), Fraction(3, 4))
        self.assertIsNone(supply_adjusted_attack_strength(unit, "front", None))
        self.assertIsNone(supply_adjusted_attack_strength(unit, "unknown", "General"))
        unit["ground"]["back"]["combat_strength"] = "(1)"
        self.assertIsNone(supply_adjusted_attack_strength(unit, "back", "General"))
        unit["ground"]["front"]["attack"] = None
        self.assertIsNone(supply_adjusted_attack_strength(unit, "front", "General"))

    def test_initiative_boundary_threshold_rollout_and_no_roll_confirmation(self):
        october = default_turn_state(year=1941, month=10, half="I")
        self.assertEqual(initiative_rule(october), "2.E.1")
        with self.assertRaisesRegex(ValueError, "after weather"):
            apply_initiative_check(october, 46)
        october["weather_determined"] = True
        self.assertIn("initiative", check_turn_advance_legality(october, require_weather=True)["explanation"])
        self.assertEqual(apply_initiative_check(october, 45)["side_order"], ["axis", "allied"])
        allied = apply_initiative_check(october, 46)
        self.assertEqual(allied["side_order"], ["allied", "axis"])
        self.assertEqual(check_turn_advance_legality(allied, require_weather=True)["status"], "allowed")
        self.assertEqual(apply_initiative_check(october)["initiative_check"]["percentile"], None)
        with self.assertRaises(ValueError):
            apply_initiative_check(allied, 100)
        for _ in range(1 + 2 * len(PLAYER_TURN_SUBSTEPS)):
            allied = advance_turn_state(allied)
        self.assertNotIn("initiative_check", allied)
        self.assertEqual(allied["side_order"], ["allied", "axis"])
        may = default_turn_state(year=1942, month=5, half="II")
        self.assertIsNone(initiative_rule(may))
        may["side_order"] = ["allied", "axis"]
        self.assertEqual(initiative_rule(may), "2.E.2")
        late = default_turn_state(year=1942, month=10, half="I")
        self.assertEqual(initiative_rule(late), "2.E.3")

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

    def test_ground_combat_locks_declarations_and_requires_all_outcomes(self):
        state = default_turn_state()
        while current_substep(state)["substep_id"] != "combat_declare_all_attacks":
            state = advance_turn_state(state)
        kerch, other = ("Map 8", "FB-QE", 53, 93), ("Map 8", "FB-QE", 53, 94)
        state = declare_ground_attack(state, kerch, "armour", "kerch")
        state = declare_ground_attack(state, kerch, "infantry", "unused")
        self.assertEqual(state["declared_attacks"][0]["attacker_ids"], ["armour", "infantry"])
        with self.assertRaisesRegex(ValueError, "already has"):
            declare_ground_attack(state, other, "armour", "other")
        state = declare_ground_attack(state, other, "reserve", "other")
        with self.assertRaisesRegex(ValueError, "during Ground Combat Resolution"):
            record_ground_combat_complete(state, "kerch")
        while current_substep(state)["substep_id"] != "combat_resolution":
            state = advance_turn_state(state)
        with self.assertRaisesRegex(ValueError, "only during Declare"):
            declare_ground_attack(state, kerch, "extra", "extra")
        self.assertEqual(check_turn_advance_legality(state)["status"], "prohibited")
        state = record_ground_combat_complete(state, "other")
        self.assertEqual([a["attack_id"] for a in pending_ground_attacks(state)], ["kerch"])
        self.assertEqual(check_turn_advance_legality(state)["status"], "prohibited")
        state = record_ground_combat_complete(state, "kerch")
        self.assertEqual(check_turn_advance_legality(state)["status"], "allowed")
        while phasing_side(state) == "axis":
            state = advance_turn_state(state)
        self.assertEqual(state["declared_attacks"], [])
        self.assertEqual(state["resolved_attack_ids"], [])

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
