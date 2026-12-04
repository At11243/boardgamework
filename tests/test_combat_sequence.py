"""R16a Combat timing and carpet bombing rounding."""
from unittest import TestCase

from rules.combat_sequence import CombatOrders, carpet_factors
from rules.replacements import BRANCHES, combat_credit, loss_disposition


class CombatSequenceTests(TestCase):
    def apply(self, state, op, side, **fields):
        state.apply({"operation": op, "side": side, **fields})

    def test_random_launch_then_phasing_player_orders_resolution(self):
        state = CombatOrders("axis", random=True)
        for side, missions in (("axis", ["a1", "a2"]), ("allied", ["b1", "b2"])):
            for mission in missions:
                self.apply(state, "declare", side, mission=mission, attack_id=mission, mission_kind="cas",
                           loads={mission: "4"}, defense={"interceptions": {}})
            self.apply(state, "seal", side)
        self.apply(state, "coin", "axis", call="heads", face="tails")
        with self.assertRaisesRegex(ValueError, "next eligible"):
            self.apply(state, "launch", "axis", mission="a2")
        for mission, side in (("b1", "allied"), ("a2", "axis"), ("b2", "allied"), ("a1", "axis")):
            with self.assertRaisesRegex(ValueError, "Finish the air launches"):
                state.require_resolution("b1", "axis")
            self.apply(state, "launch", side, mission=mission)
        self.assertEqual(state.require_resolution("a1", "axis")["attack_id"], "a1")
        with self.assertRaisesRegex(ValueError, "phasing player"):
            state.require_resolution("a1", "allied")

    def test_interceptor_cannot_also_fly_a_declared_mission(self):
        state = CombatOrders("allied")
        self.apply(state, "declare", "allied", mission="m1", attack_id="attack", mission_kind="cas",
                   loads={"bomber": "4"}, defense={"interceptions": {"bomber": "fighter"}})
        self.apply(state, "seal", "allied")
        with self.assertRaisesRegex(ValueError, "only fly one mission"):
            self.apply(state, "declare", "axis", mission="m2", attack_id="attack", mission_kind="cas",
                       loads={"fighter": "4"}, defense={"interceptions": {}})

    def test_carpet_bombing_rounds_from_delivered_factors(self):
        self.assertEqual(carpet_factors([{"delivered": "8"}]), 2)
        self.assertEqual(carpet_factors([{"delivered": "10"}], 5), 3)
        self.assertEqual(carpet_factors([{"delivered": "10"}], 6), 2)
        with self.assertRaisesRegex(ValueError, "rounding die"):
            carpet_factors([{"delivered": "8"}], 1)

    def test_isolation_keeps_loss_record_but_excludes_replacement_credit(self):
        entry = {"kind": "combat_losses", "payload": {"replacement_isolation": {"unit": "Isolated"}}}
        disposition = loss_disposition(entry, "unit")
        values = dict.fromkeys(BRANCHES, "0")
        values["infantry"] = "3"
        self.assertFalse(sum(combat_credit(values, "excluded", 3, 1, disposition).values()))
        with self.assertRaises(ValueError):
            combat_credit(values, "standard", 3, 1, disposition)
