from decimal import Decimal, localcontext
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
    format_fraction,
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
    printed_ground_strength,
    supply_adjusted_attack_strength,
)
from rules.combat_modifiers import (contingent_factors, going_combat_factor, hexside_combat_factors,
                                    interdicted_combat_supply, national_combat_efficiency, reduced_printed_fortifications,
                                    reviewed_combat_hexside,
                                    terrain_combat_factor)
from rules.coastal_defence import coastal_fortification_level, coastal_land_defence, coastal_rounds
from rules.foundations import (OPTIONAL_RULES_REGISTRY, change_optional_rules, effective_option,
                               optional_rule_blocker, optional_rule_notices)
from rules.turn_sequence import can_choose_fog


class FoundationsAndTurnSequenceTests(unittest.TestCase):
    def test_f02_rule_decisions_preserve_sources_fractions_and_manual_findings(self):
        from fractions import Fraction

        from rules.foundations import DECISION_STATUSES, decision_result, source_locator

        source = source_locator("R16a", "5.A.3.g", printed_page=25, pdf_page=27)
        self.assertEqual(set(DECISION_STATUSES), {"allowed", "prohibited", "insufficient_information", "manual_check"})
        for status in DECISION_STATUSES:
            with self.subTest(status=status):
                inputs = {"hexes": ["A"]}
                result = decision_result(status, " Reviewed positional AA. ", value=Fraction(1, 4),
                                         inputs=inputs, sources=[source], manual_checks=[" Confirm the bridge. ", ""])
                inputs["hexes"].append("B")
                self.assertEqual((result["status"], Fraction(result["value"]), result["inputs"]),
                                 (status, Fraction(1, 4), {"hexes": ["A"]}))
                self.assertEqual(result["sources"], [source])
                self.assertEqual(result["manual_checks"], ["Confirm the bridge."])
        with self.assertRaisesRegex(ValueError, "governing source"):
            decision_result("allowed", "A result requires a citation.")
        with self.assertRaisesRegex(ValueError, "positive integer"):
            source_locator("C16", "Weather", pdf_page=0)

    def test_g01_air_weather_uses_range_mitigation_and_preserves_zero_payload(self):
        from fractions import Fraction

        from rules.air_weather import ground_bombing_scale, reviewed_ground_bombing_scale, sea_bombing_points

        def ground(grade, distance=None, naval=False):
            return ground_bombing_scale({"weather": grade, "friendly_distance": distance, "coastal_ntg": naval})

        self.assertEqual(ground("S"), Fraction(1, 2))
        self.assertEqual(ground("S", 2), Fraction(9, 10))
        self.assertEqual(ground("S", 4), Fraction(3, 4))
        self.assertEqual(ground("P", naval=True), Fraction(19, 20))
        self.assertEqual(ground("P", 1), 1)
        with self.assertRaisesRegex(ValueError, "recorded weather"):
            reviewed_ground_bombing_scale({"weather": "P", "friendly_distance": 4, "coastal_ntg": False, "scale": "1"})
        self.assertEqual(sea_bombing_points(12, "Stormy", False), 9)
        self.assertEqual(sea_bombing_points(12, "Stormy", True), Fraction(54, 5))
        self.assertEqual(sea_bombing_points(1, "Stormy", False, torpedo=True), 1)
        self.assertEqual(sea_bombing_points(0, "Stormy", False, torpedo=True), 0)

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

    def test_glider_recovery_allocation_is_shared_by_side(self):
        from rules.airborne import glider_recovery_slots

        used = {"kind": "airborne_drop", "payload": {"side": "axis", "glider": {"glider_wings": "1"},
                                                    "glider_recovery_turn": 2}}
        self.assertEqual(glider_recovery_slots([used], "axis", 1, Fraction(1)), 3)
        self.assertEqual(glider_recovery_slots([used], "allied", 1, Fraction(1)), 2)

    def test_factor_pipeline_published_cavalry_example_and_going_exceptions(self):
        woods = terrain_combat_factor("Woods", "G", "Cavalry")
        edge = dict.fromkeys(("escarpment", "coastal_cliff", "high_mountain", "waterway"), "Absent")
        edge["fortification"] = "Fortifications"
        works, drm = hexside_combat_factors(edge, "G", "C", "Cavalry")
        german = national_combat_efficiency("Germany", 1941)
        going = going_combat_factor("Woods", "G", "Cavalry", "Cavalry")
        self.assertEqual(5 * german * woods * works * going, Fraction(45, 16))
        self.assertEqual(drm, -1)
        self.assertEqual(national_combat_efficiency("Finland", 1942), Fraction(13, 10))
        self.assertEqual(national_combat_efficiency("United States", 1942), Fraction(6, 5))
        self.assertEqual(national_combat_efficiency("Germany", 1941, service="SS Police"), 1)
        self.assertEqual(national_combat_efficiency("Germany", 1941, service="Waffen SS", size="Division",
                                                    designation="Infantry Division Polizei"), Fraction(3, 2))
        self.assertEqual(going_combat_factor("Wooded Hills", "S", "Others", "Light Infantry"), Fraction(4, 5))
        self.assertEqual(going_combat_factor("Wooded Hills", "S", "Others", "Ski"), Fraction(3, 4))
        self.assertEqual(going_combat_factor("Wooded Hills", "P", "Others", "Infantry",
                                            settlement="Small City"), Fraction(11, 10))
        self.assertEqual(going_combat_factor("Sea Ice", "S", "Others", "Infantry"), 1)
        self.assertIsNone(terrain_combat_factor("Salt Marsh", "G", "Cavalry"))

    def test_coastal_level_caps_only_the_ground_fortification_row(self):
        self.assertEqual([coastal_fortification_level(level) for level in (1, 4, 6, 7, 8, 9, 14)],
                         [1, 2, 3, 4, 4, 4, 4])
        self.assertEqual(coastal_land_defence(14, soviet=True), 7)
        self.assertEqual(coastal_land_defence(9, soviet=True), Fraction(9, 2))
        self.assertEqual(coastal_land_defence(14, port_fort=True), 14)
        self.assertEqual(coastal_land_defence(9, finnish=True), 9)
        self.assertEqual(coastal_land_defence(14), 0)
        self.assertEqual(coastal_rounds(9, 5, "G"), [("Long", 10), ("Short", 28)])

    def test_combat_hexside_uses_reviewed_evidence_in_both_directions(self):
        crossing = reviewed_combat_hexside(
            {"waterway": "Minor River", "relief": "Hill", "fortification": "Unknown"},
            {"waterway": "Major River", "higher_ground": "Neighbor hex", "fortification": "Absent"},
        )
        self.assertEqual(crossing["waterway"], "Unknown")
        self.assertEqual(crossing["relief"], "Hill")
        self.assertEqual(crossing["higher_ground"], "This hex")
        self.assertEqual(crossing["fortification"], "None")

    def test_printed_fort_reduction_requires_retreat_and_advance(self):
        target = ("Map 8", "FB-QE", 53, 93)
        retreat = {"path": [target, ("Map 8", "FB-QE", 53, 94)], "effects": ["retreat"]}
        advance = {"after": {"hex_key": list(target)}}
        no_advance = {"kind": "combat_retreat", "payload": {"counter_changes": [retreat], "advances": []}}
        capture = {"kind": "combat_advance", "payload": {"advances": [advance]}}
        taken = {"kind": "combat_retreat", "payload": {"counter_changes": [retreat], "advances": [advance]}}
        self.assertEqual(reduced_printed_fortifications([no_advance, capture]), set())
        self.assertEqual(reduced_printed_fortifications([taken]), {target})
        self.assertEqual(reduced_printed_fortifications([
            {**capture, "payload": {**capture["payload"], "defender_retreated": True}}]), {target})

    def test_g03_fortified_region_is_stationary_but_attacks_and_stacks(self):
        from rules.combat_odds import printed_ground_strength
        from rules.movement import classify_ground_unit_movement
        from rules.turn_sequence import unit_stacking_points

        unit = {"review_status": "Verified", "counter_category": "Ground unit", "unit_type": "Fortified Region (UR)",
                "ground": {"front": {"format": "Fortification level", "fortification_level": "2", "movement": "6"}}}
        self.assertEqual(unit_stacking_points(unit)["value"]["sp"], "1")
        self.assertEqual(printed_ground_strength(unit, "front", attacking=True), 2)
        self.assertEqual(classify_ground_unit_movement(unit)["status"], "prohibited")
        self.assertEqual(classify_ground_unit_movement(unit, stationary_combat=True)["value"]["tec_class"], "Others")

    def test_contingent_factors_use_sp_and_require_a_tie_decision(self):
        members = {"g": ("germany", 3), "r1": ("romania", 1), "r2": ("romania", 1)}
        scale, _ = contingent_factors(members, attacking=True)
        self.assertEqual(scale, {"g": 1, "r1": Fraction(1, 2), "r2": Fraction(1, 2)})
        members["g"] = ("germany", 2)
        self.assertEqual(contingent_factors(members, attacking=False), (None, ("germany", "romania")))
        scale, _ = contingent_factors(members, "romania", attacking=False)
        self.assertEqual(scale, {"g": Fraction(3, 4), "r1": 1, "r2": 1})
        members["g"] = ("germany", None)
        self.assertEqual(contingent_factors(members, attacking=True), (None, ()))

    def test_reviewed_bai_downgrades_supply_without_masking_unknowns(self):
        self.assertEqual(interdicted_combat_supply("Offensive", [3]), ("General", Fraction(4, 5)))
        self.assertEqual(interdicted_combat_supply("General", [3, 4]), ("E1", Fraction(3, 5)))
        self.assertEqual(interdicted_combat_supply("U2", [4]), ("U2", Fraction(3, 4)))
        self.assertEqual(interdicted_combat_supply(None, [1, 2]), (None, Fraction(3, 4)))
        with self.assertRaises(ValueError):
            interdicted_combat_supply("Offensive", [5])

    def test_parenthesized_strength_depends_on_reviewed_opposition(self):
        definition = {"review_status": "Verified", "counter_category": "Ground unit", "ground": {"front": {
            "format": "Separate attack / defense / movement", "attack": "(1)", "defense": "(0)"}}}
        self.assertIsNone(printed_ground_strength(definition, "front", attacking=True))
        self.assertEqual(printed_ground_strength(definition, "front", attacking=True, irregular_opponent=False), Fraction(1, 2))
        self.assertEqual(printed_ground_strength(definition, "front", attacking=True, irregular_opponent=True), 1)
        self.assertEqual(printed_ground_strength(definition, "front", attacking=False, irregular_opponent=True), Fraction(1, 2))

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

    def test_exact_ratings_preserve_sign_and_round_trip(self):
        for text, expected in (("-0*", Fraction(-1, 2)), ("-0#", Fraction(-1, 4)),
                               ("-0 1/3", Fraction(-1, 3)), ("+0#", Fraction(1, 4)),
                               ("0", Fraction(0))):
            with self.subTest(text=text):
                self.assertEqual(to_fraction(text), expected)
        for invalid in ("", "N/A", "1 1/0", Decimal("Infinity")):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                to_fraction(invalid)
        with localcontext() as context:
            context.prec = 3
            for value in (Fraction(12345, 8), Fraction(-17, 3), Fraction(1, 2**100)):
                with self.subTest(value=value):
                    self.assertEqual(to_fraction(format_fraction(value)), value)

    def test_fraction_serialization_preserves_existing_rating_format(self):
        for value, text in ((Fraction(0), "0"), (Fraction(3, 8), "0.375"),
                            (Fraction(-17, 3), "-17/3"), (Fraction(1, 10**7), "1E-7")):
            with self.subTest(value=value):
                self.assertEqual(format_fraction(value), text)

    def test_rules_profile_validation(self):
        profile = default_rules_profile()
        self.assertEqual(validate_rules_profile(profile), profile)
        bad = default_rules_profile()
        bad["options"]["fog_of_war"] = "invalid_mode"
        with self.assertRaises(ValueError):
            validate_rules_profile(bad)

    def test_optional_rule_defaults_and_legacy_preferences_have_distinct_effects(self):
        profile = default_rules_profile()
        for key in OPTIONAL_RULES_REGISTRY:
            self.assertIn(effective_option(profile["options"], key), (False, "off"))
        profile["options"].update(five_day_variant=True, fog_of_war_combat_withholding=True,
                                  future_rule={"mode": "custom"})
        restored = validate_rules_profile(profile)
        self.assertEqual(restored, profile)
        for key in ("five_day_variant", "fog_of_war_combat_withholding"):
            self.assertFalse(effective_option(restored["options"], key))
        notices = "\n".join(optional_rule_notices(restored["options"]))
        self.assertIn("saved, inactive", notices)
        self.assertIn("Requires Fog of War", notices)
        self.assertIn("future_rule", notices)

    def test_optional_rule_dependencies_and_supported_choices(self):
        profile = default_rules_profile()
        with self.assertRaisesRegex(ValueError, "Requires Fog of War"):
            change_optional_rules(profile, {"fog_of_war_combat_withholding": True}, can_choose_fog=True)
        with self.assertRaisesRegex(ValueError, "Unavailable.*Withheld stacking points"):
            change_optional_rules(profile, {"fog_of_war": "foggy", "fog_of_war_combat_withholding": True},
                                  can_choose_fog=True)
        for key in ("mid_course_aa", "mid_course_interception", "tactical_rebasing"):
            with self.subTest(key=key):
                changed = change_optional_rules(profile, {key: True}, can_choose_fog=False)
                self.assertTrue(effective_option(changed["options"], key))
                self.assertEqual(optional_rule_blocker(changed["options"], key), "")
        self.assertFalse(profile["options"]["mid_course_aa"])
        with self.assertRaisesRegex(ValueError, "Unavailable.*five-day calendar"):
            change_optional_rules(profile, {"five_day_variant": True}, can_choose_fog=True)
        with self.assertRaisesRegex(ValueError, "registered optional rule"):
            change_optional_rules(profile, {"future_rule": True}, can_choose_fog=True)

    def test_fog_choice_uses_the_first_player_turn_opening_window(self):
        first = default_turn_state()
        after_weather = advance_turn_state(first)
        administration = advance_turn_state(after_weather)
        self.assertTrue(can_choose_fog(first))
        self.assertTrue(can_choose_fog(after_weather))
        self.assertFalse(can_choose_fog(administration))
        self.assertFalse(can_choose_fog({**first, "game_turn": 2}))
        with self.assertRaisesRegex(ValueError, "start of play"):
            change_optional_rules(first["rules_profile"], {"fog_of_war": "mist"}, can_choose_fog=False)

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
        below_one = pursuit_movement_allowance("3", "General", is_cavalry_or_motorised=False)
        self.assertEqual(below_one["value"]["exact_before_floor"], "0.75")
        self.assertEqual(below_one["value"]["movement_points"], 0)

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

    def test_s02_artillery_hq_qualification_and_transport_size(self):
        mountain = {"review_status": "Verified", "terrain": ["Mountain"]}

        def counter(kind, size):
            return {"definition": {"review_status": "Verified", "counter_category": "Ground unit",
                                   "unit_size": size, "unit_type": kind}}

        division = counter("Infantry", "Division")
        brigade = counter("Infantry", "Brigade")
        artillery = counter("Artillery", "Regiment")
        headquarters = counter("Art HQ", "Brigade")
        special_forces = counter("Commando/Special Forces", "Division")
        units = [division] * 2 + [brigade] + [artillery] * 6
        self.assertEqual(evaluate_hex_stacking(mountain, units)["status"], "prohibited")
        for count in (1, 2):
            result = evaluate_hex_stacking(mountain, units + [headquarters] * count + [special_forces])
            self.assertEqual(result["status"], "allowed")
            self.assertEqual(result["value"]["artillery_bonus_limit"], "8")
            self.assertEqual(result["value"]["normal_sp"], "10")
        for unqualified in ([division, brigade] + [artillery] * 6,
                            [division] * 2 + [counter("Engineer", "Brigade")] + [artillery] * 6,
                            [division] * 2 + [brigade] + [artillery] * 2):
            self.assertEqual(evaluate_hex_stacking(mountain, unqualified + [headquarters])["status"], "prohibited")
        self.assertEqual(evaluate_hex_stacking(mountain, units + [headquarters] * 3)["status"], "prohibited")
        self.assertEqual(to_fraction(unit_stacking_points(headquarters["definition"])["value"]), 0)
        self.assertEqual(to_fraction(unit_stacking_points(headquarters["definition"], for_transport=True)["value"]), 1)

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
