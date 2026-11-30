from fractions import Fraction
import unittest

from rules.supply import (
    assess_supply_marker, collapse_modifiers, continental_hq_limit, continental_loc, ground_supply_effects, loc_path, msr_step_cost,
    supply_marker_status, trace_direct_msr, trace_overland_los,
)
from rules.logistics import supply_balances
from rules.terminal_supply import rmy_exit_count, terminal_rail_path


OPEN = {"waterway": "None", "escarpment": "Absent", "high_mountain": "Absent"}


class TerminalSupplyTests(unittest.TestCase):
    def test_terminal_rail_only_and_low_capacity_limits(self):
        def links(key):
            return [(key + 1, 1, key < 10), (22, 2, False)] if key < 21 else []

        self.assertEqual(terminal_rail_path(0, 10, links), tuple(range(11)))
        self.assertFalse(terminal_rail_path(0, 11, links))
        self.assertFalse(terminal_rail_path(0, 22, links))
        self.assertFalse(terminal_rail_path(0, 1, links, high_only=True))
        self.assertFalse(terminal_rail_path(21, 21, links))
        self.assertEqual(terminal_rail_path(10, 21, links), tuple(range(10, 22)))

    def test_yard_exits_must_lead_to_distinct_yards(self):
        links = {0: [1, 2, 3], 1: [4, 5], 2: [4], 3: [0, 5]}
        yards = {4, 5, 6}
        self.assertEqual(rmy_exit_count(0, lambda key: links.get(key, ()), yards.__contains__), 2)
        links[3].append(6)
        self.assertEqual(rmy_exit_count(0, lambda key: links.get(key, ()), yards.__contains__), 3)


