"""Read-only capacity experiment on frozen, board-separated crossing labels.

Select the wider model using calibration macro recall, before evaluation.
All variants share the exact same examples and reflection augmentation.
"""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import time

import numpy as np
from PySide6.QtGui import QImage, QImageReader

from audit_tools.map_vision_pilot import edge_sample
from audit_tools.train_review_crossing import pixel_signature, scores, select_training, threshold
from audit_tools.review_training import edge_id, validate_training_rows
from audit_tools.transport_cnn import fit, forward, patch_grid
from maps.campaign_grid_definitions import barbarossa_grids


def calibration_rank(rows):
    recalls = [sum(r['prediction'] == label for r in rows if r['actual'] == label) /
               sum(r['actual'] == label for r in rows) for label in ('No crossing', 'Crossing')]
    return (sum(recalls) / 2, -sum(r['actual'] == 'Crossing' and r['prediction'] == 'No crossing' for r in rows))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--four-directions', action='store_true',
                        help='Train/evaluate one 8-filter model using both edge directions and tangent reflections.')
    args = parser.parse_args()
    root = args.root
    output = root / ('four-directions' if args.four_directions else 'capacity')
    output.mkdir(exist_ok=False)
    started = time.monotonic()
    raw = (root / 'expanded_labels.json').read_bytes()
    rows = json.loads(raw)['labels']
    validate_training_rows(rows)
    selected_ids = {edge_id(r['key'], r['side']) for r in select_training(rows)}
    groups = defaultdict(list)
    for row in rows:
        if row['role'] != 'training' or edge_id(row['key'], row['side']) in selected_ids:
            groups[row['key'][0]].append(row)
    examples, unreadable = [], []
    QImageReader.setAllocationLimit(2048)
    for board, group in sorted(groups.items()):
        image = QImage(str(Path('assets/maps') / barbarossa_grids[board]['filename']))
        if image.isNull():
            raise ValueError(f'Missing source artwork: {board}')
        for row in group:
            pixels = edge_sample(image, row['key'], row['side'])
            if pixels is None:
                unreadable.append(row)
                continue
            examples.append((row, pixels, pixel_signature(pixels)))
    roles = defaultdict(set)
    for row, _, signature in examples:
        roles[signature].add(row['role'])
    quarantined = [r for r, _, h in examples if len(roles[h]) > 1]
    examples = [(r, p) for r, p, h in examples if len(roles[h]) == 1]
    training, holdout = [], []
    for row, pixels in examples:
        orientations = (pixels, pixels[:, ::-1])
        if args.four_directions:
            orientations += (pixels[::-1], pixels[::-1, ::-1])
        views = [patch_grid(p, contrast=True) for p in orientations]
        if row['role'] == 'training':
            training.extend((p, int(row['label'] == 'Crossing')) for p in views)
        else:
            holdout.append((row, views))
    del examples
    reports = {}
    # Declared before training; evaluation cannot change these settings.
    rate = .003 if args.four_directions else .0015
    for filters in ((8,) if args.four_directions else (16, 32)):
        name = f'filters-{filters}'
        print(name, 'training views', len(training), 'holdout', len(holdout), flush=True)
        weights = fit(training, 40, balanced=True, peak_pooling=True, filters=filters,
                      learning_rate=rate, gradient_clip=.5)
        predictions = []
        for row, views in holdout:
            logits = np.mean([forward(v, weights)[0] for v in views], axis=0)
            predictions.append({'key': row['key'], 'side': row['side'], 'role': row['role'],
                                'actual': row['label'], 'prediction': ('No crossing', 'Crossing')[int(logits.argmax())],
                                'margin': float(abs(logits[1] - logits[0]))})
        calibration = [r for r in predictions if r['role'] == 'calibration']
        cutoff = threshold(calibration)
        np.savez_compressed(output / (name + '.npz'), **dict(zip(('kernel', 'bias', 'head', 'intercept'), weights)),
                            classes=('No crossing', 'Crossing'), contrast=True, average_opposite=args.four_directions,
                            training_boards=sorted(groups.keys() - {'Map 8', 'Map 9', 'Map 11'}))
        reports[name] = {'parameters': sum(w.size for w in weights), 'filters': filters,
                         'epochs': 40, 'learning_rate': rate, 'training_views': len(training),
                         'average_opposite': args.four_directions,
                         'empty_margin_cutoff': cutoff, 'calibration': scores(calibration, cutoff),
                         'calibration_rank': calibration_rank(calibration), 'predictions': predictions}
        print(name, 'calibration', reports[name]['calibration'], flush=True)
    selected = max(reports, key=lambda n: (*reports[n]['calibration_rank'], -reports[n]['filters']))
    for report in reports.values():
        report['evaluation'] = scores([r for r in report['predictions'] if r['role'] == 'evaluation'],
                                      report['empty_margin_cutoff'])
    result = {'selected_using_calibration_macro_recall_only': selected, 'models': reports,
              'quarantined_cross_split_pixel_duplicates': quarantined, 'unreadable_edges': unreadable,
              'label_sha256': sha256(raw).hexdigest(), 'seconds': round(time.monotonic() - started, 1),
              'scope': 'Crossing presence only. Maps 8/11 held out development evaluation; Map 9 calibration. No automatic verification.'}
    (output / 'comparison.json').write_text(json.dumps(result, indent=2))
    print(json.dumps({n: {k: v for k, v in r.items() if k != 'predictions'} for n, r in reports.items()}, indent=2), flush=True)


if __name__ == '__main__':
    main()
