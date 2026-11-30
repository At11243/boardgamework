from copy import deepcopy
from pathlib import Path
import unittest

import numpy as np
from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor, QImage, QPainter, QPen

from audit_tools.clean_woods import clean_woods_pixels, legible_number_box
from audit_tools.preview_feature_free import clean_water_pixels, has_positive_details
from audit_tools.review_training import export_reviews, merge_labels, role, validate_training_rows
from audit_tools.terrain import rgb_array
from audit_tools.terrain_cnn import corpus
from audit_tools.train_review_crossing import pixel_signature, select_training, threshold


class ReviewedTrainingTests(unittest.TestCase):
    def plan(self):
        return {"version": "native_artwork_visual_20261127", "rows": [{
            "key": ["Map 5", "FB-QG", 28, 93], "sheet": "woods-Map5-01", "panel": 10,
            "before": {"surface": "Land", "terrain": ["Woods"], "terrain_review_status": "Verified",
                       "review_status": "Suggested"},
            "patch": {"review_status": "Verified", "transport_review_status": "Verified"},
            "scope": "details and transport"}]}

    def test_export_only_component_actually_reviewed(self):
        plan = self.plan()
        original = deepcopy(plan)
        rows = export_reviews(plan)["labels"]
        self.assertEqual(len(rows), 6)
        self.assertEqual({r["label"] for r in rows}, {"No crossing"})
        self.assertEqual({r["kind"] for r in rows}, {"transport"})
        self.assertEqual(plan, original)
        del plan["rows"][0]["patch"]["transport_review_status"]
        plan["rows"][0]["before"]["transport_review_status"] = "Verified"
        self.assertEqual(export_reviews(plan)["labels"], [])

    def test_cnn_screened_but_visually_signed_off_batch_can_supply_labels(self):
        plan = self.plan()
        updated = {"source": "cnn_screened_visual_20261127", "edits": plan["rows"]}
        self.assertEqual(len(export_reviews(updated)["labels"]), 6)
        updated["source"] = "native_completion_visual_20261127"
        labels = export_reviews(updated)["labels"]
        self.assertEqual(len(labels), 6)
        self.assertEqual(labels[0]["provenance"]["plan_version"], updated["source"])
        updated["source"] = "unreviewed_model_prediction"
        with self.assertRaises(ValueError):
            export_reviews(updated)

    def test_in_progress_or_duplicate_training_truth_refused(self):
        for status in ("In progress", "Verified"):
            plan = self.plan()
            plan["rows"][0]["before"]["transport_review_status"] = status
            with self.assertRaises(ValueError):
                export_reviews(plan)
        plan = self.plan()
        plan["rows"].append(deepcopy(plan["rows"][0]))
        with self.assertRaises(ValueError):
            export_reviews(plan)

    def test_conflicting_labels_quarantined_not_overwritten(self):
        rows = export_reviews(self.plan())["labels"][:1]
        conflict = {**rows[0], "label": "Rail"}
        combined, conflicts = merge_labels([("first", {"labels": rows}), ("second", {"labels": [conflict]})])
        self.assertEqual(combined, [])
        self.assertEqual(len(conflicts), 1)
        combined, conflicts = merge_labels([("first", {"labels": rows}), ("second", {"labels": rows})])
        self.assertEqual(len(combined), 1)
        self.assertEqual(conflicts, [])

    def test_heldout_boards_never_selected_for_training(self):
        rows = [{"key": [b, "unused", 1, i], "side": 0, "role": role(b), "sources": ["review_20261127"]}
                for b in ("Map 5", "Map 8", "Map 9", "Map 11") for i in range(80)]
        selected = select_training(rows)
        self.assertEqual({r["key"][0] for r in selected}, {"Map 5"})
        self.assertEqual(len(selected), 64)

    def test_training_guard_rejects_changed_board_role_or_duplicate_edge(self):
        rows = export_reviews(self.plan())['labels']
        validate_training_rows(rows)
        rows[0]['role'] = 'evaluation'
        with self.assertRaisesRegex(ValueError, 'split'):
            validate_training_rows(rows)
        rows[0]['role'] = 'training'
        rows.append(deepcopy(rows[0]))
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            validate_training_rows(rows)

    def test_training_guard_rejects_prediction_as_label(self):
        rows = export_reviews(self.plan())['labels']
        rows[0]['label'] = 'Possible crossing'
        with self.assertRaisesRegex(ValueError, 'adjudicated'):
            validate_training_rows(rows)

    def test_reflected_pixel_duplicates_have_same_identity(self):
        pixels = np.arange(150, dtype=np.uint8).reshape(5, 10, 3)
        self.assertEqual(pixel_signature(pixels), pixel_signature(pixels[::-1, ::-1]))

    def test_threshold_rejects_calibration_errors_and_small_support(self):
        rows = [{"actual": "No crossing", "prediction": "No crossing", "margin": 4.} for _ in range(30)]
        rows.append({"actual": "Crossing", "prediction": "No crossing", "margin": 3.})
        self.assertGreater(threshold(rows), 3.)
        self.assertIsNone(threshold(rows[:10]))

    def test_corpus_snapshot_does_not_read_or_mutate_live_mapping(self):
        mapping = {"hexes": [{"key": ["Map 5", "FB-QG", 28, 93],
                               "properties": {"surface": "Land", "terrain": ["Woods"], "review_status": "Verified"}}]}
        original = deepcopy(mapping)
        self.assertEqual(corpus(Path("unread-live-path.json"), [], mapping_data=mapping)[0][1], "Woods")
        self.assertEqual(mapping, original)

    def woodland(self, grid=True):
        image = QImage(100, 100, QImage.Format.Format_RGB32)
        image.fill(QColor(197, 197, 162))
        vertices = ((50, 5), (90, 28), (90, 72), (50, 95), (10, 72), (10, 28))
        painter = QPainter(image)
        for x, y in ((25, 32), (65, 32), (25, 61), (65, 61)):
            painter.fillRect(x, y, 10, 10, QColor(2, 79, 3))
        if grid:
            painter.setPen(QPen(QColor(0, 0, 0), 2))
            for a, b in zip(vertices, (*vertices[1:], vertices[0])):
                painter.drawLine(QPointF(*a), QPointF(*b))
        painter.end()
        return rgb_array(image), {"bbox": (0, 0, 100, 100), "vertices": vertices}

    def test_strict_woodland_rejects_extra_ink_and_missing_grid(self):
        pixels, geometry = self.woodland()
        self.assertTrue(clean_woods_pixels(pixels, geometry))
        for color in ((0, 111, 152), (0, 0, 0), (153, 157, 111), (255, 255, 255)):
            changed = pixels.copy()
            changed[50:53, 45:55] = color
            self.assertFalse(clean_woods_pixels(changed, geometry))
        self.assertFalse(clean_woods_pixels(*self.woodland(grid=False)))

    def test_water_copy_preserves_source_and_rejects_black_route(self):
        woods, geometry = self.woodland()
        image = QImage(100, 100, QImage.Format.Format_RGB32)
        image.fill(QColor(0, 111, 152))
        painter = QPainter(image)
        painter.setPen(QPen(QColor(0, 0, 0), 2))
        vertices = geometry["vertices"]
        for a, b in zip(vertices, (*vertices[1:], vertices[0])):
            painter.drawLine(QPointF(*a), QPointF(*b))
        painter.end()
        pixels = rgb_array(image)
        original = pixels.copy()
        self.assertTrue(clean_water_pixels(pixels, geometry))
        np.testing.assert_array_equal(pixels, original)
        pixels[50, 20:80] = 0
        self.assertFalse(clean_water_pixels(pixels, geometry))

    def test_manual_positive_details_are_never_empty_feature_candidates(self):
        self.assertFalse(has_positive_details({"port": {"type": "None", "name": "", "facilities": "Absent"}}))
        for props in ({"port": {"type": "None", "facilities": "Present"}},
                      {"settlement": {"type": "Unknown", "name": "Manual name"}},
                      {"reefs": "Present"}, {"hexsides": {"2": {"waterway": "Minor River"}}}):
            self.assertTrue(has_positive_details(props))

    def test_erased_or_short_numbering_is_deferred_without_claiming_ocr(self):
        pixels, geometry = self.woodland()
        pixels[:] = (197, 197, 162)
        for x in (34, 42, 50, 58):
            pixels[19:28, x:x + 3] = 0
        self.assertTrue(legible_number_box(pixels, geometry))
        clipped = pixels.copy()
        clipped[19:25] = (197, 197, 162)
        self.assertFalse(legible_number_box(clipped, geometry))
        short = pixels.copy()
        short[:, :42] = (197, 197, 162)
        short[:, 53:] = (197, 197, 162)
        self.assertFalse(legible_number_box(short, geometry))


if __name__ == "__main__":
    unittest.main()
