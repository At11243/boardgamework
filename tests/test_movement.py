from fractions import Fraction
import unittest

from rules.movement import (
    classify_ground_unit_movement,
    evaluate_ground_step_cost,
    evaluate_unit_climate_entry,
    movement_allowance_for_mode,
    resolve_terrain_tec_key,
    resolve_hex_terrain,
    shared_movement_hexside,
)
from rules.weather import advance_weather_state, default_weather_state
from rules.armour_engineers import crossing_ase_factor
from rules.combat_modifiers import hexside_combat_factors
from maps.sea_geometry import printed_ice_line, reviewed_sea_zone


def _unit(unit_type="Infantry", movement="6", descriptors=()):
    return {
        "review_status": "Verified",
        "counter_category": "Ground unit",
        "unit_type": unit_type,
        "faces": {"front": {"descriptors": list(descriptors)}},
        "ground": {"front": {"movement": movement}},
    }


def _weather(month, tens, ones):
    return advance_weather_state(default_weather_state(), month, faces=[tens, ones])


class GroundMovementTests(unittest.TestCase):
    def test_m07_mountain_icon_and_airborne_markings_are_active_face_specific(self):
        from rules.airborne import reviewed_airborne_face
        from rules.air_transport import ground_airlift_load

        mountain = _unit("Mountain Infantry")
        self.assertTrue(classify_ground_unit_movement(mountain)["value"]["is_mountain_unit"])
        airborne = _unit("Infantry", descriptors=("Airborne",))
        airborne["unit_size"] = "Regiment"
        with self.assertRaisesRegex(ValueError, "Air Droppable"):
            reviewed_airborne_face(airborne, "front")
        airborne["faces"]["front"]["descriptors"].append("Commando/Special Forces")
        self.assertEqual(reviewed_airborne_face(airborne, "front"), "III")
        self.assertEqual(reviewed_airborne_face(airborne, "front", glider=True), "III")
        airborne["faces"]["front"]["descriptors"] = ["Air Landing"]
        self.assertEqual(reviewed_airborne_face(airborne, "front", glider=True), "III")
        with self.assertRaisesRegex(ValueError, "Air Droppable"):
            reviewed_airborne_face(airborne, "front")
        airborne["unit_size"] = "Division"
        with self.assertRaisesRegex(ValueError, "light-unit airlift"):
            ground_airlift_load(airborne, "front")

    def test_g02_taganrog_pilot_keeps_sea_membership_and_winter_line_separate(self):
        coast = {"terrain_review_status": "Verified", "surface": "Mixed land/water"}
        site = ("Map 9", "FB-QF", 44, 1)
        self.assertEqual(reviewed_sea_zone(site, coast)["name"], "TAGANROG GULF EAST")
        self.assertIsNone(reviewed_sea_zone(site, {**coast, "water_body": "Inland Lake"}))
        self.assertIsNone(printed_ice_line(site, coast))
        line_site = ("Map 8", "FB-QF", 46, 96)
        self.assertEqual(printed_ice_line(line_site, {**coast, "surface": "Water"})["type"], "Winter")
        self.assertIsNone(reviewed_sea_zone(line_site, coast))

    def test_g02_terrain_ruling_and_water_type_have_distinct_evidence(self):
        terrain = {"review_status": "Verified", "terrain": ["Woods", "Steppe"], "surface": "Land"}
        self.assertIsNone(resolve_hex_terrain(terrain))
        ruled = {**terrain, "tec_ruling": {"row": "Woods", "source": "Reviewed scenario treatment."}}
        self.assertEqual(resolve_hex_terrain(ruled), "Woods")
        self.assertIsNone(resolve_hex_terrain({**ruled, "review_status": "In progress"}))
        self.assertIsNone(resolve_hex_terrain({**ruled, "terrain": []}))
        water = {**terrain, "surface": "Water", "terrain": ["Lake/Sea"]}
        self.assertEqual(resolve_hex_terrain(water, frozen_tier=2), "Unfrozen Sea/Lake")
        self.assertEqual(resolve_hex_terrain({**water, "water_body": "Inland Lake"}, frozen_tier=2), "Frozen Lake")
        self.assertEqual(resolve_hex_terrain({**water, "terrain": ["Lakes"], "water_body": "Sea"}, frozen_tier=2),
                         "Unfrozen Sea/Lake")

    def test_g02_active_face_symbols_distinguish_unknown_and_zero_rating(self):
        definition = _unit("Cavalry", "7", ["Semi Motorized"])
        definition["ground"]["back"] = {"movement": "2.5", "unit_type_override": "Light Infantry"}
        definition["faces"]["back"] = {"descriptors": ["Ski", "Mountain"]}
        foot = classify_ground_unit_movement(definition, semi_mot_cross_country=True)["value"]
        self.assertEqual((foot["tec_class"], foot["effective_base_ma"]), ("Cavalry", "3.5"))
        back = classify_ground_unit_movement(definition, active_face="back")["value"]
        self.assertEqual((back["tec_class"], back["effective_base_ma"]), ("Others", "2.5"))
        self.assertTrue(back["is_ski_unit"] and back["is_light_infantry"] and back["is_mountain_unit"])
        for rating, status in (("", "insufficient_information"), ("unreadable", "insufficient_information"),
                               ("0", "prohibited"), ("N/A", "prohibited"), ("R(6)", "allowed")):
            with self.subTest(rating=rating):
                definition["ground"]["back"]["movement"] = rating
                self.assertEqual(classify_ground_unit_movement(definition, active_face="back")["status"], status)

    def test_verified_terrain_component_allows_step_cost(self):
        infantry = classify_ground_unit_movement(_unit())["value"]
        props = {"terrain": ["Steppe"], "surface": "Land", "weather_zone": "CC", "review_status": "In progress"}
        weather = _weather(6, 5, 1)
        self.assertEqual(evaluate_ground_step_cost(infantry, props, weather)["status"], "insufficient_information")
        props["terrain_review_status"] = "Verified"
        self.assertEqual(evaluate_ground_step_cost(infantry, props, weather)["status"], "allowed")

    def test_known_cavalry_climate_prohibition_is_independent_of_terrain_review(self):
        cavalry = classify_ground_unit_movement(_unit("Cavalry", "9"))["value"]
        for status in ("Verified", "In progress"):
            with self.subTest(status=status):
                result = evaluate_unit_climate_entry(cavalry, {
                    "review_status": status, "terrain": ["Mountain", "Steppe", "Lakes"], "weather_zone": "SA18"})
                self.assertEqual(result["status"], "prohibited")
                self.assertIn("Horse cavalry", result["explanation"])
        self.assertEqual(evaluate_unit_climate_entry(cavalry, {"weather_zone": "CC10"})["status"], "allowed")
        infantry = classify_ground_unit_movement(_unit())["value"]
        self.assertEqual(evaluate_unit_climate_entry(infantry, {"weather_zone": "SA18"})["status"], "allowed")

    def test_unit_classification_and_movement_modes(self):
        mot_inf = classify_ground_unit_movement(_unit("Infantry", "16", ["Motorized"]))
        self.assertEqual(mot_inf["value"]["tec_class"], "Motorised")

        # Semi-motorised non-armour can move cross-country at half MA as Infantry/Others
        semi = classify_ground_unit_movement(_unit("Infantry", "12", ["Semi Motorized"]), semi_mot_cross_country=True)
        self.assertEqual(semi["value"]["tec_class"], "Others")
        self.assertEqual(semi["value"]["effective_base_ma"], "6")

        # R16a 5.A.3.b.i: Semi-motorised Armour must always move as Motorised
        semi_arm = classify_ground_unit_movement(_unit("Armour", "14", ["Semi Motorized"]), semi_mot_cross_country=True)
        self.assertEqual(semi_arm["value"]["tec_class"], "Motorised")
        self.assertEqual(semi_arm["value"]["effective_base_ma"], "14")

        # Static / zero-MA / rail-only checks
        self.assertEqual(classify_ground_unit_movement(_unit("Fortress", "0"))["status"], "prohibited")
        self.assertTrue(classify_ground_unit_movement(_unit("Railway Engineer", "R(20)"))["value"]["is_rail_only"])

        # Modes: Operational = 1.5x, Administrative = 2x
        self.assertEqual(movement_allowance_for_mode("15", "Operational")["value"], "22.5")
        self.assertEqual(movement_allowance_for_mode("15", "Administrative")["value"], "30")

    def test_mountain_road_example_from_r16a_7_f_3(self):
        # R16a 7.F.3 example (printed p42 / PDF p44) for Motorised unit entering Mountain:
        # CC in Jun: Good/Cool (tens=5, ones=1), Poor/Cool (tens=5, ones=6), Severe/Cool (tens=5, ones=0)
        mot = classify_ground_unit_movement(_unit("Armour", "16"))["value"]
        mtn_hex = {"review_status": "Verified", "terrain": ["Mountain"], "weather_zone": "CC"}

        w_good = _weather(6, 5, 1)
        self.assertEqual(evaluate_ground_step_cost(mot, mtn_hex, w_good)["value"]["total_mp"], "4")
        self.assertEqual(evaluate_ground_step_cost(mot, mtn_hex, w_good, crossed_transports=["Track"])["value"]["total_mp"], "3")
        self.assertEqual(evaluate_ground_step_cost(mot, mtn_hex, w_good, crossed_transports=["Gravel Road"])["value"]["total_mp"], "1")

        w_poor = _weather(6, 5, 6)
        self.assertEqual(evaluate_ground_step_cost(mot, mtn_hex, w_poor)["value"]["total_mp"], "5")
        self.assertEqual(evaluate_ground_step_cost(mot, mtn_hex, w_poor, crossed_transports=["Gravel Road"])["value"]["total_mp"], "4")
        self.assertEqual(evaluate_ground_step_cost(mot, mtn_hex, w_poor, crossed_transports=["Metalled Road"])["value"]["total_mp"], "1")

        w_sev = _weather(6, 5, 0)
        self.assertEqual(evaluate_ground_step_cost(mot, mtn_hex, w_sev)["status"], "prohibited")
        self.assertEqual(evaluate_ground_step_cost(mot, mtn_hex, w_sev, crossed_transports=["Track"])["value"]["total_mp"], "6")
        self.assertEqual(evaluate_ground_step_cost(mot, mtn_hex, w_sev, crossed_transports=["Metalled Road"])["value"]["total_mp"], "5")
        self.assertEqual(evaluate_ground_step_cost(mot, mtn_hex, w_sev, crossed_transports=["Tarmac Road"])["value"]["total_mp"], "1")

    def test_freezing_mud_flood_and_arctic_weather_integration(self):
        inf = classify_ground_unit_movement(_unit("Infantry", "8"))["value"]
        mot = classify_ground_unit_movement(_unit("Armour", "16"))["value"]
        ski = classify_ground_unit_movement(_unit("Infantry", "8", ["Ski"]))["value"]
        cav = classify_ground_unit_movement(_unit("Cavalry", "10"))["value"]

        # Mud on Eastern Front: Good -> Poor/Cool -> Poor/Cool triggers Mud (x2 non-mot, x3 mot off paved/rail)
        w = _weather(6, 5, 1)
        w = advance_weather_state(w, 6, faces=[5, 6])
        w = advance_weather_state(w, 6, faces=[5, 6])  # Poor/Cool + Mud in CC
        clear_cc = {"review_status": "Verified", "terrain": ["Clear"], "weather_zone": "CC"}
        self.assertEqual(evaluate_ground_step_cost(inf, clear_cc, w)["value"]["total_mp"], "4")  # 2 * 2
        self.assertEqual(evaluate_ground_step_cost(mot, clear_cc, w)["value"]["total_mp"], "6")  # 2 * 3
        self.assertEqual(evaluate_ground_step_cost(mot, clear_cc, w, dest_has_rail=True)["value"]["total_mp"], "2")

        # Arctic A/SA: Motorised prohibited off-road, Cavalry prohibited, Ski in Snow pays 1 MP
        w_jan = _weather(1, 1, 9)  # Jan: A -> Freezing/Severe + Snow
        woods_sa = {"review_status": "Verified", "terrain": ["Woods"], "weather_zone": "SA"}
        self.assertEqual(evaluate_ground_step_cost(mot, woods_sa, w_jan)["status"], "prohibited")
        self.assertEqual(evaluate_ground_step_cost(cav, woods_sa, w_jan)["status"], "prohibited")
        self.assertEqual(evaluate_ground_step_cost(inf, woods_sa, w_jan)["value"]["total_mp"], "8")  # 4 * 2 Arctic doubling
        self.assertEqual(evaluate_ground_step_cost(ski, woods_sa, w_jan)["value"]["total_mp"], "1")  # Ski ignores Arctic & pays 1

        # Frozen tier 2 (3rd consecutive Freezing turn): Swamp -> Clear, Lakes -> Frozen Lake, Major River -> +0 MP
        w_jan = advance_weather_state(w_jan, 1, faces=[1, 1])
        w_jan = advance_weather_state(w_jan, 1, faces=[1, 1])
        swamp_cc = {"review_status": "Verified", "terrain": ["Swamp"], "weather_zone": "CC"}
        self.assertEqual(resolve_terrain_tec_key(["Swamp"], frozen_tier=2), "Clear")
        self.assertEqual(resolve_terrain_tec_key(["Lakes", "Swamp"], frozen_tier=2), "Clear")
        self.assertEqual(
            evaluate_ground_step_cost(
                inf, swamp_cc, w_jan, hexside_properties={"waterway": "Major River"}
            )["value"]["total_mp"],
            "1",
        )

    def test_arctic_motorised_off_road_exceptions_use_normal_terrain_costs(self):
        armour = classify_ground_unit_movement(_unit("Armour", "16"))["value"]
        freezing = _weather(1, 1, 1)
        for terrain, expected in (("Clear", "1"), ("Steppe", "1")):
            with self.subTest(terrain=terrain):
                props = {"review_status": "Verified", "terrain": [terrain], "weather_zone": "SA"}
                self.assertEqual(evaluate_ground_step_cost(armour, props, freezing)["value"]["total_mp"], expected)
        for _ in range(2):
            freezing = advance_weather_state(freezing, 1, faces=[1, 1])
        lake = {"review_status": "Verified", "terrain": ["Lakes"], "weather_zone": "SA"}
        result = evaluate_ground_step_cost(armour, lake, freezing)
        self.assertEqual(result["value"]["tec_terrain"], "Frozen Lake")
        self.assertEqual(result["value"]["total_mp"], "2")

    def test_arctic_off_road_doubles_terrain_and_crossing_but_effective_roads_do_not(self):
        infantry = classify_ground_unit_movement(_unit())["value"]
        weather = _weather(6, 5, 1)
        edge = {"relief": "Hill"}
        for zone, links, expected in (("CC", [], ("1", "1", "2")),
                                      ("SA", [], ("2", "2", "4")),
                                      ("SA", ["Tarmac Road"], ("1", "0", "1"))):
            with self.subTest(zone=zone, links=links):
                props = {"review_status": "Verified", "terrain": ["Clear"], "weather_zone": zone}
                cost = evaluate_ground_step_cost(infantry, props, weather, hexside_properties=edge,
                                                 crossed_transports=links)["value"]
                self.assertEqual(tuple(cost[field] for field in ("hex_mp", "hexside_mp", "total_mp")), expected)

    def test_crossing_conditions_distinguish_road_only_and_hexside_costs(self):
        armour = classify_ground_unit_movement(_unit("Armour", "16"))["value"]
        clear = {"review_status": "Verified", "terrain": ["Clear"], "weather_zone": "CC"}
        wet = _weather(6, 5, 6)
        edge = {"relief": "Wooded Mountain"}
        for links, reviewed, expected in (((), False, "insufficient_information"),
                                          ((), True, "prohibited"), (("Track",), True, "prohibited"),
                                          (("Metalled Road",), True, "allowed")):
            with self.subTest(links=links, reviewed=reviewed):
                result = evaluate_ground_step_cost(armour, clear, wet, hexside_properties=edge,
                                                   crossed_transports=links, transport_reviewed=reviewed)
                self.assertEqual(result["status"], expected)
        for links, expected in (((), "7"), (("Track",), "6"), (("Tarmac Road",), "2")):
            edge = {"waterway": "Major River", "relief": "Hill", "fortification": "Fortifications"}
            result = evaluate_ground_step_cost(armour, clear, _weather(6, 5, 1), hexside_properties=edge,
                                               crossed_transports=links)
            self.assertEqual(result["value"]["total_mp"], expected)

    def test_shared_hexside_uses_reciprocal_data_and_reverses_uphill_direction(self):
        reverse = {"escarpment": "Present", "higher_ground": "This hex", "waterway": "Minor River"}
        edge, issue = shared_movement_hexside({"waterway": "Unknown"}, reverse)
        self.assertEqual(issue, "")
        self.assertEqual(edge, {"escarpment": "Present", "higher_ground": "Neighbor hex", "waterway": "Minor River"})
        self.assertEqual(shared_movement_hexside({"waterway": "None"}, reverse), ({}, "waterway"))

    def test_full_lake_hexside_requires_frozen_water_or_a_ferry_and_deep_works_cost_one(self):
        infantry = classify_ground_unit_movement(_unit())["value"]
        props = {"review_status": "Verified", "terrain": ["Clear"], "weather_zone": "CC"}
        lake = {"waterway": "Full Lake"}
        summer = _weather(6, 5, 1)
        self.assertEqual(evaluate_ground_step_cost(infantry, props, summer, hexside_properties=lake)["status"],
                         "prohibited")
        self.assertEqual(evaluate_ground_step_cost(infantry, props, summer, hexside_properties=lake,
                                                   lake_ferry=True)["value"]["total_mp"], "1")
        freezing = _weather(1, 1, 1)
        for _ in range(2):
            freezing = advance_weather_state(freezing, 1, faces=[1, 1])
        self.assertEqual(evaluate_ground_step_cost(infantry, props, freezing, hexside_properties=lake)["value"]["hexside_mp"], "1")
        defended = {"fortification": "Major Fortifications"}
        self.assertEqual(evaluate_ground_step_cost(infantry, props, summer, hexside_properties=defended,
                                                   deep_defences=True)["value"]["total_mp"], "2")
        edge = {**lake, "fortification": "None", "high_mountain": "Absent", "escarpment": "Absent",
                "coastal_cliff": "Absent"}
        self.assertEqual(hexside_combat_factors(edge, "G", "F", "Others", frozen=True), (1, -1))
        self.assertEqual(crossing_ase_factor(edge, "G", frozen=True), 1)

    def test_special_forces_treat_only_the_starred_inaccessible_terrain_as_clear(self):
        commando = classify_ground_unit_movement(_unit("Commando/Special Forces"))["value"]
        known = {"review_status": "Verified", "weather_zone": "CC"}
        summer = _weather(6, 5, 1)
        self.assertEqual(evaluate_ground_step_cost(commando, {**known, "terrain": ["Salt Lake"]}, summer)
                         ["value"]["total_mp"], "1")
        for terrain in ("Glacier", "Lakes", "Lava Flow"):
            with self.subTest(terrain=terrain):
                self.assertEqual(evaluate_ground_step_cost(commando, {**known, "terrain": [terrain]}, summer)
                                 ["status"], "prohibited")

    def test_escarpment_remains_pending_when_uphill_cost_is_unknown(self):
        infantry = classify_ground_unit_movement(_unit())["value"]
        mountain = classify_ground_unit_movement(_unit(descriptors=["Mountain"]))["value"]
        clear = {"review_status": "Verified", "terrain": ["Clear"], "weather_zone": "CC"}
        weather = _weather(6, 5, 1)
        for higher, expected in (("This hex", "1"), ("Neighbor hex", "2"), ("Level", "1")):
            with self.subTest(higher=higher):
                edge = {"escarpment": "Present", "higher_ground": higher}
                self.assertEqual(
                    evaluate_ground_step_cost(infantry, clear, weather, hexside_properties=edge)["value"]["total_mp"],
                    expected,
                )
        edge = {"escarpment": "Present", "higher_ground": "Unknown"}
        self.assertEqual(
            evaluate_ground_step_cost(infantry, clear, weather, hexside_properties=edge)["status"],
            "insufficient_information",
        )
        self.assertEqual(evaluate_ground_step_cost(mountain, clear, weather, hexside_properties=edge)["value"]["total_mp"], "1")


if __name__ == "__main__":
    unittest.main()
