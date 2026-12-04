"""Movement timing, alternate air order and air-spotting result boundaries."""
import unittest

from game.naval_air_spotting import contacts
from rules.dice import DiceService
from rules.movement_sequence import AIR, NAVAL, RAIDS, SPOTTING, MovementOrders, opposite
from rules.naval_air_spotting import AIR_SPOTTING, require_attempt, validate_air_spotting


class MovementOrdersTests(unittest.TestCase):
    def order(self, state, operation, side, **details):
        row = {"operation": operation, "side": side, **details}
        state.apply(row)
        return row

    def test_random_air_order_waits_for_both_and_alternates_until_exhaustion(self):
        state = MovementOrders(AIR, "axis", random=True)
        for side, count in (("axis", 3), ("allied", 2)):
            for index in range(count):
                mission = f"{side}{index}"
                self.order(state, "declare", side, mission=mission, aircraft=[mission])
            self.order(state, "seal", side)
        with self.assertRaisesRegex(ValueError, "side whose sortie"):
            state.resolve("allied0")
        self.order(state, "coin", "axis", call="heads", face="tails")
        self.assertEqual(state.next_sortie, "allied")
        with self.assertRaises(ValueError):
            state.resolve("axis0")
        for mission in ("allied1", "axis2", "allied0", "axis0", "axis1"):
            state.resolve(mission)
        for side in state.sides:
            self.order(state, "finish", side)

    def test_raid_defenses_lock_before_resolution_and_first_attacker_can_defend(self):
        state = MovementOrders(RAIDS, "allied")
        for side in state.sides:
            attacker, defender = f"{side} flight", opposite(side)
            self.order(state, "declare", side, mission=attacker, aircraft=[attacker])
            self.order(state, "seal", side)
            with self.assertRaisesRegex(ValueError, "every declared raid"):
                self.order(state, "ready", defender)
            self.order(state, "defend", defender, mission=attacker, defense={"interceptions": {attacker: defender}})
            self.order(state, "ready", defender)
            with self.assertRaisesRegex(ValueError, "after the attacking side"):
                self.order(state, "defend", defender, mission=attacker, defense={"interceptions": {}})
            state.resolve(attacker)
            self.order(state, "finish", side)

    def test_cooperation_is_available_to_non_mover_even_after_own_segment(self):
        state = MovementOrders(NAVAL, "axis")
        with self.assertRaisesRegex(ValueError, "non-moving"):
            self.order(state, "review", "axis", flew=True, aircraft=["a"], launched=["a"])
        self.order(state, "review", "allied", flew=True, aircraft=["b"], launched=["b"])
        self.order(state, "finish", "axis")
        self.order(state, "review", "axis", flew=True, aircraft=["a"], launched=["a"])
        self.order(state, "finish", "allied")
        with self.assertRaises(ValueError):
            self.order(state, "review", "axis", flew=True, aircraft=["a"], launched=["a"])


class AirSpottingTests(unittest.TestCase):
    def result(self, **fields):
        row = {"window": [2, 1, SPOTTING], "side": "allied", "site": [1, 2], "zone": "B",
               "aircraft": "plane", "target": "task", "groups": ["task"], "ruling": "Reviewed route and defenses.",
               "band": "extended", "range": "8", "size": "1", "distances": {"A": 7, "B": 10},
               "port": False, "patrol": None, "defense": 0,
               "roll": DiceService().roll("1D10", purpose="Spotting", manual_faces=[8])}
        return validate_air_spotting({**row, **fields})

    def test_area_band_range_drms_and_attempt_limits(self):
        row = self.result()
        self.assertEqual((row["modifier"], row["result"], row["coverage"]), (0, "S", ["A", "B"]))
        self.assertFalse(self.result(defense=-1)["spotted"])
        with self.assertRaisesRegex(ValueError, "two hexes"):
            self.result(distances={"B": 11})
        with self.assertRaisesRegex(ValueError, "already made"):
            require_attempt([row], row)
        port = self.result(port=True)
        with self.assertRaisesRegex(ValueError, "one port"):
            require_attempt([port], {**port, "target": "other port"})

    def test_patrol_surface_port_and_disrupted_spotting(self):
        patrol = {"center": "A", "zones": ["A", "B"], "cleared": True}
        wing = self.result(patrol=patrol)
        self.assertEqual(wing["result"], "F*")
        self.assertTrue(wing["spotted"])
        self.assertTrue(self.result(patrol=patrol, port=True)["spotted"])
        self.assertFalse(self.result(patrol=patrol, port=True, size="1/2")["spotted"])
        self.assertFalse(self.result(patrol={**patrol, "cleared": False}, roll=None)["spotted"])
        require_attempt([wing], {**wing, "zone": "A"})
        sq = self.result(patrol=patrol, size="1/2")
        with self.assertRaises(ValueError):
            require_attempt([sq], {**sq, "zone": "A"})

    def test_contact_expires_on_leaving_coverage_even_if_group_returns(self):
        row = self.result(port=True)
        entries = [{"kind": AIR_SPOTTING, "payload": row}]
        self.assertEqual(contacts(entries, [2, 1], "allied"), {"task"})
        trip = {"window": [2, 1, NAVAL], "group_id": "task", "zones": ["B", "C", "B"],
                "after_group": {"zone": "B", "members": ["ship"]}}
        entries.append({"kind": "naval_task_group", "payload": trip})
        self.assertEqual(contacts(entries, [2, 1], "allied"), set())
        self.assertEqual(contacts(entries[:1], [2, 2], "allied"), set())
