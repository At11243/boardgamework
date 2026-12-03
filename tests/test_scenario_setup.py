import unittest

from rules.scenario_setup import enclosed_water_nation, preview_national_region


class ScenarioSetupTests(unittest.TestCase):
    def test_enclosed_water_inherits_only_a_complete_unanimous_painted_ring(self):
        terrain = {0: {"surface": "Water", "terrain_review_status": "Verified"}}
        terrain.update({site: {"starting_nation": "Finland"} for site in range(1, 7)})
        ring = [(site, site - 1) for site in range(1, 7)]
        self.assertEqual(enclosed_water_nation(0, terrain, lambda _: ring), "Finland")
        self.assertIsNone(enclosed_water_nation(0, terrain, lambda _: ring[:-1]))
        self.assertIsNone(enclosed_water_nation(0, terrain, lambda _: [*ring[:-1], (1, 5)]))
        terrain[6]["starting_nation"] = "Sweden"
        self.assertIsNone(enclosed_water_nation(0, terrain, lambda _: ring))
        del terrain[6]["starting_nation"]
        self.assertIsNone(enclosed_water_nation(0, terrain, lambda _: ring))
        terrain[6]["starting_nation"] = "Finland"
        terrain[0]["terrain_review_status"] = "Suggested"
        self.assertIsNone(enclosed_water_nation(0, terrain, lambda _: ring))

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

    def test_island_uses_verified_coast_and_reports_the_first_unresolved_edge(self):
        terrain = {0: {"surface": "Mixed land/water", "review_status": "Verified"}}
        terrain.update({key: {"surface": "Water", "review_status": "Verified"} for key in range(1, 7)})
        neighbors = lambda key: [(index + 1, index, (index + 3) % 6) for index in range(6)]
        flags = {"outlined": True, "allow_coast_only": True}
        self.assertEqual(preview_national_region(0, terrain, neighbors, **flags), ({0}, ""))
        terrain[4]["review_status"] = "Suggested"
        edges = []

        def report_edge(key, side, neighbor):
            edges.append((key, side, neighbor))
            return f" Check {neighbor}."

        region, reason = preview_national_region(0, terrain, neighbors, report_edge=report_edge, **flags)
        self.assertFalse(region)
        self.assertIn("Check 4.", reason)
        self.assertEqual(edges, [(0, 3, 4)])

    def test_enclave_crosses_water_but_assigns_only_land(self):
        wall = {"border": "International Border"}
        terrain = {key: {"surface": "Water" if key == 1 else "Mixed land/water", "review_status": "Verified",
                         "hexsides": {str(side): wall for side in range(6)}} for key in range(3)}
        links = {0: [1, 10, 11, 12, 13, 14], 1: [2, 15, 16, 0, 17, 18],
                 2: [19, 20, 21, 1, 22, 23]}
        for key, sides in {0: (0,), 1: (0, 3), 2: (3,)}.items():
            for side in sides:
                del terrain[key]["hexsides"][str(side)]
        neighbors = lambda key: [(neighbor, side, (side + 3) % 6) for side, neighbor in enumerate(links[key])]
        self.assertEqual(preview_national_region(0, terrain, neighbors, outlined=True, through_water=True), ({0, 2}, ""))
        terrain[2]["review_status"] = "Suggested"
        self.assertIn("unverified", preview_national_region(1, terrain, neighbors, outlined=True, through_water=True)[1])
        skipped = []
        self.assertEqual(
            preview_national_region(2, terrain, neighbors, outlined=True, through_water=True, report_unverified=skipped.extend),
            ({0}, ""),
        )
        self.assertEqual(skipped, [2])
        skipped.clear()
        del terrain[2]["hexsides"]["0"]
        incomplete = lambda key: neighbors(key) if key in links else []
        region, reason = preview_national_region(
            0, terrain, incomplete, outlined=True, through_water=True, report_unverified=skipped.extend,
        )
        self.assertFalse(region)
        self.assertIn("edge", reason)
        self.assertEqual(skipped, [])

    def test_blank_territory_fill_uses_nationality_even_without_terrain(self):
        terrain = {key: {"starting_nation": "Finland"} for key in range(2, 12)}
        terrain[1] = {"surface": "Water", "review_status": "Verified"}
        terrain[10]["starting_nation"] = "Sweden"
        terrain[0] = {"hexsides": {"0": {"border": "International Border"}}}
        links = {0: [1, 2, 3, 4, 5, 6], 1: [7, 8, 9, 0, 10, 11]}
        neighbors = lambda key: [(neighbor, side, (side + 3) % 6) for side, neighbor in enumerate(links.get(key, ()))]
        self.assertEqual(preview_national_region(0, terrain, neighbors, painted_boundary=True), ({0, 1}, ""))
        self.assertIn("unassigned", preview_national_region(2, terrain, neighbors, painted_boundary=True)[1])
        terrain[5] = {"surface": "Water", "review_status": "Verified"}
        region, reason = preview_national_region(0, terrain, neighbors, painted_boundary=True)
        self.assertFalse(region)
        self.assertIn("edge", reason)
