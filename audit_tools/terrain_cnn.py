"""Train and audit a native-resolution land-terrain CNN on separate boards."""

import argparse
from collections import Counter, defaultdict
from itertools import groupby
import json
from pathlib import Path
from random import Random

import numpy as np
from audit_tools.transport_cnn import fit, forward, patch_grid


CLASSES = ('Clear', 'Steppe', 'Woods', 'Hills', 'Mountain', 'Desert', 'Sandy Desert', 'Other')
SINGLE_TERRAIN = set(CLASSES) - {'Other'}
EVALUATION = {'Map 8', 'Map 11'}
CALIBRATION = {'Map 9'}
FIELDS = ('kernel', 'bias', 'head', 'intercept')
INK_PALETTE = np.array(((197, 197, 162), (206, 204, 164), (2, 79, 3),
                        (153, 157, 111), (119, 123, 79), (219, 205, 148),
                        (253, 242, 196), (0, 111, 152)), dtype=np.float32)


def terrain_target(tags):
    return tags[0] if len(tags) == 1 and tags[0] in SINGLE_TERRAIN else 'Other'


def image_patches(pixels, mask, dual_input):
    clean = pixels.copy()
    clean[~mask] = np.median(clean[mask], axis=0)
    if dual_input == 'palette':
        # Keep native 5x5 stroke patches, with extra channels that distinguish
        # close map inks without requiring the CNN to learn RGB subtraction.
        from numpy.lib.stride_tricks import sliding_window_view

        delta = (clean.astype(np.float32) - INK_PALETTE[0]) / 96
        responses = np.exp(-np.sum((clean[:, :, None] - INK_PALETTE) ** 2, axis=3) / 128)
        features = np.concatenate((delta, responses), axis=2)
        windows = sliding_window_view(features, (5, 5), axis=(0, 1))[::4, ::4]
        return [region.reshape(-1, 25 * features.shape[2])
                for band in np.array_split(windows, 2, axis=0) for region in np.array_split(band, 3, axis=1)]
    color = patch_grid(clean, stride=3)
    if not dual_input:
        return color
    strokes = patch_grid(clean, contrast=True, stride=3)
    return [np.concatenate((raw, contrast), axis=1) for raw, contrast in zip(color, strokes)]


def score_views(views, weights):
    logits = np.mean([forward(view, weights)[0] for view in views], axis=0)
    best = int(logits.argmax())
    margin = float(logits[best] - np.delete(logits, best).max())
    return CLASSES[best], round(margin, 6)


def relief_suggestion(pixels, mask, geometry, weights, cutoffs):
    """Return the CNN relief label and any reasons to keep it under review."""
    from audit_tools.relief_features import relief_review_reasons

    views = (image_patches(pixels, mask, 'palette'),
             image_patches(pixels[:, ::-1], mask[:, ::-1], 'palette'))
    label, margin = score_views(views, weights)
    if label not in ('Hills', 'Mountain') or margin < cutoffs.get(label, float('inf')):
        return None, margin, ['CNN uncertain about Hills or Mountain']
    return label, margin, relief_review_reasons(pixels, geometry, label)


def corpus(mapping_path, reviewed_paths, *, mapping_data=None):
    by_key = {}
    mapping = json.loads(mapping_path.read_bytes()) if mapping_data is None else mapping_data
    for row in mapping['hexes']:
        key, properties = tuple(row['key']), row['properties']
        tags = properties.get('terrain') or []
        if properties.get('surface') != 'Land' or not tags:
            continue
        if properties.get('review_status') == 'Verified':
            by_key[key] = (terrain_target(tags), 'saved_whole_hex')
        elif properties.get('terrain_review_status') == 'Verified':
            source = properties.get('terrain_component_verification_source')
            if source == 'bulk_land_woods_visual_20261126':
                by_key[key] = (terrain_target(tags), 'visual_bulk')
            elif key[0] not in EVALUATION | CALIBRATION and source == 'native_printed_paint_20261126':
                by_key[key] = (terrain_target(tags), 'printed_artwork')
    for path in reviewed_paths:
        payload = json.loads(path.read_bytes())
        for row in payload['labels']:
            key, label = tuple(row['key']), row['label']
            if label not in CLASSES or row.get('kind') != 'whole terrain':
                raise ValueError(f'Unrecognized whole-terrain label in {path}: {row}')
            previous = by_key.get(key)
            if previous and previous[0] != label:
                raise ValueError(f'Conflicting terrain labels for {key}: {previous[0]} and {label}')
            by_key[key] = (label, 'visual')
    groups = defaultdict(list)
    for key, (label, source) in sorted(by_key.items()):
        groups[key[0], label, source].append((key, label, source))
    random = Random(20261126)
    selected = []
    for (board, _, source), rows in groups.items():
        if board in EVALUATION | CALIBRATION or source == 'visual':
            selected.extend(rows)
        else:
            selected.extend(random.sample(rows, min(len(rows), 32)))
    return sorted(selected)


def load_crops(selected):
    from PySide6.QtGui import QImage, QImageReader

    from audit_tools.terrain import crop_hex, rgb_array
    from maps.campaign_grid_definitions import barbarossa_grids

    QImageReader.setAllocationLimit(2048)
    crops = []
    for board, rows in groupby(selected, key=lambda row: row[0][0]):
        image = QImage(str(Path('assets/maps') / barbarossa_grids[board]['filename']))
        if image.isNull():
            raise ValueError(f'Cannot load artwork for {board}.')
        for key, label, source in rows:
            crop, mask, _ = crop_hex(image, key)
            if crop is not None and mask.any():
                crops.append((key, label, source, rgb_array(crop), mask))
        del image
    return crops


