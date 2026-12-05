from fractions import Fraction
import unittest

from rules.supply import (
    assess_supply_marker, collapse_modifiers, continental_hq_limit, continental_loc, ground_supply_effects, loc_path, msr_step_cost,
    pending_collapse, rsr_step_cost, rsr_zoi_permission, supplied_ground_aa, supply_marker_status, trace_direct_msr,
    trace_overland_los,
)
from rules.air_operations import air_supply_allows_mission, operational_air_capacity, supplied_bombing_factor
from rules.logistics import air_supply_available, supply_balances
from rules.dice import DiceService
from rules.resources import (RESOURCE_EVENT, ResourceLedger, air_lp_capacity, freight_sp, german_lp_issue,
                             german_lp_pool, interrupted_port_turns, provision_cost, validate_resource_event)
from rules.naval_air_strike import naval_attack_factors, validate_supply_bombing
from rules.supply_profiles import SUPPLY_FUND, SUPPLY_PROFILE
from rules.distribution import DistributionLedger, front_command_effect, front_command_state
from rules.terminal_supply import TERMINAL_TRANSIT, rmy_exit_count, terminal_origin_lost, terminal_rail_path


OPEN = {"waterway": "None", "escarpment": "Absent", "high_mountain": "Absent"}


class SupplyModifierTests(unittest.TestCase):
    def test_overseas_naval_funding_follows_supply_source_and_player_turn(self):
        port, source = ("Map 5", "HP-A", 10, 40), ("Map 5", "HP-A", 10, 41)
        ledger = ResourceLedger({})
        review = {"side": "axis", "nation": "germany", "site": list(port), "source": list(source), "supplied": True,
                  "facility": True, "port_type": "Large Port", "system": "overseas", "window": [3, 0, "initial_supply_and_events"],
                  "operation": "naval_supply_review", "lp_thirds": 0, "gsp": "0"}
        ledger.apply(review)
        window = [3, 0, "movement_naval_segments"]
        self.assertEqual(ledger.fuel_restriction("axis", port, 3, window=window, phasing="axis"), {"grace_port": None})
        service = {"side": "axis", "site": list(port), "window": window, "phasing_side": "axis",
                   "counter_changes": [{"before": {"naval_port_work": {"kind": "rearm_aa"}}}]}
        ledger.port_service({**service, "operation": "rearm_aa"})
        ledger.port_service({**service, "operation": "complete"})
        with self.assertRaisesRegex(ValueError, "munitioning is AA only"):
            ledger.port_service({**service, "operation": "rearm"})
        ledger.observe({"kind": SUPPLY_PROFILE, "action_id": "terminal", "payload": {
            "side": "axis", "nation": "germany", "site": list(source),
        }})
        ledger.observe({"kind": SUPPLY_FUND, "payload": {
            "side": "axis", "nation": "germany", "site": list(source), "profile_id": "terminal",
            "window": [3, 0, "initial_supply_and_events"], "purpose": "naval",
        }})
        self.assertIsNone(ledger.fuel_restriction("axis", port, 3, window=window, phasing="axis"))
        ledger.port_service({**service, "operation": "rearm"})
        self.assertIsNone(ledger.fuel_restriction("axis", port, 3, window=[3, 1, window[2]], phasing="allied"))
        self.assertEqual(ledger.fuel_restriction("axis", port, 4, window=[4, 0, window[2]], phasing="axis"), {"grace_port": None})

    def test_port_outage_stops_facility_work_until_supplied_turns_resume(self):
        self.assertEqual(interrupted_port_turns([(2, False), (4, True), (5, False), (5, True)], 1, 7), {2, 3, 5})

    def test_naval_bombing_compounds_supply_with_friendly_contact(self):
        self.assertEqual(naval_attack_factors("5", "U1", friendly_contact=True), Fraction(5, 4))
        review = {"grade": "U1", "before_supply": "5", "effective": "5/4", "attempts": 2, "successes": 1}
        validate_supply_bombing(review, "U1", actual="own-group", friendly_contact=True, hits={"ship": 2})
        with self.assertRaisesRegex(ValueError, "fit the modified attack factors"):
            validate_supply_bombing({**review, "attempts": 3}, "U1", actual="own-group", friendly_contact=True, hits={})
        with self.assertRaisesRegex(ValueError, "only fly Transfer"):
            validate_supply_bombing(None, "E2", actual=None, friendly_contact=False, hits={})

    def test_airbase_supply_capacity_floors_and_airstrip_exception(self):
        self.assertEqual(operational_air_capacity(3, 1, "overseas_overextended"), 1)
        self.assertEqual(operational_air_capacity(3, 1, "continental_overextended"), 2)
        self.assertEqual(operational_air_capacity(1, 0, "out_and_isolated"), 0)
        self.assertEqual(operational_air_capacity(3, 1, "airstrip"), 2)

    def test_air_mission_and_collapse_thresholds(self):
        turn = [3, 0]
        aircraft = {"ground_supply": {"status": "U2", "aircraft": True, "player_turn": turn}}
        self.assertIsNone(pending_collapse(aircraft, turn))
        aircraft["ground_supply"]["status"] = "U3"
        self.assertEqual(pending_collapse(aircraft, turn), ("U3", 0))
        self.assertEqual(collapse_modifiers("U3", 2, "none", True, aircraft=True),
                         (7, {"city": 0, "freezing": 2, "extended_u3": 2}))
        self.assertEqual(supplied_bombing_factor(3, "E1"), Fraction(3, 2))
        self.assertEqual(supplied_bombing_factor(3, "U1"), Fraction(3, 2))
        for status in ("E2", "U2", "U3"):
            self.assertFalse(air_supply_allows_mission(status, "interception"))
            self.assertTrue(air_supply_allows_mission(status, "transfer"))

    def test_ground_aa_supply_adjustment_keeps_fractional_strength(self):
        self.assertEqual(supplied_ground_aa("3/2", "U2"), Fraction(3, 4))
        self.assertEqual(supplied_ground_aa(2, "E2"), 1)
        self.assertEqual(supplied_ground_aa(2, "U3"), 0)
        self.assertEqual(supplied_ground_aa(2, "U1"), 2)


