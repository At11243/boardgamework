from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from audit_tools.apply_cnn_visual_review import apply_review, plan_review
from audit_tools.model_agreement import load_cnn
from audit_tools.transport_cnn import fit, forward, palette_crossing_grid


class CNNVisualReviewTests(unittest.TestCase):
    def fixture(self):
        key = ["Map 9", "FB-RF", 10, 63]
        data = {"future_metadata": [0, None], "hexes": [
            {"key": key, "properties": {"terrain": ["Steppe"], "surface": "Land",
                "terrain_review_status": "Verified", "review_status": "Suggested",
                "future_property": {"keep": True}, "weather_zone": "CC"}, "future_row": 0},
            {"key": ["Map 9", "FB-RF", 10, 64], "properties": {"manual": "untouched"}}]}
        raw, links = json.dumps(data).encode(), b'{"connections":[],"future_transport":null}'
        panel = {"key": key, "panel": 1}
        manifest = {"terrain_sha256": sha256(raw).hexdigest(), "transport_sha256": sha256(links).hexdigest(),
                    "sheets": {"review": [panel]}, "candidates": [{**panel, "terrain": "Steppe",
                    "pending": {"terrain": False, "details": True, "transport": True}}]}
        return raw, links, manifest, {"reviews": []}, {"review": {"verify": [1]}}

    def test_temporary_apply_preserves_unknowns_terrain_and_transport(self):
        raw, links, manifest, pilot, decisions = self.fixture()
        with TemporaryDirectory() as directory:
            root = Path(directory)
            terrain, transport, backup = root / "terrain.json", root / "transport.json", root / "backup.zip"
            terrain.write_bytes(raw)
            transport.write_bytes(links)
            saved, edits = apply_review(terrain, transport, manifest, pilot, decisions, backup)
            self.assertEqual(len(edits), 1)
            original = json.loads(raw)
            self.assertEqual(saved["future_metadata"], original["future_metadata"])
            self.assertEqual(saved["hexes"][1], original["hexes"][1])
            self.assertEqual(saved["hexes"][0]["future_row"], 0)
            for field in ("terrain", "surface", "terrain_review_status", "weather_zone", "future_property"):
                self.assertEqual(saved["hexes"][0]["properties"][field], original["hexes"][0]["properties"][field])
            self.assertEqual(transport.read_bytes(), links)
            with self.assertRaisesRegex(ValueError, "changed"):
                apply_review(terrain, transport, manifest, pilot, decisions, root / "second.zip")

    def test_duplicate_decisions_stale_data_and_positive_details_refused(self):
        raw, links, manifest, pilot, decisions = self.fixture()
        original = deepcopy(manifest)
        with self.assertRaises(ValueError):
            plan_review(raw + b" ", links, manifest, pilot, decisions)
        decisions["review"]["verify"] = [1, 1]
        with self.assertRaises(ValueError):
            plan_review(raw, links, manifest, pilot, decisions)
        decisions["review"]["verify"] = [1]
        data = json.loads(raw)
        data["hexes"][0]["properties"]["reefs"] = "Present"
        changed = json.dumps(data).encode()
        manifest["terrain_sha256"] = sha256(changed).hexdigest()
        with self.assertRaisesRegex(ValueError, "eligible"):
            plan_review(changed, links, manifest, pilot, decisions)
        self.assertEqual(original["candidates"], manifest["candidates"])

    def test_native_source_is_explicit_and_unknown_source_is_rejected(self):
        args = self.fixture()
        saved, edits = plan_review(*args, source="native_completion_visual_20261127")
        self.assertEqual(edits[0]["patch"]["details_verification_source"], "native_completion_visual_20261127")
        self.assertEqual(saved["hexes"][0]["properties"]["terrain"], ["Steppe"])
        with self.assertRaisesRegex(ValueError, "source"):
            plan_review(*args, source="model_prediction")

    def test_palette_checkpoint_roundtrip_matches_direct_forward(self):
        pixels = np.full((49, 68, 3), (206, 204, 164), dtype=np.uint8)
        pixels[24:26] = 0
        patches = palette_crossing_grid(pixels)
        self.assertEqual(len(patches), 6)
        self.assertEqual({p.shape[1] for p in patches}, {250})
        weights = fit([(patches, 0), (patches, 1)], 1, peak_pooling=True)
        with TemporaryDirectory() as directory:
            path = Path(directory) / "palette.npz"
            np.savez(path, kernel=weights[0], bias=weights[1], head=weights[2], intercept=weights[3],
                     classes=("No crossing", "Crossing"), contrast=False, input_mode="palette-crossing-v1",
                     training_boards=("Map 5",))
            classify = load_cnn(path, evaluation_boards=("Map 8",), expected_classes={"No crossing", "Crossing"})
            label, margin = classify(pixels)
            logits = forward(patches, weights)[0]
            self.assertEqual(label, ("No crossing", "Crossing")[int(logits.argmax())])
            self.assertAlmostEqual(margin, abs(float(logits[1] - logits[0])))


if __name__ == "__main__":
    unittest.main()
