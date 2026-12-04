"""Synthetic nations: team setup tests do not assume a political allegiance roster."""
import copy
import unittest
from rules.sides import default_setup, validate_setup, balanced_assignments, count_placed_nations
from rules.campaign_identity import CampaignIdentity, IDENTITY_REVIEW, relation, validate_identity_review


def roster():
    return [{"nation_id": f"{side}-{i}", "name": f"{side} nation {i}", "allegiance": side,
             "aliases": [f"{side} alias {i}"]}
            for side in ("axis", "allied", "neutral") for i in range(3)]


def team_setup(axis=1, allied=1):
    setup = default_setup(roster())
    setup["mode"] = "pass_and_play"
    for side, count in (("axis", axis), ("allied", allied)):
        setup["players"][side] = [{"player_id": f"{side}-{i}", "name": f"Player {side} {i}", "controller": "human"}
                                   for i in range(1, count + 1)]
    setup["assignments"] = balanced_assignments(setup["nations"], setup["players"], {})
    return setup


class SideSetupTests(unittest.TestCase):
    def test_dated_entry_assigns_the_receiving_team_controller(self):
        setup = team_setup(2, 2)
        review = {"operation": "allegiance", "nation": "neutral-0", "window": [3, 1],
                  "side": "allied", "player_id": "allied-2", "source": "Reviewed scenario ruling",
                  "ruling": "Nation enters on the second Player Turn."}
        entries = [{"kind": IDENTITY_REVIEW, "payload": validate_identity_review(review)}]
        definition = {"nationality": "Neutral Alias 0", "review_status": "Verified", "counter_category": "Air unit"}
        before = CampaignIdentity(setup, entries, (3, 0)).force(definition)
        active = CampaignIdentity(setup, entries, (3, 1)).force(definition)
        self.assertEqual((before.side, before.player_id), ("neutral", None))
        self.assertEqual((active.side, active.player_id), ("allied", "allied-2"))
        self.assertEqual(relation("axis", active.side), "enemy")
        self.assertEqual(relation("axis", before.side), "neutral")
        self.assertEqual(relation("axis", None), "unknown")
        entries[0]["payload"]["player_id"] = None
        unassigned = CampaignIdentity(setup, entries, (3, 1))
        self.assertIn("receiving team", unassigned.control_issue("neutral-0"))

    def test_contingent_nationality_and_active_face_are_independent(self):
        from game.nation_roster import initial_roster
        model = CampaignIdentity(default_setup(initial_roster()), [], (1, 0))
        definition = {"nationality": "Free Polish", "review_status": "Verified", "counter_category": "Ground unit",
                      "unit_type": "Infantry", "unit_size": "Division", "service": "Army",
                      "ground": {"back": {"unit_type_override": "Light Infantry"}},
                      "faces": {"back": {"unit_size_override": "Brigade"}}}
        force = model.force(definition, face="back")
        self.assertEqual((force.nation, force.contingent, force.side), ("poland", "uk", "allied"))
        self.assertEqual((force.service, force.unit_type, force.size), ("Army", "Light Infantry", "Brigade"))
        self.assertIsNone(model.force({**definition, "review_status": "In progress"}).unit_type)
        self.assertIsNone(model.force({**definition, "nationality": "Inter Allied"}).contingent)

    def test_armistice_access_rulings_respect_mode_expiry_and_foreign_ownership(self):
        from game.nation_roster import initial_roster
        setup = default_setup(initial_roster())
        key = ("Map 5", "HP-A", 8, 45)
        records = [{"kind": "national_surrender", "payload": {"nation": "finland", "nation_name": "Finland",
                    "window": [40, 0, "initial_administration"], "terms": {"policy": "finnish_armistice"}}},
                   {"kind": IDENTITY_REVIEW, "payload": validate_identity_review({"operation": "access",
                    "window": [40, 1], "nation": "ussr", "mode": "ground", "allowed": True,
                    "key": list(key), "source": "Reviewed scenario terms", "ruling": "Designated crossing only."})}]
        before = CampaignIdentity(setup, records, (39, 1))
        self.assertEqual(before.side("finland"), "axis")
        active = CampaignIdentity(setup, records, (40, 1))
        self.assertEqual((active.side("finland"), active.controller("finland")), ("neutral", None))
        self.assertEqual(active.neutral_access("ussr", key, "Finland", "axis", "ground"), "open")
        self.assertEqual(active.neutral_access("ussr", key, "Finland", "axis", "air"), "blocked")
        self.assertEqual(active.neutral_access("ussr", key, "Finland", "allied", "air"), "open")
        self.assertEqual(active.neutral_access("ussr", key, None, None, "ground"), "unknown")
        expired = CampaignIdentity(setup, records, (41, 0))
        self.assertEqual(expired.neutral_access("ussr", key, "Finland", "axis", "ground"), "blocked")
        peace = {"kind": "romanian_defection", "payload": {"operation": "peace", "result": "surrendered",
                 "window": [40, 0, "turn_start"]}}
        surrendered = CampaignIdentity(setup, [peace], (40, -1))
        self.assertEqual(surrendered.side("romania"), "neutral")
        self.assertEqual(surrendered.neutral_access("germany", key, "Romania", "axis", "ground"), "open")

    def test_local_chart_roster_caps_count_nations_not_inter_allied_pool(self):
        from game.nation_roster import initial_roster
        from rules.sides import max_team_size
        nations = initial_roster()
        self.assertEqual(max_team_size(nations, "axis"), 8)
        self.assertEqual(max_team_size(nations, "allied"), 10)
        self.assertEqual(validate_setup(default_setup(nations)), default_setup(nations))
        self.assertFalse(any(n["allegiance"] == "neutral" for n in nations))
    def test_default_one_player_per_side_and_neutral_unowned(self):
        setup = default_setup(roster())
        self.assertEqual(setup["mode"], "two_player")
        self.assertEqual(len(setup["players"]["axis"]), 1)
        self.assertEqual(len(setup["players"]["allied"]), 1)
        self.assertNotIn("neutral-0", setup["assignments"])
        self.assertEqual(validate_setup(setup), setup)

    def test_asymmetric_and_maximum_teams(self):
        for axis, allied in ((2, 1), (1, 3), (3, 3)):
            setup = team_setup(axis, allied)
            self.assertEqual(validate_setup(setup), setup)
        setup = team_setup(3, 3)
        setup["players"]["axis"].append({"player_id": "extra", "name": "Extra", "controller": "human"})
        with self.assertRaises(ValueError):
            validate_setup(setup)

    def test_balancing_counts_instances_and_does_not_split_nations(self):
        setup = team_setup(2, 1)
        counts = {"axis-0": 100, "axis-1": 60, "axis-2": 40}
        assignments = balanced_assignments(setup["nations"], setup["players"], counts)
        self.assertNotEqual(assignments["axis-0"], assignments["axis-1"])
        self.assertEqual(assignments["axis-1"], assignments["axis-2"])
        self.assertEqual(assignments, balanced_assignments(setup["nations"], setup["players"], counts))

    def test_verified_nationality_alias_counts_and_unknowns(self):
        units = {"one": {"type_id": "known"}, "two": {"type_id": "known"},
                 "three": {"type_id": "missing"}, "four": {"type_id": "draft"},
                 "five": {"type_id": "blank"}}
        definitions = {"known": {"review_status": "Verified", "nationality": "  AXIS ALIAS 0 "},
                       "draft": {"review_status": "In progress", "nationality": "axis alias 0"},
                       "blank": {"review_status": "Verified", "nationality": "Unknown"}}
        counts, unknown = count_placed_nations(units, definitions, roster())
        self.assertEqual(counts["axis-0"], 2)
        self.assertEqual(set(unknown), {"three", "four", "five"})

    def test_ai_and_two_player_modes_reject_multiplayer(self):
        setup = team_setup(2, 1)
        setup["mode"] = "two_player"
        with self.assertRaises(ValueError):
            validate_setup(setup)
        setup = default_setup(roster())
        setup["mode"] = "ai"
        setup["players"]["allied"][0]["controller"] = "ai"
        self.assertEqual(validate_setup(setup), setup)
        setup["players"]["axis"][0]["controller"] = "ai"
        with self.assertRaises(ValueError):
            validate_setup(setup)

    def test_reject_missing_cross_side_and_ambiguous_assignments(self):
        for change in (
            lambda s: s["assignments"].pop("axis-0"),
            lambda s: s["assignments"].update({"axis-0": "allied-1"}),
            lambda s: s["assignments"].update({"neutral-0": "axis-1"}),
            lambda s: s["nations"][0]["aliases"].append(s["nations"][1]["name"]),
        ):
            setup = default_setup(roster())
            change(setup)
            with self.assertRaises(ValueError):
                validate_setup(setup)

    def test_unknown_fields_and_inputs_are_preserved(self):
        setup = default_setup(roster())
        setup["future"] = {"keep": True}
        setup["nations"][0]["future"] = 42
        before = copy.deepcopy(setup)
        restored = validate_setup(setup)
        self.assertEqual(restored, before)
        restored["future"]["keep"] = False
        self.assertEqual(setup, before)
