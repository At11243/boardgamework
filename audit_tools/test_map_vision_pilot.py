"""Focused checks of the map vision feature and held-out training boundary."""
import unittest

import numpy as np

from audit_tools.map_vision_pilot import (
    WATER, board_confusions, compact_lake_dots, crossing_stroke_review, line_continuity_features, possible_ferry,
    vertex_crossing_score, water_dominated_edge,
    water_supported_stroke,
)


class MapVisionPilotTests(unittest.TestCase):
    def test_crossing_review_distinguishes_dashed_tracks_from_water_artwork(self):
        strip = np.full((49, 69, 3), 200, dtype=np.uint8)
        for start in (7, 16, 31, 40):
            strip[start:start + 4, 33:36] = 29, 31, 28
        self.assertEqual(crossing_stroke_review(strip), "Possible dashed crossing")
        strip[:24, :33] = WATER
        strip[:24, 36:] = WATER
        self.assertIsNone(crossing_stroke_review(strip, allow_bend=True))

    def test_ambiguous_approaches_require_a_shared_edge_position(self):
        strip = np.full((49, 69, 3), 200, dtype=np.uint8)
        strip[12:20, 32:35] = 35
        strip[29:37, 32:35] = 35
        self.assertIsNone(crossing_stroke_review(strip))
        self.assertEqual(crossing_stroke_review(strip, allow_bend=True), "Possible crossing with a bend")
        strip[29:37, 32:35] = 200
        strip[29:37, 52:55] = 35
        self.assertIsNone(crossing_stroke_review(strip, allow_bend=True))

    def test_lake_dots_require_filled_components(self):
        blue = np.zeros((48, 48), dtype=bool)
        blue[4:23, 5:7] = True
        blue[19:21, 5:20] = True
        self.assertEqual(compact_lake_dots(blue), 0)
        blue[27:33, 25:31] = True
        self.assertEqual(compact_lake_dots(blue), 1)

    def test_possible_ferry_requires_water_and_gaps(self):
        strip = np.tile(WATER, (49, 69, 1))
        for start in (7, 16, 31, 40):
            strip[start:start + 4, 33:36] = 29, 31, 28
        self.assertTrue(possible_ferry(strip))
        self.assertTrue(possible_ferry(strip[::-1, ::-1]))
        strip[:, 33:36] = 29, 31, 28
        self.assertFalse(possible_ferry(strip))
        strip[:] = 200
        for start in (7, 16, 31, 40):
            strip[start:start + 4, 33:36] = 29, 31, 28
        self.assertFalse(possible_ferry(strip))

    def test_coastal_stroke_checks_local_flanks_and_open_water_approach(self):
        strip = np.full((49, 69, 3), 200, dtype=np.uint8)
        strip[:24] = WATER
        strip[:, 33:36] = 15
        self.assertFalse(water_dominated_edge(strip))
        self.assertTrue(water_supported_stroke(strip))
        self.assertTrue(water_supported_stroke(strip[::-1, ::-1]))
        # Nearby water can occupy most of an approach while a road stays on land.
        strip[:24, 24:45] = 200
        strip[:, 33:36] = 15
        self.assertFalse(water_supported_stroke(strip))
        # A narrow band of water is consistent with a river under a crossing.
        strip[:] = 200
        strip[13:23] = WATER
        strip[:, 33:36] = 15
        self.assertFalse(water_supported_stroke(strip))

    def test_vertex_score_requires_evidence_on_both_approaches(self):
        strip = np.full((49, 69, 3), 200, dtype=np.uint8)
        strip[:24, 7:10] = 40
        self.assertEqual(vertex_crossing_score(strip), 0)
        strip[25:, 7:10] = 40
        self.assertEqual(vertex_crossing_score(strip), 1)
        self.assertEqual(vertex_crossing_score(strip[::-1, ::-1]), 1)
        strip[25:, 7:10] = WATER
        self.assertEqual(vertex_crossing_score(strip), 0)

    def test_water_check_requires_both_approaches(self):
        strip = np.full((49, 60, 3), 200, dtype=np.uint8)
        strip[:20, :30] = WATER
        self.assertFalse(water_dominated_edge(strip))
        strip[-20:, :20] = WATER
        self.assertFalse(water_dominated_edge(strip))
        strip[-20:, 20] = WATER
        self.assertTrue(water_dominated_edge(strip))

    def test_continuity_needs_a_dark_mark_on_both_sides(self):
        strip = np.full((49, 69, 3), 200.0)
        strip[:, 33:36] = 35
        feature_vector = line_continuity_features(strip, strip.mean(axis=2))
        self.assertEqual(max(feature_vector), 1)
        strip[25:, 33:36] = (0, 100, 150)
        feature_vector = line_continuity_features(strip, strip.mean(axis=2))
        self.assertEqual(max(feature_vector), 0)

    def test_designated_holdout_never_enters_training(self):
        boards = ("Map 5", "Map 6", "Map 8")
        rows = [
            {"key": [board], "fold": board, "features": [value], "label": label,
             "holdout": board == "Map 8"}
            for board in boards
            for label, value in (("Lakes", 10), ("No lakes", 0))
        ]
        # If these extreme observations leaked into training, the development
        # board centroids would call the two classes in the wrong order.
        rows[-2]["features"] = [-100]
        rows[-1]["features"] = [100]
        metrics = board_confusions(rows, ("Lakes", "No lakes"), lambda row: row["label"])
        for board in boards[:2]:
            self.assertEqual(metrics[board]["confusion"], {"Lakes → Lakes": 1, "No lakes → No lakes": 1})
        self.assertEqual(metrics["Map 8"]["confusion"], {"Lakes → No lakes": 1, "No lakes → Lakes": 1})