class ResourceLedgerTests(unittest.TestCase):
    site = ("Map 5", "HP-A", 10, 40)
    destination = ("Map 5", "HP-A", 10, 41)

    def test_axis_ob_named_and_shared_pool_boundaries(self):
        scenarios = (
            ((1941, 6, "I"), (0, 0)), ((1941, 6, "II"), (3, 6)), ((1941, 10, "I"), (3, 6)),
            ((1941, 10, "II"), (6, 0)), ((1942, 4, "II"), (6, 0)), ((1942, 5, "I"), (4, 6)),
            ((1942, 10, "I"), (4, 6)), ((1942, 10, "II"), (4, 0)), ((1943, 4, "II"), (4, 0)),
            ((1943, 6, "II"), (4, 0)), ((1943, 7, "I"), (0, 0)),
        )
        for when, (main, north) in scenarios:
            with self.subTest(when=when):
                for command in ("nord", "mitte", "sud"):
                    self.assertEqual(german_lp_issue(*when, command), main)
                self.assertEqual(german_lp_issue(*when, "norwegen"), north)
        self.assertEqual(german_lp_pool(1941, 10, "I", "nord"), "nord")
        self.assertEqual(german_lp_pool(1941, 10, "II", "mitte"), german_lp_pool(1941, 10, "II", "sud"))
        self.assertNotEqual(german_lp_pool(1942, 5, "I", "nord"), german_lp_pool(1942, 5, "I", "norwegen"))

    def test_fuel_capture_uses_parent_roll_and_waits_for_the_owning_turn(self):
        ledger = ResourceLedger({})
        sender = ("axis", "germany", self.site)
        winner = ("allied", "soviet union", self.site)
        ledger.fuel[sender] = 41
        ledger.base_stores["axis", self.site, (1941, 6)] = 6
        roll = DiceService().roll("1D10", manual_faces=[5], purpose="Fixture port capture")
        ledger.observe({"kind": "move", "action_id": "captured", "ownership_changes": [
            {"key": self.site, "before": "axis", "after": "allied",
             "stock_capture": {"nation": "soviet union", "roll": roll, "ready_turn": 2}},
        ]})
        self.assertNotIn(sender, ledger.fuel)
        self.assertFalse(ledger.base_stores)
        self.assertEqual(ledger.fuel_held[2, winner], 20)
        ledger.release(2, "axis")
        self.assertNotIn(winner, ledger.fuel)
        ledger.release(2, "allied")
        self.assertEqual(ledger.fuel[winner], 20)

    def receipt(self, *, lp=3, gsp="4", side="axis", nation="germany"):
        return {"kind": "supply_logistics", "payload": {"operation": "receipt", "side": side,
                "nation": nation, "hex_key": self.site, "player_turn": [2, 0], "lp_thirds": lp, "gsp": gsp}}

    def transaction(self, operation, **kwargs):
        row = {"operation": operation, "side": "axis", "nation": "germany", "site": list(self.site),
               "window": [2, 0, "initial_administration"], "lp_thirds": 0, "gsp": "0",
               "ruling": "Reviewed test source and route.", **kwargs}
        return {"kind": RESOURCE_EVENT, "payload": validate_resource_event(row, tuple)}

    def test_resource_ledger_freight_ratings_availability_and_terminal_hold(self):
        self.assertEqual(freight_sp(5, 3), Fraction(39, 4))
        self.assertEqual([air_lp_capacity(x) for x in (5, 6, 12, 15, 21)], [0, 1, 2, 3, 4])
        move = self.transaction("rail", lp_thirds=3, gsp="1", window=[2, 0, "movement_ground_and_air"],
                                path=[list(self.site), list(self.destination)], gauge="standard",
                                capacity_nation="germany", capacity_sp="21/4", capacity_networks=["germany"] * 2,
                                capacity_charges=["germany"], delay_lp=True)
        prefix = [self.receipt(), move]
        key = ("axis", "germany", self.destination)
        ledger = supply_balances(prefix, resource_ledger=True)
        self.assertEqual(ledger.stock[key], (0, 1))
        self.assertEqual(ledger.holds[(3, key)], 3)
        self.assertEqual(air_supply_available(prefix, "axis", "germany", "", self.destination, [2, 0], "gsp"), 1)
        self.assertEqual(air_supply_available(prefix, "axis", "germany", "", self.destination, [2, 0], "lp"), 0)
        advance = {"kind": "turn_advance", "payload": {"after_turn": {
            "game_turn": 3, "side_order": ["axis", "allied"], "player_turn_index": 0}}}
        self.assertEqual(supply_balances([*prefix, advance])[key], (3, 1))
        ferry = {"kind": "water_cargo", "payload": {"side": "axis", "nation": "germany", "origin": self.site,
                 "destination": self.destination, "lp_thirds": 1, "gsp": "1", "convert_lp": True}}
        self.assertEqual(supply_balances([self.receipt(), ferry])[key], (0, 8))

    def test_resource_ledger_capture_rounds_and_credits_only_in_next_initial(self):
        original = self.receipt(lp=5, gsp="17/2", side="allied", nation="soviet union")
        old = ("allied", "soviet union", self.site)
        new = ("axis", "germany", self.site)
        roll = DiceService().roll("1D10", manual_faces=[5], purpose="Test capture")
        combat = {"kind": "combat_retreat", "action_id": "retreat", "payload": {"ownership_changes": [
            {"key": list(self.site), "before": "allied", "after": "axis",
             "stock_capture": {"nation": "germany", "ready_turn": 3, "roll": roll}}]}}
        self.assertEqual(supply_balances([original])[old], (5, Fraction(17, 2)))
        result = supply_balances([original, combat], resource_ledger=True)
        self.assertNotIn(old, result.stock)
        self.assertEqual(result.captured[(3, new)], (2, 4))
        other = {"kind": "turn_advance", "payload": {"after_turn": {
            "game_turn": 3, "side_order": ["allied", "axis"], "player_turn_index": 0}}}
        own = {"kind": "turn_advance", "payload": {"after_turn": {
            "game_turn": 3, "side_order": ["allied", "axis"], "player_turn_index": 1}}}
        self.assertNotIn(new, supply_balances([original, combat, other]))
        self.assertEqual(supply_balances([original, combat, other, own])[new], (2, 4))
        combat["payload"]["ownership_changes"][0]["stock_capture"]["roll"] = None
        self.assertEqual(supply_balances([original, combat, own])[new], (5, Fraction(17, 2)))

    def test_resource_ledger_period_limits_and_service_costs(self):
        generate = self.transaction("produce", gsp="5", month=[1941, 7], isolated_units=["unit"])
        with self.assertRaisesRegex(ValueError, "monthly|month's"):
            supply_balances([generate, generate])
        oneoff = self.transaction("produce", gsp="1", side="allied", nation="united kingdom",
                                  month=[1941, 7], isolated_units=["unit"])
        with self.assertRaisesRegex(ValueError, "One-off"):
            supply_balances([oneoff, oneoff])
        base = self.transaction("allowance", nation="italy", lp_thirds=1, month=[1942, 6], issue="I")
        extra = self.transaction("allowance", nation="italy", lp_thirds=1, month=[1942, 6], issue="I")
        self.assertEqual(next(iter(supply_balances([base, extra]).values())), (2, 0))
        with self.assertRaisesRegex(ValueError, "already been drawn"):
            supply_balances([base, extra, self.transaction("allowance", nation="italy", lp_thirds=1,
                                                         month=[1942, 6], issue="II")])
        costs = [{"code": "F", "wings": "1/2"}, {"code": "T", "wings": "1"}]
        self.assertEqual(provision_cost("air", costs), Fraction(5, 2))
        self.assertEqual(provision_cost("naval", [{"code": "DD"}, {"code": "TBF"}, {"code": "DEF"}]), Fraction(5, 3))
        paid = self.transaction("provision", gsp="5/2", service="air", units=["f", "t"], service_loads=costs)
        self.assertEqual(supply_balances([self.receipt(), paid])[("axis", "germany", self.site)], (3, Fraction(3, 2)))
        with self.assertRaisesRegex(ValueError, "already received"):
            supply_balances([self.receipt(), paid, paid])


