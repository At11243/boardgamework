from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from audit_tools.model_agreement import agreement_counts, load_cnn, margin_review_counts
from audit_tools.transport_cnn import aligned_crossing_patch_grids, crossing_patch_grids, fit, forward_crossing


class ModelAgreementTests(unittest.TestCase):
    def test_saved_opposite_average_is_invariant_to_hex_direction(self):
        image = np.random.default_rng(1).integers(0, 255, size=(49, 41, 3), dtype=np.uint8)
        weights = fit([(aligned_crossing_patch_grids(image), 1)], 0, multiscale=True, matched=True)
        fields = ("kernel", "bias", "context_kernel", "context_bias", "head", "intercept")
        with TemporaryDirectory() as folder:
            path = Path(folder) / "matched.npz"
            np.savez_compressed(path, **dict(zip(fields, weights)), classes=("No crossing", "Crossing"),
                                contrast=True, layout="matched", average_opposite=True)
            classify = load_cnn(path)
        self.assertEqual(classify(image), classify(image[::-1, ::-1]))

    def test_loads_two_branch_artifact_with_reflections(self):
        image = np.zeros((49, 35, 3), dtype=np.uint8)
        image[:, 15:18] = 255
        grids = crossing_patch_grids(image, contrast=True)
        weights = fit([(grids, 1)], 0, multiscale=True)
        fields = ("kernel", "bias", "context_kernel", "context_bias", "head", "intercept")
        classes = ("No crossing", "Crossing")
        with TemporaryDirectory() as folder:
            path = Path(folder) / "crossing.npz"
            np.savez_compressed(path, **dict(zip(fields, weights)), classes=classes, contrast=True)
            predict_crossing = load_cnn(path, average_reflections=True)
        reflected = crossing_patch_grids(image[:, ::-1], contrast=True)
        scores = (forward_crossing(grids, weights)[0] + forward_crossing(reflected, weights)[0]) / 2
        label, margin = predict_crossing(image)
        self.assertEqual(label, classes[int(scores.argmax())])
        self.assertAlmostEqual(margin, abs(scores[1] - scores[0]))

    def test_margin_defers_low_score_agreements_and_all_disagreements(self):
        self.assertEqual(margin_review_counts([
            {"actual": "Rail", "baseline": "Rail", "cnn": "Rail", "cnn_margin": 0.1},
            {"actual": "Rail", "baseline": "Rail", "cnn": "No crossing", "cnn_margin": 10},
            {"actual": "Rail", "baseline": "Rail", "cnn": "Rail", "cnn_margin": 0.5},
            {"actual": "Rail", "baseline": "Road/track", "cnn": "Road/track", "cnn_margin": 1},
        ], 0.5), {"accepted_correct": 1, "accepted_wrong": 1, "deferred": 2})

    def test_wrong_agreement_is_counted_separately_from_disagreement(self):
        self.assertEqual(agreement_counts([
            ("Rail", "Rail", "Rail"),
            ("Rail", "Road/track", "Road/track"),
            ("Rail", "Rail", "No crossing"),
        ]), {"total": 3, "agreed_correct": 1, "agreed_wrong": 1, "disagreed": 1})
