from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from audit_tools.complete_hex_pass import collect_reviews, counts, SOURCE
from audit_tools.train_crossing_capacity import calibration_rank


class CompletionPassTests(unittest.TestCase):
    def write_fixture(self, root):
        key = ['Map 9', 'FB-RF', 10, 63]
        row = {'key': key, 'panel': 1, 'clipped': False, 'terrain': 'Steppe',
               'pending': {'terrain': False, 'details': True, 'transport': True}}
        manifest = {'terrain_sha256': 'terrain', 'transport_sha256': 'transport',
                    'candidates': [row], 'sheets': {'native.png': [row]}}
        pixels = b'synthetic image fixture'
        (root / 'native.png').write_bytes(pixels)
        (root / 'manifest.json').write_text(json.dumps(manifest))
        decision = {'manifest': 'manifest.json', 'sheet': 'native.png', 'verify': [1],
                    'image_sha256': sha256(pixels).hexdigest()}
        data = {'source': SOURCE, 'reviewer': 'assistant_direct_visual', 'reviews': [decision]}
        (root / 'visual-decisions.json').write_text(json.dumps(data))
        return manifest, data

    def test_clipped_or_changed_review_artwork_is_rejected(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            manifest, _ = self.write_fixture(root)
            merged, votes, _ = collect_reviews(root)
            self.assertEqual(len(merged['candidates']), 1)
            self.assertEqual(votes, {'native.png': {'verify': [1]}})
            (root / 'native.png').write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError, 'changed'):
                collect_reviews(root)
            self.write_fixture(root)
            manifest['sheets']['native.png'][0]['clipped'] = True
            (root / 'manifest.json').write_text(json.dumps(manifest))
            with self.assertRaisesRegex(ValueError, 'Clipped'):
                collect_reviews(root)

    def test_duplicates_and_conflicting_snapshot_are_rejected(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            manifest, data = self.write_fixture(root)
            data['reviews'].append(deepcopy(data['reviews'][0]))
            (root / 'visual-decisions.json').write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, 'Duplicate'):
                collect_reviews(root)
            data['reviews'][1]['manifest'] = 'other.json'
            (root / 'visual-decisions.json').write_text(json.dumps(data))
            manifest['transport_sha256'] = 'other transport'
            (root / 'manifest.json').write_text(json.dumps(manifest))
            manifest['transport_sha256'] = 'transport'
            (root / 'other.json').write_text(json.dumps(manifest))
            with self.assertRaisesRegex(ValueError, 'snapshots'):
                collect_reviews(root)

    def test_counts_use_only_supplied_canonical_playable_set(self):
        data = {'hexes': [{'key': ['synthetic', 'A', 1, 1], 'properties': {'review_status': 'Verified',
                    'transport_review_status': 'Verified'}},
                          {'key': ['outside', 'A', 0, 0], 'properties': {'review_status': 'Verified'}}]}
        result = counts(data, {('synthetic', 'A', 1, 1), ('synthetic', 'A', 1, 2)})
        self.assertEqual(result['fully_verified'], 1)
        self.assertEqual(result['total'], 2)

    def test_calibration_rank_balances_classes_and_prefers_fewer_misses(self):
        rows = [{'actual': 'No crossing', 'prediction': 'No crossing'}] * 90
        rows += [{'actual': 'Crossing', 'prediction': 'No crossing'}] * 10
        self.assertEqual(calibration_rank(rows), (.5, -10))
        rows[-1] = {'actual': 'Crossing', 'prediction': 'Crossing'}
        self.assertGreater(calibration_rank(rows), (.5, -10))


if __name__ == '__main__':
    unittest.main()