class TerminalSupplyTests(unittest.TestCase):
    def test_two_turn_terminal_loss_uses_capture_even_after_recapture(self):
        site = ["Map 5", "HP-A", 10, 40]
        state = {"origin": site, "side": "axis"}
        begin = {"kind": TERMINAL_TRANSIT, "payload": {"operation": "start", "counter_changes": [{"unit_id": "st"}]}}
        capture = {"kind": "ownership_ruling", "payload": {"ownership_changes": [{"key": site, "after": "allied"}]}}
        recapture = {"kind": "ownership_ruling", "payload": {"ownership_changes": [{"key": site, "after": "axis"}]}}
        self.assertFalse(terminal_origin_lost([capture, recapture, begin], "st", state))
        self.assertTrue(terminal_origin_lost([begin, capture, recapture], "st", state))

    def test_distribution_moving_terminal_and_front_command_loss_limits(self):
        window = (4, 0)
        ledger = DistributionLedger()
        for index in range(3):
            ledger.assign(window, "st", army=f"army{index}", corps=f"corps{index}")
        ledger.assign(window, "st", army="army2", corps="corps2", offensive=True, offensive_army_limit=1)
        with self.assertRaisesRegex(ValueError, "Offensive Supply Army HQ limit"):
            ledger.assign(window, "st", army="army0", offensive=True, offensive_army_limit=1)
        overseas = DistributionLedger()
        for corps in ("one", "two"):
            overseas.assign(window, "st", army="army", corps=corps, army_limit=1, offensive=True, offensive_corps_limit=2)
        with self.assertRaisesRegex(ValueError, "Offensive Supply Corps HQ limit"):
            overseas.assign(window, "st", army="army", corps="three", army_limit=1, offensive=True, offensive_corps_limit=2)

        continental = DistributionLedger()
        for index in range(4):
            continental.assign(window, "st", army="army", corps=f"corps{index}")
        with self.assertRaisesRegex(ValueError, "at most four Corps HQs"):
            continental.assign(window, "st", army="army", corps="fifth")

        recipients = DistributionLedger()
        for index in range(4):
            recipients.assign(window, "st", army="army", corps="corps", offensive=True,
                              recipient=("Map 5", "HP-A", 10, index))
        with self.assertRaisesRegex(ValueError, "at most four hexes"):
            recipients.assign(window, "st", army="army", corps="corps", offensive=True,
                              recipient=("Map 5", "HP-A", 10, 4))

        group = {"kind": "supply_logistics", "payload": {
            "army_group_id": "front", "army_group_role": "front", "terminal_id": "st", "player_turn": [4, 0]}}
        loss = {"kind": "combat_losses", "payload": {
            "before_turn": {"game_turn": 4, "player_turn_index": 0},
            "counter_changes": [{"unit_id": "front", "before": {"unit_id": "front"}, "after": None}]}}
        self.assertEqual(front_command_state([group], [4, 0]), ({"st": "front"}, {}))
        general = {"kind": "supply_logistics", "payload": {**group["payload"], "operation": "hq_general"}}
        self.assertEqual(front_command_state([general], [4, 0]), ({"st": "front"}, {}))
        self.assertEqual(front_command_state([group, loss], [4, 1]), ({}, {"st": "front"}))
        self.assertEqual(front_command_state([group, loss], [5, 0]), ({}, {}))
        self.assertIsNone(front_command_effect({"terminal_id": "st", "army_group_id": "front"}, {"st": "front"}, {}))
        self.assertEqual(front_command_effect({"terminal_id": "st"}, {"st": "front"}, {})[0], "15.N.2.a")
        self.assertEqual(front_command_effect({"terminal_id": "st", "army_group_id": "front"}, {}, {"st": "front"})[0],
                         "15.N.2.b")

    def test_distribution_german_rear_capacity_and_paid_terminal_identity_after_movement(self):
        context = {"nation": "germany", "side": "axis", "hex_key": ["Map 5", "HP-A", 10, 40],
                   "player_turn": [1, 0], "terminal_id": "st", "army_group_id": "rear", "army_group_role": "rear_bonus"}

        def row(operation, **fields):
            return {"kind": "supply_logistics", "payload": {**context, "operation": operation, **fields}}

        history = [row("receipt", lp_thirds=5, gsp="0"), *(row("army_lp", army_id=f"army{n}") for n in range(4))]
        self.assertEqual(next(iter(supply_balances(history).values())), (1, 0))
        with self.assertRaisesRegex(ValueError, "four Army"):
            supply_balances([*history, row("army_lp", army_id="fifth")])
        moved = ["Map 5", "HP-A", 11, 40]
        delivery = dict(hex_key=moved, army_id="army0", counter_changes=[{"after": {"hex_key": moved}}])
        with self.assertRaisesRegex(ValueError, "current LP allocation"):
            supply_balances([*history, row("hq_offensive", **delivery, terminal_id="replacement")])
        self.assertEqual(supply_balances([*history, row("hq_offensive", **delivery)])[("axis", "germany", tuple(moved))], (0, 0))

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
        river = {**OPEN, "waterway": "Major River"}
        self.assertEqual(msr_step_cost(["Clear"], "G", "C", river, []), (4, ""))
        self.assertIsNone(msr_step_cost(["Clear"], "G", "C", river, ["Tarmac Road"])[0])
        self.assertEqual(msr_step_cost(["Clear"], "G", "C", river, ["Tarmac Road"], bridged=True), (1, ""))
        self.assertEqual(msr_step_cost(["Swamp"], "P", "C", river, [], flooding=True, flooded_river=True),
                         (Fraction(11), ""))
        self.assertEqual(msr_step_cost(["Swamp"], "P", "C", river, ["Tarmac Road"], bridged=True,
                                       flooding=True, flooded_river=True), (1, ""))
        self.assertEqual(msr_step_cost(["Swamp"], "P", "C", river, ["Metalled Road"], bridged=True,
                                       flooding=True, flooded_river=True, passing_zoi="Reduced"),
                         (Fraction(9, 2), ""))
        wadi = {**OPEN, "waterway": "Wadi"}
        self.assertEqual(msr_step_cost(["Desert"], "G", "C", wadi, []), (Fraction(7, 2), ""))
        self.assertEqual(msr_step_cost(["Woods", "Hills"], "G", "C", OPEN, []), (2, ""))
        self.assertEqual(msr_step_cost(["Woods"], "G", "C", OPEN, [], arctic=True), (4, ""))
        self.assertEqual(msr_step_cost(["Woods"], "G", "C", OPEN, ["Track"], arctic=True), (1, ""))
        self.assertEqual(msr_step_cost(["Woods"], "P", "C", OPEN, ["Track"], arctic=True), (6, ""))
        self.assertEqual(msr_step_cost(["Clear"], "G", "F", OPEN, [], arctic=True), (1, ""))
        self.assertEqual(msr_step_cost(["Steppe"], "G", "F", OPEN, [], arctic=True), (Fraction(3, 2), ""))
        self.assertEqual(msr_step_cost(["Woods"], "G", "C", river, [], arctic=True), (7, ""))
        self.assertEqual(msr_step_cost(["Lakes"], "G", "F", OPEN, [], frozen_tier=2), (1, ""))

    def test_rsr_freezing_budget_and_own_zoi_gate(self):
        self.assertEqual(rsr_step_cost(0, "C"), 1)
        self.assertEqual(rsr_step_cost(1, "F"), 4)
        self.assertIsNone(rsr_step_cost(0, None))
        self.assertEqual(rsr_zoi_permission("Full", Fraction(1, 2)), "blocked")
        self.assertEqual(rsr_zoi_permission("Full", 1), "allowed")
        self.assertEqual(rsr_zoi_permission("Reduced", Fraction(1, 4)), "allowed")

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
