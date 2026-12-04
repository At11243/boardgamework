import unittest
from fractions import Fraction

from rules.engineering import (ENGINEERING_EVENT, arko_strength, campaign_road_links, road_stage_cost,
                               road_stages, validate_project_history, work_rate, facility_remaining_capacity,
                               naval_facility_works, production_hits, slave_labour_allowance)
from rules.infrastructure_strike import port_damage_history
from rules.rail import RailState


class EngineeringRulesTests(unittest.TestCase):
    site = ("Map 2", "Test", 1, 1)
    end = ("Map 2", "Test", 2, 1)
    line = "High Capacity Railway"

    def project(self, operation, **fields):
        return {"kind": ENGINEERING_EVENT, "payload": {"site": list(self.site), "end": list(self.end), "side": "axis",
                                                       "window": [1, 0, "movement_ground_and_air"],
                                                       "operation": operation, **fields}}

    def turn(self, game_turn, index=0):
        return {"at_game_turn_start": False, "side_order": ["axis", "allied"],
                "game_turn": game_turn, "player_turn_index": index}

    def test_engineer_size_and_weather_keep_exact_costs(self):
        self.assertEqual(work_rate(3, 2, "G", False), Fraction(3, 2))
        self.assertEqual(work_rate(12, 1, "S", True, flood=True), 144)
        self.assertEqual(work_rate(4, Fraction(1, 2), "S", True, mud_exempt=True), 16)
        self.assertEqual(work_rate(2, 1, "G", False, freezing=True), 8)

    def test_road_rounding_upgrade_order_and_transport_overlay(self):
        self.assertEqual(road_stage_cost("Clear", "Hills", vegetation="Woods", edge_vegetation="Woods",
                                         river="Major River"), 26)
        self.assertEqual(road_stage_cost("Clear", "None", river="Minor River", existing_bridge=True), 3)
        initial = self.project("register_road", stage="Track")
        upgrade = self.project("upgrade_road", stage="Gravel Road")
        with self.assertRaisesRegex(ValueError, "one stage"):
            validate_project_history([initial, self.project("upgrade_road", stage="Tarmac Road")])
        validate_project_history([initial, upgrade])
        self.assertEqual(campaign_road_links(road_stages([initial, upgrade]), self.end, self.site,
                                             ["Tarmac Road", self.line]), [self.line, "Gravel Road"])

    def test_rail_bridge_repair_and_reconnect_wait_for_owning_turn(self):
        bridge = {"bridge_class": "minor", "rail_lines": [self.line]}
        damaged = self.project("review_bridge", **bridge, hits=1, connected=False)
        repaired = self.project("repair_bridge", **bridge, hits=0, connected=False, prior_hits=1, prior_connected=False)
        restored = self.project("reconnect_bridge", **bridge, hits=0, connected=True, prior_hits=0, prior_connected=False,
                                available_hits=1, available_connected=False)
        records = [damaged, repaired, restored]
        validate_project_history(records)
        use = lambda events, turn: RailState(events, turn).use(self.site, self.end, self.line, crossing="river")
        self.assertIn("destroyed", use(records, self.turn(1)).movement)
        self.assertIn("reconnected", use(records[:-1], self.turn(2)).movement)
        self.assertFalse(use(records, self.turn(2)).movement)
        with self.assertRaisesRegex(ValueError, "previous condition"):
            validate_project_history([damaged, restored])

    def test_port_demolition_and_next_game_turn_repair(self):
        events = [self.project("demolish_port"),
                  {"kind": "port_repair", "payload": {"site": list(self.site), "window": [1, 0, "movement_ground_and_air"],
                                                      "mp": 8, "rate": 8}}]
        ledger = port_damage_history(events)
        self.assertEqual(ledger.military_capacity(self.site, 1, 6), 5)
        self.assertEqual(ledger.demolition_cargo_loss(self.site, 1), 4)
        self.assertEqual(ledger.military_capacity(self.site, 2, 6), 6)
        self.assertEqual(ledger.demolition_cargo_loss(self.site, 2), 0)

    def test_german_arko_strength_must_match_ob_chart(self):
        for defender in range(3, 7):
            self.assertEqual(arko_strength([(1, 2)] * (6 - defender) + [(2, 2)] * (defender - 3)), (6, defender))
        with self.assertRaisesRegex(ValueError, "three eligible"):
            arko_strength([(3, 3), (1, 2), (1, 2)])

    def test_naval_facility_damage_is_separate_and_repairs_mature_next_game_turn(self):
        target = {"facility": "Naval dockyard"}
        events = [self.project("review_naval_facility", **target, capacity=[6, 0], facility_hits=4),
                  self.project("demolish_naval_facility", **target),
                  self.project("repair_naval_facility", **target)]
        ledger = naval_facility_works(events)
        self.assertEqual(facility_remaining_capacity(ledger[self.site, "Naval dockyard"], 1), (Fraction(3, 5), 0))
        self.assertEqual(facility_remaining_capacity(ledger[self.site, "Naval dockyard"], 2), (1, 0))
        self.assertEqual(port_damage_history(events).military_capacity(self.site, 1, 6), 6)

    def test_factory_half_repair_and_slave_labour_allowance(self):
        damage = self.project("record_factory_hits", factory_ids=["factory"], factory_hits=1)
        half = self.project("repair_factory", factory_ids=["factory"], factory_work=[1])
        self.assertEqual(production_hits([damage, half], "factory"), 1)
        self.assertEqual(production_hits([damage, half, half], "factory"), 0)
        work = self.project("build_airfield", labour="slave")
        self.assertEqual(slave_labour_allowance([work, work], 1, "axis"), 2)
        self.assertEqual(slave_labour_allowance([work], 2, "axis"), 0)
