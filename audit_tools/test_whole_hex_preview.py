import unittest
from unittest.mock import patch

import numpy as np

from audit_tools.auto_verify_water import WATER
from audit_tools.rail_subtypes import extended_rail_ties, palette_gauge, parallel_rail_score, rail_detail_review
from audit_tools.terrain_component_audit import inset_texture_mask
from audit_tools.whole_hex_preview import grid_only_water_image


class WholeHexPreviewTests(unittest.TestCase):
    def test_extended_rail_ties_requires_local_widening(self):
        strip = np.full((157, 69, 3), 200, dtype=np.uint8)
        strip[:, 32:35] = 75, 75, 64
        self.assertEqual(extended_rail_ties(strip, 1), 0)
        strip[36:39, 27:40] = 75, 75, 64
        strip[122:125, 27:40] = 75, 75, 64
        self.assertEqual(extended_rail_ties(strip, 1), 2)

    def test_rail_evidence_defers_a_road_suggestion(self):
        strip = np.full((49, 69, 3), 200, dtype=np.uint8)
        strip[:, 28] = 75, 75, 64
        capacity = lambda pixels: ("Low", 1.0)
        self.assertEqual(rail_detail_review(strip, "Road/track", "Road/track", capacity, .25),
                         (None, "Possible rail under road suggestion"))
        self.assertEqual(rail_detail_review(strip, "Rail", "Rail", capacity, .25),
                         ("Broad Gauge Low Cap RR", None))
        strip[:, 35] = 75, 75, 64
        self.assertEqual(rail_detail_review(strip, "Rail", "Rail", capacity, .25),
                         (None, "Rail capacity models disagree"))

    def test_parallel_score_separates_single_and_paired_rails(self):
        strip = np.tile(WATER, (49, 69, 1))
        strip[:, 28] = 75, 75, 64
        self.assertEqual(parallel_rail_score(strip, 1), 0)
        strip[:, 35] = 75, 75, 64
        self.assertEqual(parallel_rail_score(strip, 1), 1)

    def test_texture_inset_does_not_mutate_lake_mask(self):
        mask = np.ones((40, 40), dtype=bool)
        inset = inset_texture_mask(mask)
        self.assertTrue(mask.all())
        self.assertTrue(inset[6:34, 6:34].all())
        self.assertEqual(inset.sum(), 28 * 28)

    def test_water_edge_rejects_wide_overprint(self):
        strip = np.tile(WATER, (49, 69, 1))
        strip[23:26] = 0
        with patch("audit_tools.whole_hex_preview.plain_water_edges", return_value=True), \
                patch("audit_tools.whole_hex_preview.edge_sample", return_value=strip):
            self.assertTrue(grid_only_water_image(None, None))
            strip[21:28, 8:12] = 0
            self.assertFalse(grid_only_water_image(None, None))

    def test_palette_gauge_defers_equal_votes(self):
        strip = np.tile(WATER, (49, 69, 1))
        strip[:, 20:24] = 29, 31, 28
        self.assertEqual(palette_gauge(strip), 0)
        strip[:, 30:34] = 75, 75, 64
        self.assertIsNone(palette_gauge(strip))
        strip[:, 20:24] = WATER
        self.assertEqual(palette_gauge(strip), 1)