def save_crops(path, crops):
    metadata = [(key, label, source) for key, label, source, _, _ in crops]
    arrays = {f'{kind}_{index}': array for index, row in enumerate(crops)
              for kind, array in zip(('pixels', 'mask'), row[3:])}
    with path.open('xb') as stream:
        np.savez_compressed(stream, metadata=json.dumps(metadata), **arrays)


def read_crops(path):
    with np.load(path, allow_pickle=False) as arrays:
        return [(tuple(key), label, source, arrays[f'pixels_{index}'], arrays[f'mask_{index}'])
                for index, (key, label, source) in enumerate(json.loads(str(arrays['metadata'])))]


def calibration_cutoffs(rows):
    cutoffs = {}
    for label in SINGLE_TERRAIN:
        calls = [row for row in rows if row['prediction'] == label]
        if not calls:
            continue
        last_error = max((row['margin'] for row in calls if row['label'] != label), default=-1)
        threshold = max(.5, last_error + .000001)
        if sum(row['margin'] >= threshold for row in calls) >= 5:
            cutoffs[label] = threshold
    return cutoffs


def outcomes(rows, cutoffs):
    result = Counter(correct=0, wrong=0, deferred=0)
    for row in rows:
        if row['margin'] < cutoffs.get(row['prediction'], float('inf')):
            result['deferred'] += 1
        else:
            result['correct' if row['prediction'] == row['label'] else 'wrong'] += 1
    return dict(result)


def benchmark(rows, cutoffs):
    return {label: outcomes([row for row in rows if row['label'] == label], cutoffs)
            for label in CLASSES if any(row['label'] == label for row in rows)}


def train(crops, output, epochs, dual_input):
    name = 'palette' if dual_input == 'palette' else 'color-and-contrast' if dual_input else 'color'
    examples, holdout = [], []
    counts = Counter()
    for key, label, source, pixels, mask in crops:
        views = (image_patches(pixels, mask, dual_input),
                 image_patches(pixels[:, ::-1], mask[:, ::-1], dual_input))
        if key[0] in EVALUATION | CALIBRATION:
            holdout.append((key, label, source, views))
        else:
            counts[label] += 1
            examples.extend((view, CLASSES.index(label)) for view in views)
    print(name, 'training:', dict(counts), flush=True)
    if set(counts) != set(CLASSES):
        raise ValueError(f'Missing training classes: {set(CLASSES) - counts.keys()}')
    weights = fit(examples, epochs, balanced=True, peak_pooling=True, filters=16,
                  class_count=len(CLASSES), learning_rate=.004, gradient_clip=.5)
    predictions = []
    for key, label, source, views in holdout:
        prediction, margin = score_views(views, weights)
        predictions.append(dict(key=key, label=label, source=source, prediction=prediction, margin=margin))
    calibration = [row for row in predictions if row['key'][0] in CALIBRATION]
    evaluation = [row for row in predictions if row['key'][0] in EVALUATION]
    cutoffs = calibration_cutoffs(calibration)
    np.savez_compressed(output / f'{name}.npz', **dict(zip(FIELDS, weights)), classes=CLASSES,
                        input_mode=name, training_boards=sorted({row[0][0] for row in crops} - EVALUATION - CALIBRATION))
    report = dict(parameters=sum(array.size for array in weights), training_counts=counts,
                  cutoffs=cutoffs, calibration=outcomes(calibration, cutoffs),
                  evaluation=outcomes(evaluation, cutoffs), evaluation_count=len(evaluation),
                  evaluation_correct=sum(row['label'] == row['prediction'] for row in evaluation),
                  evaluation_by_class=benchmark(evaluation, cutoffs),
                  predictions=predictions)
    (output / f'{name}.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(name, {key: value for key, value in report.items() if key != 'predictions'}, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mapping', type=Path, default=Path('map_terrain.json'))
    parser.add_argument('--labels', type=Path, action='append', default=[])
    parser.add_argument('--output', type=Path)
    cache = parser.add_mutually_exclusive_group()
    cache.add_argument('--export-crops', type=Path)
    cache.add_argument('--from-crops', type=Path)
    parser.add_argument('--epochs', type=int, default=15)
    parser.add_argument('--mode', choices=('color', 'color-and-contrast', 'palette'), action='append')
    args = parser.parse_args()
    if not args.export_crops and not args.output:
        parser.error('Training needs --output.')
    if args.from_crops:
        crops = read_crops(args.from_crops)
    else:
        crops = load_crops(corpus(args.mapping, args.labels))
    if not EVALUATION | CALIBRATION <= {row[0][0] for row in crops}:
        raise ValueError('Calibration and evaluation both need labeled artwork crops.')
    if args.export_crops:
        save_crops(args.export_crops, crops)
        print(f'Exported {len(crops)} artwork crops.', flush=True)
        return
    args.output.mkdir(parents=True, exist_ok=False)
    modes = {'color': False, 'color-and-contrast': True, 'palette': 'palette'}
    for mode in args.mode or modes:
        train(crops, args.output, args.epochs, modes[mode])


if __name__ == '__main__':
    main()