class DirectSupplyTests(unittest.TestCase):
    def test_logistics_ledger_limits_hq_distribution_and_prevents_overspending(self):
        context = {"nation": "germany", "side": "axis", "hex_key": ["Map 5", "HP-A", 10, 40],
                   "player_turn": [1, 0], "terminal_id": "terminal"}

        def entry(operation, **fields):
            return {"kind": "supply_logistics", "payload": {**context, "operation": operation, **fields}}

        receipt = entry("receipt", lp_thirds=4, gsp="1/2")
        allocations = [entry("army_lp", army_id=f"army {i}") for i in range(4)]
        self.assertEqual(next(iter(supply_balances([receipt, *allocations[:3]]).values())), (1, Fraction(1, 2)))
        with self.assertRaisesRegex(ValueError, "three Army"):
            supply_balances([receipt, *allocations])
        with self.assertRaisesRegex(ValueError, "insufficient"):
            supply_balances([receipt, entry("gsp_general", gsp="3/4")])

        def distribution(corps, row):
            changes = [{"after": {"hex_key": ["Map 5", "HP-A", 10, row]}}]
            return entry("hq_offensive", army_id="army 0", corps_id=corps, counter_changes=changes)

        corps = [distribution(f"corps {i}", 40) for i in range(5)]
        with self.assertRaisesRegex(ValueError, "four Corps"):
            supply_balances([receipt, allocations[0], *corps])
        stacks = [distribution("same corps", row) for row in range(5)]
        with self.assertRaisesRegex(ValueError, "four hexes"):
            supply_balances([receipt, allocations[0], *stacks])

    def test_continental_hq_ranges_follow_national_chart_and_severe_freezing(self):
        self.assertEqual(continental_hq_limit("italy", 1943, "G", "C"), 2)
        self.assertEqual(continental_hq_limit("finland", 1942, "G", "F"), 5)
        self.assertEqual(continental_hq_limit("finland", 1942, "S", "F"), Fraction(5, 2))
        self.assertEqual(continental_hq_limit("soviet union", 1941, "G", "C"), 4)
        self.assertIsNone(continental_hq_limit("germany", 1944, "G", "C"))

    def test_collapse_thresholds_and_city_weather_modifiers(self):
        self.assertEqual(collapse_modifiers("U2", 0, "none", False),
                         (7, {"city": 0, "freezing": 0, "extended_u3": 0}))
        self.assertEqual(collapse_modifiers("U3", 2, "captured", True),
                         (3, {"city": -2, "freezing": 2, "extended_u3": 2}))
        self.assertEqual(collapse_modifiers("U3", 1, "since_sep_1939", True),
                         (3, {"city": -4, "freezing": 0, "extended_u3": 1}))
        with self.assertRaises(ValueError):
            collapse_modifiers("U1", 0, "none", False)

    def test_supply_marker_ages_with_its_phase_side_and_keeps_age_when_converted(self):
        turn = {"game_turn": 7, "side_order": ["axis", "allied"], "player_turn_index": 1}
        marker = assess_supply_marker(None, "Overextended", turn)
        self.assertEqual((marker["phase_side"], supply_marker_status(marker)), ("allied", "E1"))
        axis_next = {**turn, "game_turn": 8, "player_turn_index": 0}
        before_allied = assess_supply_marker(marker, "Isolated", axis_next)
        self.assertEqual(supply_marker_status(before_allied), "U1")
        allies_next = {**axis_next, "player_turn_index": 1}
        after_allied = assess_supply_marker(before_allied, "Isolated", allies_next)
        self.assertEqual(supply_marker_status(after_allied), "U2")
        self.assertEqual(assess_supply_marker(after_allied, "Isolated", allies_next), after_allied)
        reversed_turn = {**allies_next, "game_turn": 9, "side_order": ["allied", "axis"], "player_turn_index": 0}
        capped = assess_supply_marker(after_allied, "Overextended", reversed_turn)
        self.assertEqual(supply_marker_status(capped), "E2")
        self.assertEqual(supply_marker_status(assess_supply_marker(capped, "Isolated", reversed_turn)), "U3")
        legacy = assess_supply_marker(None, "Overextended", axis_next, legacy_status="E2")
        self.assertEqual(supply_marker_status(legacy), "E2")

    def test_overland_los_has_no_msr_distance_limit(self):
        def neighbors(key):
            return [(n, 0) for n in (key - 1, key + 1) if 0 <= n <= 9]
        self.assertEqual(trace_overland_los(0, 9, neighbors, lambda *_: True), list(range(10)))
        self.assertIsNone(trace_overland_los(0, 9, neighbors, lambda start, end, _: end != 4))

    def test_ground_supply_movement_and_zoi_effects(self):
        self.assertEqual(ground_supply_effects("General"), (Fraction(1), "Full"))
        for status in ("E1", "U1"):
            self.assertEqual(ground_supply_effects(status), (Fraction(1, 2), "Reduced"))
        self.assertEqual(ground_supply_effects("E2"), (Fraction(1, 2), "None"))
        for status in ("U2", "U3"):
            self.assertEqual(ground_supply_effects(status), (Fraction(0), "None"))

    def test_loc_respects_rail_road_order_and_freezing_limits(self):
        links = {0: [(1, 0, False)]}
        for key in range(1, 12):
            links[key] = [(key + 1, 1, True), (100, 2, False)]
        links[100] = [(101, 0, False)]
        endpoints, previous = continental_loc(0, lambda key: links.get(key, []))
        self.assertEqual(loc_path(endpoints[11], previous), list(range(12)))
        self.assertIn(100, endpoints)
        self.assertNotIn(12, endpoints)
        self.assertNotIn(101, endpoints)

    def test_chart_examples_and_unreviewed_data(self):
        self.assertEqual(msr_step_cost(["Clear"], "P", "C", OPEN, []), (Fraction(3, 2), ""))
        self.assertEqual(msr_step_cost(["Clear"], "S", "C", OPEN, []), (2, ""))
        self.assertEqual(msr_step_cost(["Steppe"], "G", "C", OPEN, [], passing_zoi="Reduced"),
                         (Fraction(9, 4), ""))
        self.assertEqual(msr_step_cost(["Mountain"], "G", "C", OPEN, ["Track"]), (2, ""))
        self.assertEqual(msr_step_cost(["Mountain"], "G", "C", OPEN, ["Gravel Road"]), (1, ""))
        self.assertEqual(msr_step_cost(["Woods"], "S", "F", OPEN, ["Low Capacity Railway"]), (2, ""))
        self.assertIsNone(msr_step_cost(["Clear"], "G", "C", OPEN, None)[0])
        self.assertIsNone(msr_step_cost(["Clear"], "G", "C", {**OPEN, "waterway": "Major River"}, [])[0])

    def test_chooses_route_within_six_and_reports_open_questions(self):
        costs = {("loc", "short"): 4, ("short", "unit"): 3,
                 ("loc", "detour"): Fraction(3, 2), ("detour", "unit"): Fraction(9, 2),
                 ("loc", "unknown"): None}

        def neighbors(key):
            return [(end, 0) for start, end in costs if start == key]

        def step(start, end, side):
            cost = costs[start, end]
            return cost, "Ownership unknown." if cost is None else ""

        self.assertEqual(trace_direct_msr("loc", "unit", neighbors, step),
                         {"path": ["loc", "detour", "unit"], "cost": 6, "unresolved": []})
        del costs["detour", "unit"]
        result = trace_direct_msr("loc", "unit", neighbors, step)
        self.assertIsNone(result["path"])
        self.assertIn("Ownership unknown.", result["unresolved"])
