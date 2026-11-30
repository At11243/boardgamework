import unittest

from rules.scenario_setup import preview_national_region


class ScenarioSetupTests(unittest.TestCase):
    def test_border_encloses_region_and_unknown_is_not_a_wall(self):
        terrain = {0: {"surface": "Land", "review_status": "Verified", "hexsides": {
            str(side): {"border": "International Border"} for side in range(6)
        }}}
        neighbors = lambda key: [(index + 1, index, (index + 3) % 6) for index in range(6)]
        self.assertEqual(preview_national_region(0, terrain, neighbors), ({0}, ""))
        terrain[0]["hexsides"]["0"]["border"] = "Unknown"
        self.assertIn("unresolved", preview_national_region(0, terrain, neighbors)[1])
        terrain[1] = {"surface": "Land", "review_status": "Verified", "hexsides": {
            "3": {"border": "None"}
        }}
        terrain[0]["hexsides"]["0"]["border"] = "International Border"
        self.assertIn("disagree", preview_national_region(0, terrain, neighbors)[1])
