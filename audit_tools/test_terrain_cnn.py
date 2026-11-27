import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from audit_tools.relief_features import relief_boundary_reason, relief_review_reasons, relief_vertex_water
from audit_tools.preview_woods import eligible_woods
from audit_tools.woods_verification import plain_woods, water_at_woods_boundary, wooded_relief, woods_with_lakes
from audit_tools.terrain_cnn import (
    CLASSES, calibration_cutoffs, image_patches, outcomes, read_crops, save_crops, score_views, terrain_target,
)
from audit_tools.transport_cnn import fit


class TerrainCNNTests(unittest.TestCase):
    def test_woods_lakes_requires_interior_lake_dots_and_rejects_boundary_water(self):
        pixels = np.full((80, 80, 3), (197, 197, 162), dtype=np.uint8)
        geometry = {'bbox': (0, 0, 80, 80), 'vertices': ((40, 5), (74, 22), (74, 58),
                                                       (40, 75), (6, 58), (6, 22))}
        for x, y in ((19, 27), (52, 27), (19, 46), (52, 46)):
            pixels[y:y + 8, x:x + 9] = (2, 79, 3)
        pixels[32:38, :5] = (0, 111, 152)
        self.assertFalse(woods_with_lakes(pixels, geometry))
        pixels[27:34, 37:43] = (0, 111, 152)
        pixels[45:51, 36:43] = (0, 111, 152)
        self.assertTrue(woods_with_lakes(pixels, geometry))
        pixels[36:41, 7:11] = (0, 111, 152)
        self.assertFalse(woods_with_lakes(pixels, geometry))

    def test_woods_water_distinguishes_adjacent_water_from_inside_hex(self):
        pixels = np.full((80, 80, 3), (197, 197, 162), dtype=np.uint8)
        g = {'bbox': (0, 0, 80, 80), 'vertices': ((40, 5), (74, 22), (74, 58),
                                               (40, 75), (6, 58), (6, 22))}
        self.assertEqual(water_at_woods_boundary(pixels, g), 'none')
        pixels[35:39, 1:4] = (0, 111, 152)
        self.assertEqual(water_at_woods_boundary(pixels, g), 'outside')
        pixels[37, 6] = (110, 144, 122)
        self.assertEqual(water_at_woods_boundary(pixels, g), 'touching')

    def test_wooded_relief_needs_both_signals(self):
        pixels = np.full((80, 80, 3), (153, 157, 111), dtype=np.uint8)
        g = {'bbox': (0, 0, 80, 80), 'vertices': ((40, 0), (78, 20), (78, 60),
                                               (40, 80), (2, 60), (2, 20))}
        self.assertFalse(wooded_relief(pixels, g, 'Hills'))
        for x, y in ((16, 24), (53, 26), (19, 47), (53, 47)):
            pixels[y:y + 8, x:x + 9] = (2, 79, 3)
        self.assertTrue(wooded_relief(pixels, g, 'Hills'))
        self.assertFalse(wooded_relief(pixels, g, 'Mountain'))

    def test_woods_queue_accepts_only_unreviewed_inland_single_terrain(self):
        row = {'pending': {'terrain': True, 'details': True},
               'terrain_suggestion': {'surface': 'Land', 'terrain': ['Woods']}}
        self.assertTrue(eligible_woods(row, {}))
        self.assertTrue(eligible_woods(row, {'review_status': 'Suggested', 'surface': 'Land', 'terrain': ['Steppe']}))
        for props in ({'review_status': 'Verified'}, {'review_status': 'In progress'},
                      {'terrain_review_status': 'Verified'}, {'surface': 'Mixed land/water'},
                      {'review_status': 'Suggested', 'surface': 'Land', 'terrain': ['Steppe', 'Lakes']}):
            self.assertFalse(eligible_woods(row, props))
        row['terrain_suggestion']['terrain'].insert(0, 'Hills')
        self.assertFalse(eligible_woods(row, {}))

    def test_woods_check_requires_tree_symbols_and_rejects_mixed_relief(self):
        pixels = np.full((80, 80, 3), (197, 197, 162), dtype=np.uint8)
        geometry = {'bbox': (0, 0, 80, 80), 'vertices': ((40, 0), (78, 20), (78, 60),
                                                       (40, 80), (2, 60), (2, 20))}
        self.assertFalse(plain_woods(pixels, geometry))
        for x, y in ((16, 24), (53, 26), (19, 47), (53, 47)):
            pixels[y:y + 8, x:x + 9] = (2, 79, 3)
        self.assertTrue(plain_woods(pixels, geometry))
        pixels[29:38, 33:43] = (153, 157, 111)
        self.assertFalse(plain_woods(pixels, geometry))

    def test_relief_boundary_compares_both_banks(self):
        strip = np.full((25, 68, 3), (153, 157, 111), dtype=np.uint8)
        strip[12] = (29, 31, 28)
        strip[:, 30:33] = (29, 31, 28)
        self.assertIsNone(relief_boundary_reason(strip))
        strip[17:21, 10:23] = (83, 71, 46)
        self.assertEqual(relief_boundary_reason(strip), 'Brown relief ink near shared hexside')
        self.assertEqual(relief_boundary_reason(strip[::-1, ::-1]), 'Brown relief ink near shared hexside')

    def test_relief_boundary_detects_repeated_marks_beyond_grid(self):
        strip = np.full((25, 68, 3), (153, 157, 111), dtype=np.uint8)
        strip[12] = (29, 31, 28)
        for position in (10, 25, 40):
            strip[3:12, position:position + 4] = (29, 31, 28)
        self.assertEqual(relief_boundary_reason(strip), 'Repeated dark marks beside shared hexside')
        self.assertEqual(relief_boundary_reason(strip[::-1, ::-1]), 'Repeated dark marks beside shared hexside')
        self.assertEqual(relief_boundary_reason(None), 'Incomplete hexside artwork')

    def test_relief_corner_checks_adjacent_water_within_three_pixels(self):
        pixels = np.full((68, 68, 3), (153, 157, 111), dtype=np.uint8)
        geometry = {'bbox': (0, 0, 68, 68), 'vertices': ((34, 4), (62, 19), (62, 49),
                                                       (34, 64), (6, 49), (6, 19))}
        pixels[:2, :3] = (0, 111, 152)
        self.assertFalse(relief_vertex_water(pixels, geometry))
        pixels[2:4, 33:35] = (82, 130, 150)
        self.assertTrue(relief_vertex_water(pixels, geometry))

    def test_relief_gate_finds_small_marks_and_ignores_neighboring_ink(self):
        pixels = np.full((60, 60, 3), (119, 123, 79), dtype=np.uint8)
        geometry = {'bbox': (0, 0, 60, 60), 'vertices': ((30, 0), (58, 15), (58, 45),
                                                       (30, 60), (2, 45), (2, 15))}
        pixels[:, :3] = (0, 111, 152)
        self.assertEqual(relief_review_reasons(pixels, geometry, 'Mountain'), [])
        pixels[23:29, 24:30] = (0, 111, 152)
        pixels[36:41, 35:40] = (2, 79, 3)
        reasons = relief_review_reasons(pixels, geometry, 'Mountain')
        self.assertIn('Possible lake dots', reasons)
        self.assertIn('Possible woods', reasons)
        self.assertIn('Water or river near hex edge', reasons)

    def test_relief_gate_detects_near_edge_water_and_heavy_ink(self):
        pixels = np.full((60, 60, 3), (119, 123, 79), dtype=np.uint8)
        geometry = {'bbox': (0, 0, 60, 60), 'vertices': ((30, 0), (58, 15), (58, 45),
                                                       (30, 60), (2, 45), (2, 15))}
        pixels[20:38, 4:5] = (110, 144, 122)
        pixels[20:38, 55:57] = (83, 71, 46)
        reasons = relief_review_reasons(pixels, geometry, 'Mountain')
        self.assertIn('Water or river near hex edge', reasons)
        self.assertIn('Heavy line or hexside ink', reasons)

    def test_multiple_terrain_features_are_other(self):
        self.assertEqual(terrain_target(['Steppe']), 'Steppe')
        self.assertEqual(terrain_target(['Steppe', 'Lakes']), 'Other')
        self.assertEqual(terrain_target(['Glacier']), 'Other')

    def test_dual_input_preserves_color_and_removes_outside_hex_artwork(self):
        pixels = np.full((24, 24, 3), (206, 204, 164), dtype=np.uint8)
        mask = np.ones(pixels.shape[:2], dtype=bool)
        mask[:3] = False
        pixels[:3] = (0, 111, 152)
        patches = image_patches(pixels, mask, True)
        for region in patches:
            self.assertEqual(region.shape[1], 150)
            np.testing.assert_allclose(region[:, :75].reshape(-1, 3, 25).mean(axis=(0, 2)),
                                       np.array((206, 204, 164)) / 255, rtol=1e-5)
            self.assertFalse(region[:, 75:].any())

    def test_training_and_scoring_support_more_than_two_classes(self):
        patches = [np.ones((3, 75), dtype=np.float32)]
        examples = [(patches, index) for index in range(len(CLASSES))]
        weights = fit(examples, 1, balanced=True, peak_pooling=True, filters=16, class_count=len(CLASSES))
        self.assertEqual(weights[-1].shape, (len(CLASSES),))
        prediction, margin = score_views((patches, patches), weights)
        self.assertIn(prediction, CLASSES)
        self.assertGreaterEqual(margin, 0)

    def test_cached_crops_preserve_artwork_and_labels(self):
        pixels = np.full((24, 24, 3), (206, 204, 164), dtype=np.uint8)
        mask = np.ones(pixels.shape[:2], dtype=bool)
        original = (('Map 8', 'FB-OF', 1, 2), 'Steppe', 'visual', pixels, mask)
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'crops.npz'
            save_crops(path, [original])
            restored, = read_crops(path)
            self.assertEqual(restored[:3], original[:3])
            np.testing.assert_array_equal(restored[3], pixels)
            np.testing.assert_array_equal(restored[4], mask)
        patches = image_patches(pixels, mask, 'palette')
        self.assertTrue(all(region.shape[1] == 275 for region in patches))

    def test_cutoff_requires_support_and_defers_other(self):
        rows = [dict(prediction='Steppe', label='Steppe', margin=2.)] * 5
        rows += [dict(prediction='Steppe', label='Other', margin=1.)]
        rows += [dict(prediction='Woods', label='Woods', margin=3.)] * 4
        rows += [dict(prediction='Other', label='Other', margin=4.)] * 5
        cutoffs = calibration_cutoffs(rows)
        self.assertEqual(set(cutoffs), {'Steppe'})
        self.assertEqual(outcomes(rows, cutoffs), {'correct': 5, 'wrong': 0, 'deferred': 10})
