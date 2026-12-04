"""Air Return range, accounting and cleanup boundaries."""
import unittest

from rules.naval_intelligence import NavalIntelligenceContacts
from rules.turn_handoff import return_reach, validate_end_review, validate_handoff_history
from rules.turn_sequence import PLAYER_TURN_SUBSTEPS, advance_turn_state, default_turn_state


class TurnHandoffTests(unittest.TestCase):
    def sample(self, phase):
        state = default_turn_state()
        state.update(at_game_turn_start=False, substep_index=next(
            index for index, step in enumerate(PLAYER_TURN_SUBSTEPS) if step["substep_id"] == phase))
        return state

    def test_recorded_mission_band_sets_return_reach(self):
        self.assertEqual(return_reach({"range": "8", "distance": 2, "extended": True}), 8)
        self.assertEqual(return_reach({"range": "8", "distance": 10, "extended": True}), 12)
        self.assertEqual(return_reach({"range": "8", "distance": 10, "extended": False}), 16)

    def test_history_requires_closure_of_the_roster(self):
        before = self.sample("pursuit_movement")
        air_return = advance_turn_state(before)
        begin = {"kind": "turn_advance", "payload": {
            "before_turn": before, "after_turn": air_return, "air_return_roster": {"plane": {"source": "sortie", "side": "axis"}},
        }}
        end = {"kind": "turn_advance", "payload": {"before_turn": air_return, "after_turn": advance_turn_state(air_return)}}
        with self.assertRaisesRegex(ValueError, "outstanding flights"):
            validate_handoff_history([begin, end])
        recovery = {"kind": "air_recovery", "payload": {
            "window": [before["game_turn"], 0, "air_return"], "unit_id": "plane", "source": "sortie", "side": "axis",
        }}
        validate_handoff_history([begin, recovery, end])
        with self.assertRaisesRegex(ValueError, "outstanding aircraft"):
            validate_handoff_history([begin, recovery, recovery, end])

    def test_turn_end_expires_only_nonphasing_nim(self):
        before = self.sample("end_player_turn")
        before.update(game_turn=2)
        after = advance_turn_state(before)
        intel = NavalIntelligenceContacts()
        intel.searches = {"own": {"side": "axis", "window": [2, 0, "initial_administration"]},
                          "enemy": {"side": "allied", "window": [1, 1, "initial_administration"]}}
        intel.contacts = {("axis", "enemy fleet"): "own", ("allied", "own fleet"): "enemy"}
        self.assertTrue(intel.spotted([2, 0], "allied", "own fleet"))
        intel.apply({"kind": "turn_advance", "payload": {"before_turn": before, "after_turn": after}})
        self.assertFalse(intel.spotted([2, 1], "allied", "own fleet"))
        self.assertTrue(intel.spotted([2, 1], "axis", "enemy fleet"))

    def test_history_accepts_legacy_handoff_then_requires_its_review_reference(self):
        closing = self.sample("end_player_turn")
        window = [closing["game_turn"], 0, "end_player_turn"]
        opened = {"kind": "turn_handoff_opened", "payload": {"window": window, "roster": {}}}
        review = {"kind": "turn_end_review", "action_id": "review", "payload": {"window": window}}
        after = {"kind": "turn_advance", "payload": {"before_turn": closing, "after_turn": advance_turn_state(closing)}}
        validate_handoff_history([after])
        with self.assertRaisesRegex(ValueError, "latest accounting review"):
            validate_handoff_history([opened, review, after])
        after["payload"]["end_turn_review"] = "review"
        validate_handoff_history([opened, review, after])

    def test_replacement_manifest_cannot_duplicate_a_casualty(self):
        row = {"window": [2, 0, "end_player_turn"], "side": "axis", "ruling": "Reviewed.",
               "losses": [["air", "event", "plane"]], "expiring_searches": []}
        self.assertEqual(validate_end_review(row), row)
        with self.assertRaisesRegex(ValueError, "distinct casualty"):
            validate_end_review({**row, "losses": row["losses"] * 2})
