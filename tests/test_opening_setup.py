import unittest

from counters.counter_state import restore_units, stack_ids
from game.action_history import append_action, append_event, empty_history, restore_history
from game.history_panel import HistoryPanel
from rules.dice import DiceService
from rules.opening_setup import (
    AIRFIELD_MARKER_ID, on_map_location_id, opening_airbase_capacity, opening_counter, opening_destinations,
    opening_icon_links, opening_location, opening_movement_restriction, opening_port_basing, opening_progress,
    opening_river_basing, opening_seaplane_basing, review_opening,
    fortified_region_result, setup_location_instances, validate_opening_state,
)
from rules.turn_sequence import default_turn_state
from maps.campaign_grid_definitions import barbarossa_grids
from maps.hex_model import printed_hex_number


class OpeningSetupTests(unittest.TestCase):
    def test_fortified_region_success_table_and_saved_history_details(self):
        dice = DiceService()
        expected = [(1, "A", 4, "weaker", "0"), (5, "B", 3, "removed", "1/4"),
                    (5, "C", 6, "weaker", "0"), (6, "C", 7, "stronger", "0")]
        for digit, group, total, outcome, srp in expected:
            with self.subTest(digit=digit, group=group):
                roll = dice.roll("1D10", manual_faces=[digit])
                result = {"entry_id": "fixture", **fortified_region_result(roll, group)}
                self.assertEqual((result["total"], result["outcome"], result["infantry_srp"]), (total, outcome, srp))
                history = empty_history()
                append_event(history, "opening_ur", result, "Fixture fortified region")
                self.assertIn("Success Table", HistoryPanel.event_details(history["entries"][0]))
                self.assertEqual(restore_history(history, {}, tuple, {}), history)
                state = {"stage": "ur", "fortified_regions": {"fixture": result}}
                self.assertIs(validate_opening_state(state), state)
                with self.assertRaises(ValueError):
                    append_event(history, "opening_ur", {**result, "total": total + 1}, "Invalid fixture")

    def test_manual_movement_release_stays_with_the_counter_across_turns(self):
        saved = {"unit_id": "reserve", "type_id": "ground", "name": "Reserve",
                 "image_path": "reserve.png", "hex_key": ["Map 8", "FB-OF", 45, 40],
                 "opening_manual_release": "hungarian_home_reserve"}
        unit = restore_units([saved], tuple, {tuple(saved["hex_key"]): {}})["reserve"]
        turn = default_turn_state()
        self.assertIn("locked", opening_movement_restriction(unit, turn))
        self.assertIn("locked", opening_movement_restriction(unit, {**turn, "month": 7, "half": "I"}))
        self.assertEqual(opening_movement_restriction({"type_id": "ground"}, turn), "")

    def test_named_off_map_locations_restore_ground_occupants(self):
        opening = {"sources": {"axis": {"file": "Axis OB", "edition": "v1.7"}}}
        row = {"source": "axis", "printed_page": 13, "pdf_page": 14, "counter_spec": {"category": "Ground unit"}}
        for kind, name, reference in (("holding", "Oslo", "Norway Holding Box"),
                                      ("strategic", "Bergen Sea Zone", "Barbarossa strategic map")):
            with self.subTest(kind=kind):
                option = {"off_map_id": kind, "off_map_kind": kind, "label": name, "reference": reference}
                location = opening_location(row, option, opening)
                self.assertEqual(location["kind"], kind)
                records = [{"unit_id": "counter", "type_id": "ground", "name": "Counter",
                            "image_path": "ground.png", "hex_key": None, "off_map_location": location,
                            "fixture_note": "preserve me"}]
                units = restore_units(records, tuple, {})
                self.assertEqual(setup_location_instances(location, units, {})[0]["fixture_note"], "preserve me")
                self.assertIsNone(opening_location(row, {**option, "off_map_kind": None}, opening))

    def test_river_setup_uses_combined_limit_independent_of_port_tonnage(self):
        port = {"port": {"type": "Small Port"}, "port_component_verification_source": "printed anchor"}
        rf = {"active_face": "front", "definition": {"unit_type": "River Flotilla", "counter_category": "Naval unit",
                                                    "naval": {"front": {"ship_type": "RF"}}}}
        rsp = {"active_face": "front", "definition": {"unit_type": "River Shipping Points", "counter_category": "Naval unit",
                                                     "naval": {"front": {"ship_type": "RSP", "capacity_code": "2"}}}}
        ship = {"active_face": "front", "definition": {"counter_category": "Naval unit", "review_status": "Verified",
                                                     "naval": {"front": {"ship_type": "BB"}}}}
        self.assertEqual(opening_river_basing(port, [rf, rsp, rsp, ship])[0], "Ready")
        self.assertEqual(opening_river_basing(port, [rf, rf, rsp, rsp])[0], "Review")
        self.assertEqual(opening_river_basing({}, [rf])[0], "Review")
        self.assertEqual(opening_river_basing(port, [{**rsp, "active_face": "back"}])[0], "Review")
        self.assertEqual(opening_port_basing(port, [rf, rsp, ship]), opening_port_basing(port, [ship]))

    def test_reviewed_opening_front_does_not_assign_an_unreviewed_reverse(self):
        type_id = "rsp"
        front = {"status": "Full strength", "printed_size_status": ""}
        definition = {"designation": "RSP", "nationality": "Soviet Union", "service": "Red Navy (VMF)",
                      "counter_category": "Naval unit", "unit_type": "River Shipping Points", "unit_size": "Ship",
                      "review_status": "In progress", "front_image": "one.png", "back_image": "two.png",
                      "back_appearance": "Not yet reviewed", "naval": {"front": {"capacity_code": "1"}},
                      "faces": {"front": front}}
        row = {"unit": "One RSP", "counter_type_id": type_id, "designation": "RSP", "fixed_hex": ["a", "b", 1, 1],
               "printed_hex": "b:0101", "reviewed_starting_front": {"image": "one.png", "evidence": "Physical front"},
               "counter_spec": {"category": "Naval unit", "service": "Red Navy (VMF)", "type": "River Shipping Points",
                                "size": "Ship", "printed_size": "", "status": "Full strength",
                                "ratings": {"capacity_code": "1"}}}
        counter, issue = opening_counter(row, {type_id: definition})
        self.assertFalse(issue)
        self.assertNotIn("face_assignment", counter)
        for changed in ({**row, "starting_face": "back"}, {**row, "reviewed_starting_front": {"image": "other.png"}}):
            self.assertTrue(opening_counter(changed, {type_id: definition})[1])

    def test_flying_boats_use_the_verified_port_and_stay_separate_from_city_aircraft(self):
        key = ("Map 2", "FB-PH", 74, 78)
        definition = {"counter_category": "Air unit", "aircraft": {"front": {"capacity_code": "FLS"}}}
        port = {"port": {"type": "General Port", "facilities": "Present"}}
        self.assertEqual(opening_seaplane_basing(port, definition, "front")[0], "Review")
        port["port_component_verification_source"] = "printed anchor"
        self.assertEqual(opening_seaplane_basing(port, definition, "front")[0], "Ready")
        for incompatible in ("N/A", "I", None):
            with self.subTest(incompatible=incompatible):
                self.assertEqual(opening_seaplane_basing(port, {**definition, "aircraft": {
                    "front": {"capacity_code": incompatible}}}, "front")[0], "Review")
        self.assertEqual(opening_seaplane_basing({**port, "port": {**port["port"], "facilities": "Unknown"}},
                                                definition, "front")[0], "Review")
        row = {"source": "soviet", "printed_page": 10, "pdf_page": 11, "counter_spec": {"category": "Air unit"}}
        opening = {"sources": {"soviet": {"file": "OB", "edition": "v1.7"}}}
        option = {"hex": key, "reference": "PH:2623", "label": "Murmansk"}
        city = opening_location(row, option, opening)
        waterfront = opening_location(row, {**option, "seaplane_port": True}, opening)
        city_plane = {"type_id": "plane", "hex_key": key, "air_base": city}
        flying_boat = {**city_plane, "air_base": waterfront}
        vessel = {"type_id": "ship", "hex_key": key, "naval_home_port": None}
        units = {"city": city_plane, "boat": flying_boat, "ship": vessel}
        self.assertEqual(setup_location_instances(city, units, {}), [city_plane])
        self.assertEqual(setup_location_instances(waterfront, units, {}), [flying_boat, vessel])

    def test_opening_aircraft_require_the_placed_airfield_at_the_printed_capacity(self):
        option = {"air_capacity": 6, "airfield_entry_id": "opening-airfield"}
        marker = {"type_id": AIRFIELD_MARKER_ID, "opening_entry_id": "opening-airfield", "airfield": {"capacity": 6}}
        self.assertIn("Place the fixed opening airfield", opening_airbase_capacity(option, [])[1])
        self.assertIsNone(opening_airbase_capacity(option, [{**marker, "opening_entry_id": "other-airfield"}])[0])
        self.assertIsNone(opening_airbase_capacity(option, [{**marker, "airfield": {"capacity": 3}}])[0])
        self.assertEqual(opening_airbase_capacity(option, [marker]), (6, ""))
        self.assertEqual(opening_airbase_capacity({"air_capacity": 3}, []), (3, ""))

    def test_opening_airfield_restores_capacity_and_stays_in_its_hex(self):
        key = ("Map 8", "FB-QF", 20, 90)
        source = {"file": "OB", "edition": "v1.7", "printed_page": 20, "pdf_page": 21}
        field = dict(id=on_map_location_id("airbase", key), name="Kurchatov", reference="QF:0831",
                     kind="airbase", hex_key=list(key), capacity=6, side="allied", source=source, future_field=True)
        unit = dict(unit_id="field", type_id=AIRFIELD_MARKER_ID, name="Kurchatov Airfield", image_path="marker.png",
                    hex_key=key, stack_order=0, active_face="front", airfield=field)
        self.assertEqual(restore_units([unit], tuple, {key: {}})["field"], unit)
        self.assertIn("stays in its setup hex", opening_movement_restriction(unit, default_turn_state()))
        with self.assertRaisesRegex(ValueError, "Invalid opening airfield record"):
            restore_units([{**unit, "airfield": {**field, "capacity": True}}], tuple, {key: {}})

    def test_zhlobin_lock_depends_on_soviet_player_turn_and_date(self):
        unit = {"opening_movement_lock": {"year": 1941, "month": 6, "half": "II", "side": "allied"}}
        turn = default_turn_state()
        self.assertEqual(opening_movement_restriction(unit, turn), "")
        soviet_turn = {**turn, "player_turn_index": 1}
        self.assertIn("cannot move", opening_movement_restriction(unit, soviet_turn))
        self.assertIn("cannot move", opening_movement_restriction(unit, {**turn, "side_order": ["allied", "axis"]}))
        self.assertEqual(opening_movement_restriction(unit, {**soviet_turn, "month": 7, "half": "I"}), "")
        self.assertEqual(opening_movement_restriction({}, soviet_turn), "")

    def test_detraining_history_changes_only_rail_state_and_preserves_unknown_fields(self):
        hex_key = ("Map 8", "FB-PF", 27, 63)
        before = dict(unit_id="unit-57t", type_id="armour", name="57t", image_path="unit.png", hex_key=hex_key,
                      active_face="back", stack_order=0, entrained=True, future_field={"keep": 1})
        after = {**before, "entrained": False}
        history = empty_history()
        append_action(history, "detrain", before, after, "Recorded detraining")
        self.assertEqual(restore_history(history, {after["unit_id"]: after}, tuple, {hex_key: {}}), history)
        self.assertIn("entrained", opening_movement_restriction(before, default_turn_state()))
        self.assertEqual(opening_movement_restriction(after, default_turn_state()), "")
        history["entries"][0]["after"]["future_field"] = {"keep": 2}
        with self.assertRaisesRegex(ValueError, "Invalid detraining snapshots"):
            restore_history(history, {after["unit_id"]: after}, tuple, {hex_key: {}})

    def test_name_and_reference_must_agree_and_player_choice_remains_pending(self):
        region = next(row for row in barbarossa_grids["Map 5"]["regions"] if row["name"] == "HP-A")
        key = ["Map 5", "HP-A", 10, 40]
        ref = f"A:{printed_hex_number(region, 10, 40)}"
        records = [{"key": key, "properties": {"review_status": "Verified", "settlement": {"name": "Test Town"}}}]
        matching = {"id": "exact", "place": "Test Town", "printed_hex": ref}
        opening = {"placements": [
            matching,
            {**matching, "id": "conflict", "place": "Different Town"},
            {**matching, "id": "choice", "placement_choice": "Also allowed off-map"},
        ]}
        output = review_opening(opening, records)
        self.assertEqual(output[0]["matched_hex"], key)
        self.assertEqual([row["location_status"] for row in output], ["matched", "review", "review"])
        self.assertEqual(output[1]["reference_candidates"], [key])

    def test_fixed_candidate_requires_correct_reviewed_front(self):
        row = {"unit": "52 Rifle Division", "counter_type_id": "rifle-52",
               "fixed_hex": ["Map 2", "FB-PH", 74, 76], "designation": "52",
               "printed_hex": "PH:2423", "strength": "12", "symbol_rating": "1"}
        ratings = {"format": "Combined combat strength / movement", "combat_strength": "12",
                   "movement": "6", "printed_symbol_rating": "1"}
        definition = {"review_status": "Verified", "nationality": "Soviet Union", "service": "Red Army",
                      "counter_category": "Ground unit", "designation": "Infantry Division 52",
                      "unit_type": "Infantry", "unit_size": "Division", "front_image": "counter.png",
                      "faces": {"front": {"printed_size_status": "XX", "status": "Full strength"}},
                      "ground": {"front": ratings}}
        candidate, issue = opening_counter(row, {"rifle-52": definition})
        self.assertEqual(issue, "")
        self.assertEqual(candidate["face_assignment"]["front_image"], "counter.png")
        ratings["combat_strength"] = "7"
        candidate, issue = opening_counter(row, {"rifle-52": definition})
        self.assertIn("no longer agrees", issue)
        self.assertNotIn("face_assignment", candidate)

    def test_reviewed_hq_retains_both_destinations_and_no_fixed_hex(self):
        options = [{"hex": ["Map 5", "FB-QG", 37, 81], "reference": "QG:0035"},
                   {"hex": ["Map 5", "FB-PG", 37, 80], "reference": "PG:2935",
                    "condition": "Use only if short of space."}]
        row = {"unit": "7th Army Rifle Corps HQ", "counter_type_id": "7A-HQ",
               "unit_kind": "corps_hq", "designation": "7A", "destinations": options}
        definition = {"review_status": "Verified", "nationality": "Soviet Union", "service": "Red Army",
                      "counter_category": "Ground unit", "designation": "7A", "unit_type": "Corps HQ",
                      "unit_size": "Corps", "front_image": "hq.png",
                      "faces": {"front": {"printed_size_status": "XXX", "status": "Other"}},
                      "ground": {"front": {"format": "Movement only", "movement": "6", "printed_rating": "6"}}}
        candidate, issue = opening_counter(row, {"7A-HQ": definition})
        self.assertEqual(issue, "")
        self.assertIn("face_assignment", candidate)
        self.assertEqual(opening_destinations(row), options)
        self.assertNotIn("fixed_hex", row)
        definition["unit_type"] = "Light Antiaircraft"
        self.assertIn("no longer agrees", opening_counter(row, {"7A-HQ": definition})[1])

    def test_explicit_reduced_start_uses_reviewed_back_and_verified_land_flag(self):
        ratings = {"format": "Combined combat strength / movement", "combat_strength": "6", "movement": "10"}
        row = {"unit": "20t", "counter_type_id": "20t", "designation": "20t", "starting_face": "back",
               "fixed_hex": ["Map 8", "FB-PF", 26, 65], "printed_hex": "PF:1424",
               "require_verified_land": True,
               "counter_spec": {"type": "Armour", "size": "Division", "printed_size": "Reduced",
                                "status": "Reduced", "descriptors": ["Semi Motorized"], "ratings": ratings.copy()}}
        definition = {"review_status": "Verified", "nationality": "Soviet Union", "service": "Red Army",
                      "counter_category": "Ground unit", "designation": "Armour Division 20t",
                      "unit_type": "Armour", "unit_size": "Division", "front_image": "full.png",
                      "back_image": "reduced.png", "back_appearance": "Printed image",
                      "faces": {"back": {"printed_size_status": "Reduced", "status": "Reduced",
                                         "descriptors": ["Semi Motorized"]}},
                      "ground": {"back": ratings}}
        counter, issue = opening_counter(row, {"20t": definition})
        self.assertEqual(issue, "")
        self.assertEqual((counter["active_face"], counter["image_path"]), ("back", "reduced.png"))
        self.assertTrue(opening_destinations(row)[0]["require_verified_land"])
        definition["back_appearance"] = "Blank color"
        self.assertIn("reviewed back face", opening_counter(row, {"20t": definition})[1])

    def test_applied_history_and_legacy_instance_guard_against_duplicates(self):
        row = {"id": "opening-52", "counter_type_id": "rifle-52",
               "alternate_type_ids": ["later-rifle-52"]}
        unit = {"type_id": "rifle-52", "opening_entry_id": "opening-52"}
        history = {"cursor": 1, "entries": [{"kind": "place", "after": unit}]}
        self.assertEqual(opening_progress(row, {}, history), "Placed")
        history["cursor"] = 0
        self.assertEqual(opening_progress(row, {}, history), "")
        self.assertIn("already has a campaign instance",
                      opening_progress(row, {"old": {"type_id": "later-rifle-52"}}, history))

    def test_opening_port_basing_requires_verified_port_and_respects_capacity(self):
        def ship(code):
            return {"active_face": "front", "definition": {"counter_category": "Naval unit",
                    "review_status": "Verified", "naval": {"front": {"ship_type": code}}}}
        port = {"port": {"type": "Large Port", "anchorage": "Unknown"}}
        self.assertEqual(opening_port_basing(port, [ship("CA")])[0], "Review")
        port["port_component_verification_source"] = "visual fixture"
        mixed_screen = [ship("BB")] * 7 + [ship("CA")] + [ship("ML")] * 3 + [ship("GBF")] * 3
        self.assertEqual(opening_port_basing(port, mixed_screen)[0], "Ready")
        self.assertEqual(opening_port_basing(port, mixed_screen + [ship("ML")])[0], "Prohibited")
        full = [ship("BB")] * 7 + [ship("SSF")]
        self.assertEqual(opening_port_basing(port, full)[0], "Ready")
        status, reason = opening_port_basing(port, full + [ship("DD")])
        self.assertEqual(status, "Prohibited")
        self.assertIn("139/6 of 23", reason)
        added_types = [ship("BD"), ship("TBF"), ship("LC")]
        self.assertIn("34/15 of 23 SP", opening_port_basing(port, added_types)[1])
        port["port"]["anchorage"] = "Present"
        self.assertEqual(opening_port_basing(port, full + [ship("DD")])[0], "Ready")

    def test_opening_nsp_basing_counts_points_from_the_active_face(self):
        nsp = {"active_face": "front", "definition": {
            "counter_category": "Naval unit", "unit_type": "Naval Shipping Points", "review_status": "In progress",
            "naval": {"front": {"ship_type": "NSP", "capacity_code": "1"},
                      "back": {"ship_type": "NSP", "capacity_code": "2"}}}}
        port = {"port": {"type": "Small Port"}, "port_component_verification_source": "fixture"}
        self.assertEqual(opening_port_basing(port, [nsp, {**nsp, "active_face": "back"}]),
                         ("Ready", "Basing after placement is 3/10 of 6 SP (C16 Port Capacity Chart, printed/PDF p. 10)."))
        self.assertEqual(opening_port_basing(port, [nsp] * 60)[0], "Ready")
        self.assertEqual(opening_port_basing(port, [nsp] * 61)[0], "Prohibited")
        self.assertEqual(opening_port_basing(port, [{**nsp, "active_face": "unassigned"}])[0], "Review")

    def test_opening_naval_conditions_require_a_naval_counter_and_known_status(self):
        type_id = "destroyer"
        spec = {"category": "Naval unit", "type": "Destroyer", "size": "Ship", "service": "Red Navy (VMF)",
                "printed_size": "", "status": "Full strength", "ratings": {"ship_type": "DD"}}
        base = {"id": "ship", "unit": "Ship", "designation": "Ship", "counter_type_id": type_id,
                "fixed_hex": ["a", "b", 0, 0], "printed_hex": "b:0101", "counter_spec": spec}
        definition = {"counter_category": "Naval unit", "unit_type": "Destroyer", "unit_size": "Ship",
                      "nationality": "Soviet Union", "service": "Red Navy (VMF)", "designation": "Ship",
                      "review_status": "Verified", "front_image": "ship.png",
                      "faces": {"front": {"status": "Full strength", "printed_size_status": ""}},
                      "naval": {"front": {"ship_type": "DD"}}}
        for condition in ("refit", "refit_and_repair", "work_up"):
            row = {**base, "starting_conditions": {"naval_readiness": condition}}
            self.assertFalse(opening_counter(row, {type_id: definition})[1])
        bad = {**base, "starting_conditions": {"naval_readiness": "unreadable"}}
        self.assertIn("supported status", opening_counter(bad, {type_id: definition})[1])
        land = {**definition, "counter_category": "Ground unit"}
        self.assertIn("naval counter", opening_counter(row, {type_id: land})[1])

    def test_basing_and_port_occupants_use_instance_location_fields(self):
        key = ("Map 8", "FB-PF", 7, 65)
        source = {"file": "Fixture OB", "edition": "v1", "printed_page": 1, "pdf_page": 2}
        base = {"id": "airbase:minsk", "name": "Minsk", "reference": "PF:1443",
                "kind": "airbase", "hex_key": list(key), "source": source}
        port = {"id": "port:bergen", "name": "Bergen", "reference": "Norway Holding Box",
                "kind": "port", "hex_key": None, "source": source}
        mission = {"target": ["Map 11", "FB-QE", 3, 83]}
        records = [
            {"unit_id": "plane", "type_id": "air", "name": "Wing", "image_path": "wing.png",
             "hex_key": list(key), "air_base": base, "mission": mission},
            {"unit_id": "ship", "type_id": "dd", "name": "Destroyer", "image_path": "ship.png",
             "hex_key": None, "off_map_location": port, "naval_home_port": {"name": "Other port"}, "mission": mission},
        ]
        units = restore_units(records, tuple, {key: {}})
        self.assertEqual(setup_location_instances(base, units, {})[0], units["plane"])
        self.assertEqual(setup_location_instances(port, units, {})[0], units["ship"])
        self.assertEqual(stack_ids(units, None), [])
        self.assertEqual(units["ship"]["naval_home_port"]["name"], "Other port")
        self.assertEqual(units["plane"]["mission"], mission)
        with self.assertRaisesRegex(ValueError, "named campaign location"):
            restore_units([{**records[1], "off_map_location": {"name": "Incomplete"}}], tuple, {})

    def test_icon_links_require_a_matching_on_map_location(self):
        key = ["Map 11", "FB-QE", 3, 83]
        icon = {"kind": "port", "hex_key": key, "rect": [30, 40, 12, 13]}
        opening = {
            "sources": {"soviet": {"file": "Fixture OB", "edition": "1"}},
            "placements": [
                {"source": "soviet", "printed_page": 1, "pdf_page": 2, "fixed_hex": key,
                 "place": "Port", "printed_hex": "QE:0219", "counter_spec": {"category": "Naval unit"}},
            ],
            "map_icons": [icon, {**icon, "kind": "airbase"}, {**icon, "rect": [30, 40, 0, 13]}],
        }
        self.assertEqual(opening_icon_links(opening), [("port:Map 11:FB-QE:3:83", "Map 11", (30, 40, 12, 13))])

    def test_repeated_air_type_does_not_duplicate_a_legacy_unit_at_its_base(self):
        minsk = ("Map 8", "FB-PF", 7, 65)
        kiev = ("Map 8", "FB-PF", 27, 73)
        row = {"id": "kiev-wing", "counter_type_id": "i16", "same_type_other_hexes": [minsk]}
        history = {"cursor": 0, "entries": []}
        wing = {"type_id": "i16", "hex_key": minsk}
        self.assertEqual(opening_progress(row, {"wing": wing}, history), "")
        wing["hex_key"] = kiev
        self.assertIn("already has a campaign instance", opening_progress(row, {"wing": wing}, history))
        wing["hex_key"] = ("Map 8", "FB-PF", 42, 65)
        self.assertIn("already has a campaign instance", opening_progress(row, {"wing": wing}, history))
