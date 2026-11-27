import unittest

import numpy as np

from audit_tools.transport_cnn import (
    aligned_crossing_patch_grids, crossing_patch_grids, fit, forward, forward_crossing,
    kernel_width, patch_grid,
)


class TransportCNNTests(unittest.TestCase):
    def test_straight_approach_pairs_share_a_column_and_exclude_grid_line(self):
        image = np.broadcast_to(np.arange(45, dtype=np.uint8)[None, :, None], (49, 45, 3)).copy()
        image[24] = 255
        _, paired = aligned_crossing_patch_grids(image)
        for region in paired[3:6]:
            np.testing.assert_array_equal(region[:, :75], region[:, 75:])
        self.assertLess(max(region.max() for region in paired), 0.2)

    def test_matched_branch_requires_ink_in_both_approaches(self):
        image = np.zeros((49, 45, 3), dtype=np.uint8)
        image[:24, 21:24] = 255
        one = aligned_crossing_patch_grids(image)
        image[25:, 21:24] = 255
        two = aligned_crossing_patch_grids(image)
        weights = fit([(two, 1)], 0, multiscale=True, matched=True)
        weights[2].fill(1)
        weights[3].fill(0)
        _, one_embedding, _ = forward_crossing(one, weights, matched=True)
        _, two_embedding, _ = forward_crossing(two, weights, matched=True)
        self.assertEqual(np.count_nonzero(one_embedding[48:]), 0)
        self.assertGreater(np.count_nonzero(two_embedding[48:]), 0)

    def test_two_branch_fit_updates_both_filters(self):
        empty = np.zeros((49, 35, 3), dtype=np.uint8)
        stroke = empty.copy()
        stroke[:, 16:19] = 255
        patches = [crossing_patch_grids(image) for image in (empty, stroke)]
        examples = list(zip(patches, (0, 1))) * 4
        initial = fit(examples, 0, multiscale=True)
        weights = fit(examples, 18, multiscale=True)
        self.assertEqual(sum(weight.size for weight in weights), 2754)
        for branch in (0, 2):
            self.assertFalse(np.array_equal(initial[branch], weights[branch]))
        self.assertEqual([int(forward_crossing(item, weights)[0].argmax()) for item in patches], [0, 1])

    def test_wider_kernel_keeps_native_pixels_and_prediction_shape(self):
        image = np.zeros((25, 25, 3), dtype=np.uint8)
        patches = patch_grid(image, kernel_size=9)
        weights = fit([(patches, 0), (patches, 1)], 1)
        self.assertEqual(kernel_width(weights), 9)
        self.assertEqual(sum(weight.size for weight in weights), 2050)
        self.assertEqual(forward(patches, weights)[0].shape, (2,))

    def test_sixteen_filters_do_not_imply_peak_pooling(self):
        image = np.zeros((49, 35, 3), dtype=np.uint8)
        patches = patch_grid(image, kernel_size=9)
        weights = fit([(patches, 0), (patches, 1)], 1, filters=16)
        self.assertEqual(sum(weight.size for weight in weights), 4098)
        _, embedding, _ = forward(patches, weights)
        self.assertEqual(embedding.shape, (96,))

    def test_local_contrast_removes_constant_background(self):
        constant = np.full((21, 21, 3), 127, dtype=np.uint8)
        self.assertTrue(all(np.count_nonzero(region) == 0
                            for region in patch_grid(constant, local_contrast=True)))

    def test_peak_pooling_learns_sparse_stroke(self):
        empty = np.zeros((21, 21, 3), dtype=np.uint8)
        stroke = empty.copy()
        stroke[:, 9:12] = 255
        patches = [patch_grid(image) for image in (empty, stroke)]
        weights = fit(list(zip(patches, (0, 1))) * 4, 18, peak_pooling=True)
        self.assertEqual(sum(weight.size for weight in weights), 802)
        self.assertEqual([int(forward(item, weights)[0].argmax()) for item in patches], [0, 1])
