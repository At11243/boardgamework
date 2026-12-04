from fractions import Fraction
import unittest

from rules.antiaircraft import (bombing_aa_payload, expend_naval_aa, naval_aa_expenditure, naval_aa_points,
                                naval_heavy_aa, organic_aa, target_aa)
from rules.naval_service import complete_service, service_port_allowed


class AntiaircraftTests(unittest.TestCase):
    def test_organic_aa_date_boundaries_and_unknown_ratings(self):
        self.assertEqual(organic_aa("Major City", "soviet", (1941, 9, "I")), 0)
        self.assertEqual(organic_aa("Major City", "soviet", (1941, 9, "II")), 2)
        self.assertEqual(organic_aa("Major City", "soviet", (1942, 9, "II")), 3)
        self.assertIsNone(organic_aa("Major City", "soviet", (1943, 9, "II")))
        self.assertIsNone(organic_aa("Major City", None, (1942, 9, "I")))

    def test_heavy_filter_radar_night_averaging_and_determined_doubling(self):
        sources = [{"id": "mobile", "class": "heavy_mobile", "nation": "western", "points": "17", "heavy": "17"},
                   {"id": "light", "class": "light", "nation": "western", "points": "4", "heavy": "0"}]
        record = {"sources": sources, "year": 1942, "month": 9, "mission": "cas", "divisor": 2,
                  "static": False, "night": True, "german_radar_area": False, "determined": True, "extra_drm": 0}
        shot = target_aa(record, {"type": "D", "codes": "L"})
        self.assertEqual(shot, {"base": 10, "strength": 40, "modifier": 5, "automatic_loss": True})
        shot = target_aa({**record, "mission": "strategic", "static": True, "determined": False, "divisor": 1},
                         {"type": "HB", "codes": ""})
        self.assertEqual(shot, {"base": 17, "strength": 17, "modifier": 4, "automatic_loss": False})

    def test_return_and_dispersal_order(self):
        self.assertEqual(bombing_aa_payload(12, "R*", "2"), (6, 0))
        self.assertEqual(bombing_aa_payload(12, "-", "1R"), (3, 3))
        self.assertEqual(bombing_aa_payload(12, "-", "-", extra_return=True), (0, 9))
        self.assertEqual(bombing_aa_payload(12, "-", "R", determined=True), (9, 0))
        self.assertEqual(bombing_aa_payload(12, "-", "R", determined=True, naval=True), (Fraction(27, 4), Fraction(9, 4)))

    def test_naval_heavy_split_separate_aa_charges_and_replenishment(self):
        ship = {"naval_ammo_spent": 2}
        for charge in range(1, 5):
            ship = expend_naval_aa(ship)
            self.assertEqual(ship["naval_aa_spent"], charge)
        self.assertEqual(naval_aa_points(14, ship["naval_aa_spent"], False), 2)
        self.assertEqual(naval_aa_points(14, ship["naval_aa_spent"], True), 14)
        self.assertEqual(naval_heavy_aa("DD", flotilla=True), Fraction(9, 10))
        self.assertEqual(naval_heavy_aa("CV"), Fraction(3, 5))
        fire = {"mission": "naval_bombing", "port": False, "aircraft": {"bomber": {"type": "HB", "strength": 6}},
                "sources": [{"id": "cruiser", "class": "ship", "points": "10", "heavy": "6", "spent": 3}]}
        self.assertEqual(naval_aa_expenditure(fire), {"cruiser"})
        self.assertFalse(naval_aa_expenditure({**fire, "port": True}))
        self.assertTrue(service_port_allowed("rearm_aa", "DD", "Small Port", "None"))
        self.assertFalse(service_port_allowed("rearm", "DD", "Small Port", "None"))
        self.assertEqual(complete_service({**ship, "naval_port_work": {"kind": "rearm_aa"}}), {"naval_ammo_spent": 2})


if __name__ == "__main__":
    unittest.main()
