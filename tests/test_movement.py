from fractions import Fraction
import unittest

from rules.movement import (
    classify_ground_unit_movement,
    evaluate_ground_step_cost,
    evaluate_unit_climate_entry,
    movement_allowance_for_mode,
    resolve_terrain_tec_key,
)
from rules.weather import advance_weather_state, default_weather_state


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
        self.assertEqual(
            evaluate_ground_step_cost(
                inf, swamp_cc, w_jan, hexside_properties={"waterway": "Major River"}
            )["value"]["total_mp"],
            "1",
        )


if __name__ == "__main__":
    unittest.main()
