import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from rules.sea_ice import seasonal_ice_allowance, seasonal_ice_eligibility
from game.naval_routes import local_sea_variations, naval_weather
from game.air_transfer import winter_air_issue
from rules.dice import DiceService

from rules.weather import (
    CLIMATE_ZONES,
    advance_weather_state,
    default_weather_state,
    hex_weather_status,
    lookup_sea_condition,
    lookup_temperature,
    lookup_weather_condition,
    parse_climate_zone,
    validate_weather_state,
    parse_climate_zone_parts,
    roll_subzone_weather,
    subzone_sea_variation,
    subzone_weather_variation,
)


class WeatherRulesTests(unittest.TestCase):
    def test_zone_parsing_and_table_drms(self):
        self.assertEqual(parse_climate_zone("SA18"), "SA")
        self.assertEqual(parse_climate_zone("cc"), "CC")
        self.assertIsNone(parse_climate_zone(""))
        self.assertIsNone(parse_climate_zone("Unknown"))

        # R16a 2.C.1 / C16 p30: 0 face means 10; 3.A.4 tens=Temp, ones=Weather
        # Jan: tens=0 (10) in Arctic (A, Temp DRM -4 => row 6) -> Cool ('C')
        self.assertEqual(lookup_temperature(1, 0, "A"), "C")
        # Jul: face=4 in GP (Temp DRM 0 => row 4) -> Hot ('H'), Aug: row 4 -> Cool ('C')
        self.assertEqual(lookup_temperature(7, 4, "GP"), "H")
        self.assertEqual(lookup_temperature(8, 4, "GP"), "C")
        # Jan: face=9 in Arctic (Weather DRM +2 => clamped to 10) -> Severe ('S')
        self.assertEqual(lookup_weather_condition(1, 9, "A"), "S")
        # Jun: face=5 in GP (Weather DRM -3 => row 2) -> Good ('G')
        self.assertEqual(lookup_weather_condition(6, 5, "GP"), "G")
        # Sea Conditions: Good + Freezing -> Rough
        self.assertEqual(lookup_sea_condition("G", "F"), "Rough")
        self.assertEqual(lookup_sea_condition("G", "C"), "Calm")
        self.assertEqual(lookup_sea_condition("S", "H"), "Stormy")

    def test_snowmelt_flooding_example_from_rulebook(self):
        # R16a 3.A.8.a example: Sep II P/C -> Oct I P/F (snow) -> Oct II P/C (melts & floods)
        s0 = default_weather_state()
        # Sep (month 9), CC (Temp -2, Weather 0): tens=5 (5-2=3 -> C), ones=6 -> P
        s1 = advance_weather_state(s0, 9, faces=[5, 6])
        self.assertEqual((s1["zones"]["CC"]["weather"], s1["zones"]["CC"]["temperature"]), ("P", "C"))
        self.assertFalse(s1["zones"]["CC"]["snow"])

        # Oct (month 10), CC (Temp -2, Weather 0): tens=4 (4-2=2 -> F), ones=5 -> P
        s2 = advance_weather_state(s1, 10, faces=[4, 5])
        self.assertEqual((s2["zones"]["CC"]["weather"], s2["zones"]["CC"]["temperature"]), ("P", "F"))
        self.assertTrue(s2["zones"]["CC"]["snow"])
        self.assertEqual(s2["zones"]["CC"]["frozen_tier"], 0)

        # Oct II (month 10): tens=5 (5-2=3 -> C), ones=5 -> P -> snow melts, 1-turn flood & mud
        s3 = advance_weather_state(s2, 10, faces=[5, 5])
        self.assertFalse(s3["zones"]["CC"]["snow"])
        self.assertTrue(s3["zones"]["CC"]["flooding"])
        self.assertEqual(s3["zones"]["CC"]["flood_turns_remaining"], 1)
        self.assertTrue(s3["zones"]["CC"]["mud"])

        # Next turn Good/Cool clears the 1-turn flood and mud
        s4 = advance_weather_state(s3, 10, faces=[5, 1])
        self.assertFalse(s4["zones"]["CC"]["flooding"])
        self.assertFalse(s4["zones"]["CC"]["mud"])

    def test_freezing_tiers_and_two_turn_thaw_flood(self):
        s = default_weather_state()
        # Jan (month 1): tens=1 -> F in all zones, ones=9 -> S in CC
        s = advance_weather_state(s, 1, faces=[1, 9])
        self.assertEqual(s["zones"]["CC"]["frozen_tier"], 0)
        self.assertTrue(s["zones"]["CC"]["snow"])

        s = advance_weather_state(s, 1, faces=[1, 1])  # 2nd consecutive F, Good weather
        self.assertEqual(s["zones"]["CC"]["frozen_tier"], 1)
        self.assertEqual(s["zones"]["GP"]["frozen_tier"], 0)  # GP not in freezing terrain zones
        self.assertTrue(s["zones"]["CC"]["snow"])  # Snow persists while Freezing

        s = advance_weather_state(s, 1, faces=[1, 1])  # 3rd consecutive F
        self.assertEqual(s["zones"]["CC"]["frozen_tier"], 2)

        # 1st non-freezing turn (Apr, tens=0 -> 10-2=8 -> H, ones=1 -> G): NOT thawed yet
        s = advance_weather_state(s, 4, faces=[0, 1])
        self.assertEqual(s["zones"]["CC"]["frozen_tier"], 2)
        self.assertTrue(s["zones"]["CC"]["snow"])
        self.assertFalse(s["zones"]["CC"]["flooding"])

        # 2nd consecutive non-freezing turn -> Thaws & floods for 2 turns (this turn + next)
        s = advance_weather_state(s, 4, faces=[0, 1])
        self.assertEqual(s["zones"]["CC"]["frozen_tier"], 0)
        self.assertFalse(s["zones"]["CC"]["snow"])
        self.assertTrue(s["zones"]["CC"]["flooding"])
        self.assertEqual(s["zones"]["CC"]["flood_turns_remaining"], 2)

        s = advance_weather_state(s, 5, faces=[0, 1])
        self.assertTrue(s["zones"]["CC"]["flooding"])
        self.assertEqual(s["zones"]["CC"]["flood_turns_remaining"], 1)

        s = advance_weather_state(s, 5, faces=[0, 1])
        self.assertFalse(s["zones"]["CC"]["flooding"])

    def test_mud_and_three_consecutive_severe_flooding(self):
        s = default_weather_state()
        # Jun (month 6), CC (Temp -2): tens=5 (5-2=3 -> C), ones=1 -> G
        s = advance_weather_state(s, 6, faces=[5, 1])
        s = advance_weather_state(s, 6, faces=[5, 6])  # 1st Poor after Good -> no mud yet
        self.assertFalse(s["zones"]["CC"]["mud"])
        s = advance_weather_state(s, 6, faces=[5, 0])  # 2nd wet (Severe) after Good -> Mud!
        self.assertTrue(s["zones"]["CC"]["mud"])
        s = advance_weather_state(s, 6, faces=[5, 0])  # 2nd Severe
        s = advance_weather_state(s, 6, faces=[5, 0])  # 3rd consecutive Severe -> 2-turn Flood!
        self.assertTrue(s["zones"]["CC"]["flooding"])
        self.assertEqual(s["zones"]["CC"]["flood_turns_remaining"], 2)

        # Good weather clears rain-mud once flooding ends
        s = advance_weather_state(s, 7, faces=[5, 1])  # flood turn 1 remains
        self.assertTrue(s["zones"]["CC"]["flooding"])
        self.assertTrue(s["zones"]["CC"]["mud"])
        s = advance_weather_state(s, 7, faces=[5, 1])
        self.assertFalse(s["zones"]["CC"]["flooding"])
        self.assertFalse(s["zones"]["CC"]["mud"])

    def test_hex_weather_status_unknown_vs_known(self):
        state = default_weather_state()
        self.assertEqual(
            hex_weather_status({"weather_zone": ""}, state)["status"],
            "insufficient_information",
        )
        self.assertEqual(
            hex_weather_status({"weather_zone": "CC"}, state)["status"],
            "insufficient_information",
        )
        rolled = advance_weather_state(state, 6, faces=[5, 1], roll_id="r1")
        self.assertEqual(validate_weather_state(rolled), rolled)
        self.assertEqual(set(rolled["zones"]), set(CLIMATE_ZONES))
        res = hex_weather_status({"weather_zone": "SA18"}, rolled)
        self.assertEqual(res["status"], "allowed")
        self.assertTrue(res["value"]["arctic_restrictions"])
        self.assertEqual(res["value"]["combat_drm"], 0)

    def test_subzone_weather_and_sea_variations(self):
        self.assertEqual(parse_climate_zone_parts("CC"), ("CC", None))
        self.assertEqual(parse_climate_zone_parts("SA18"), ("SA", "SA18"))
        self.assertEqual(subzone_weather_variation("G", 1), "P")
        self.assertEqual(subzone_weather_variation("G", 0), "P")
        self.assertEqual(subzone_weather_variation("G", 5), "G")
        self.assertEqual(subzone_weather_variation("P", 1), "G")
        self.assertEqual(subzone_weather_variation("P", 0), "S")
        self.assertEqual(subzone_sea_variation("Rough", 1), "Calm")
        self.assertEqual(subzone_sea_variation("Rough", 0), "Stormy")
        self.assertEqual(subzone_sea_variation("Calm", 0), "Rough")

        # Jun (month 6), CC: tens=5 -> Cool, ones=1 -> Good
        state = advance_weather_state(default_weather_state(), 6, faces=[5, 1])
        # Roll 1D10 = 1 in CC1 -> Good varies to Poor (Sea becomes Rough)
        varied = roll_subzone_weather(state, "CC1", die_face=1)
        res_cc1 = hex_weather_status({"weather_zone": "CC1"}, varied)
        res_cc2 = hex_weather_status({"weather_zone": "CC2"}, varied)
        self.assertEqual(res_cc1["value"]["weather"], "P")
        self.assertEqual(res_cc1["value"]["sea_condition"], "Rough")
        self.assertTrue(res_cc1["value"]["subzone_rolled"])
        self.assertEqual(res_cc2["value"]["weather"], "G")
        self.assertFalse(res_cc2["value"]["subzone_rolled"])

    def test_numbered_subzone_uses_its_own_snow_and_mud_history(self):
        parent = advance_weather_state(default_weather_state(), 10, faces=[4, 1], require_subzones=True)
        local = {"weather_zone": "CC1"}
        self.assertEqual(hex_weather_status(local, parent)["status"], "insufficient_information")
        parent = roll_subzone_weather(parent, "CC1", die_face=1)
        self.assertTrue(hex_weather_status(local, parent)["value"]["snow"])
        self.assertFalse(hex_weather_status({"weather_zone": "CC"}, parent)["value"]["snow"])
        parent = advance_weather_state(parent, 10, faces=[5, 1], require_subzones=True)
        parent = roll_subzone_weather(parent, "CC1", die_face=5)
        self.assertTrue(hex_weather_status(local, parent)["value"]["flooding"])
        self.assertFalse(hex_weather_status({"weather_zone": "CC"}, parent)["value"]["flooding"])

    def test_regional_ice_calendar_and_dice_boundaries(self):
        cold = {"temperature": "F", "snow": True}
        warm = {"temperature": "C", "snow": False}
        with self.assertRaisesRegex(ValueError, "November II"):
            seasonal_ice_eligibility("baltic", "advance", 11, "I", cold)
        seasonal_ice_eligibility("baltic", "advance", 11, "II", cold)
        with self.assertRaisesRegex(ValueError, "non-freezing"):
            seasonal_ice_eligibility("azov", "retreat", 3, "I", cold)
        seasonal_ice_eligibility("azov", "retreat", 3, "I", warm)
        with self.assertRaisesRegex(ValueError, "requires snow"):
            seasonal_ice_eligibility("arctic", "advance", 1, "I", warm, arctic_entry="on_map")
        seasonal_ice_eligibility("arctic", "advance", 1, "I", cold, arctic_entry="on_map")
        with self.assertRaisesRegex(ValueError, "Barents winter line"):
            seasonal_ice_eligibility("arctic", "advance", 12, "II", cold, arctic_entry="off_map")
        seasonal_ice_eligibility("arctic", "advance", 12, "II", warm, arctic_entry="off_map",
                                 arctic_entry_confirmed=True)
        seasonal_ice_eligibility("arctic", "advance", 1, "I", warm, arctic_entry="off_map")
        seasonal_ice_eligibility("arctic", "advance", 10, "I", cold, arctic_entry_confirmed=True)
        self.assertEqual(seasonal_ice_allowance("baltic", "advance", 11, 17), (17, "markers"))
        self.assertEqual(seasonal_ice_allowance("azov", "retreat", 3, 9), (4, "markers"))
        self.assertEqual(seasonal_ice_allowance("arctic", "advance", 10, 7), (1, "rows"))
        self.assertEqual(seasonal_ice_allowance("arctic", "advance", 1, 7), (3, "rows"))
        self.assertEqual(seasonal_ice_allowance("arctic", "retreat", 4, 3), (1, "rows"))

    def test_sea_subzone_roll_is_segment_local_and_bisected_seas_use_worst(self):
        window = [1, 0, "movement_ground_and_air"]
        a, b, c = [("Map 5", "HP-A", col, 44) for col in (8, 9, 10)]
        state = advance_weather_state(default_weather_state(), 6, faces=[5, 1])
        view = SimpleNamespace(
            turn_state={"weather_state": state}, movement_window=lambda: window,
            action_history={"entries": [], "cursor": 0},
            dice_service=DiceService(rng=Mock(randrange=Mock(return_value=1))),
            map_definitions={a: {"weather_zone": "CC1", "sea_zone": "ONE"},
                             b: {"weather_zone": "CC2", "sea_zone": "TWO"}},
        )
        rolled = local_sea_variations(view, window, a, b, ["ONE", "TWO"])
        self.assertEqual([(row["subzone"], row["sea"]) for row in rolled], [("CC2", "Rough")])
        entry = {"kind": "naval_task_group", "payload": {"window": window.copy(), "sea_variations": rolled}}
        view.action_history.update(entries=[entry], cursor=1)
        self.assertEqual(local_sea_variations(view, window, a, b, ["ONE", "TWO"]), [])
        self.assertEqual(naval_weather(view, b)["sea_condition"], "Rough")
        window[1] = 1
        self.assertEqual(naval_weather(view, b)["sea_condition"], "Calm")
        view.map_definitions[c] = {"weather_zone": "A", "sea_zone": "TWO"}
        state["zones"]["A"].update(weather="S", sea_condition="Stormy")
        self.assertEqual(naval_weather(view, b), {"weather": "S", "sea_condition": "Stormy"})

    def test_arctic_winter_aircraft_descriptor_and_local_months(self):
        site = ("Map 3", "FB-RH", 2, 15)
        view = SimpleNamespace(map_definitions={site: {"weather_zone": "A45"}}, turn_state={"month": 11})
        day = {"aircraft": {"front": {"aircraft_type_code": "B"}}}
        night = {"aircraft": {"front": {"aircraft_type_code": "NB"}}}
        self.assertIn("night-capable", winter_air_issue(view, site, day, "front"))
        self.assertEqual(winter_air_issue(view, site, night, "front"), "")
        view.map_definitions[site]["weather_zone"] = "SA24"
        self.assertEqual(winter_air_issue(view, site, day, "front"), "")
        view.turn_state["month"] = 12
        self.assertIn("night-capable", winter_air_issue(view, site, day, "front"))

if __name__ == "__main__":
    unittest.main()
