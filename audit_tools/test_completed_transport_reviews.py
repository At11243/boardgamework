import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QPushButton
from rapid_map_reviewer import RapidMapReviewer
from audit_tools.completed_transport_reviews import merge_observations


class CompletedEvidenceTests(unittest.TestCase):
    def test_disagreement_and_deferral_withhold_both_labels(self):
        prior = {"binary_label": "Crossing"}
        for label in ("No crossing", "Deferred"):
            result = merge_observations(prior, [{"label": label}])
            self.assertEqual(result["state"], "withheld")
            self.assertNotIn("binary_label", result)
            self.assertEqual(result["historical"], prior)

    def test_blind_and_assisted_controls(self):
        app = QApplication.instance() or QApplication([])
        with TemporaryDirectory(dir=".") as folder, patch("rapid_map_reviewer.project_dir", Path(folder)):
            for assisted, blind in ((False, False), (True, True), (True, False)):
                window = RapidMapReviewer(assisted_review=assisted, blind_review=blind)
                buttons = [b.text() for b in window.findChildren(QPushButton)]
                self.assertEqual("Shared-edge evidence" in buttons, assisted and not blind)
                self.assertEqual(window.proposal_btn.isHidden(), blind)
                self.assertIsNone(window.evidence_cache)
                if blind:
                    window.queue = [{"key": ["Map 8", "FB-PF", 33, 61]}]
                    window.show_shared_edge_evidence()
                    window.load_model_proposals()
                    self.assertIsNone(window.evidence_cache)
                window.close()
            self.assertFalse(list(Path(folder).iterdir()))
