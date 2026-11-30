"""Preview campaign-wide verification of single-terrain Woods."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from PySide6.QtGui import QImage, QImageReader

from audit_tools.preview_relief import boundary_reasons
from audit_tools.relief_features import WATER_PAINTS, contains_paint
from audit_tools.terrain import crop_hex, rgb_array
from audit_tools.terrain_cnn import CLASSES, FIELDS, image_patches, score_views
from audit_tools.woods_verification import plain_woods
from maps.artwork_symbols import blue_ink
from maps.campaign_grid_definitions import barbarossa_grids
from maps.mapping_fields import terrain_component_verified


def eligible_woods(row, properties):
    prior = properties.get('terrain') or []
    status = properties.get('review_status')
    return (row['pending']['terrain'] and row['pending']['details']
            and row.get('terrain_suggestion') == {'surface': 'Land', 'terrain': ['Woods']}
            and not terrain_component_verified(properties) and status in (None, 'Unknown', 'Suggested')
            and properties.get('surface') in (None, '', 'Unknown', 'Land')
            and (prior in ([], ['Woods']) or (status == 'Suggested' and properties.get('surface') == 'Land'
                                             and prior in (['Steppe'], ['Mountain', 'Steppe']))))


def preview(queue, raw, links, weights, cutoff, on_board=None, include_water_review=False):
    fingerprints = dict(terrain_sha256=sha256(raw).hexdigest(), transport_sha256=sha256(links).hexdigest())
    if any(queue.get(field) != value for field, value in fingerprints.items()):
        raise ValueError('Review queue does not match the current map.')
    records = {tuple(entry['key']): entry['properties'] for entry in json.loads(raw)['hexes']}
    by_board = defaultdict(list)
    for row in queue['hexes']:
        key = tuple(row['key'])
        if key in records and eligible_woods(row, records[key]):
            by_board[key[0]].append(key)
    QImageReader.setAllocationLimit(2048)
    accepted, water_review, boards = [], [], {}
    for board, keys in sorted(by_board.items()):
        image = QImage(str(Path('assets/maps') / barbarossa_grids[board]['filename']))
        if image.isNull():
            raise ValueError(f'Cannot open {board} artwork.')
        stats = Counter(considered=len(keys))
        for key in keys:
            context, _, geometry = crop_hex(image, key, padding=5)
            if context is None:
                stats['incomplete artwork'] += 1
                continue
            pixels = rgb_array(context)
            if not plain_woods(pixels, geometry):
                stats['tree pattern or ground paint'] += 1
                continue
            near_water = blue_ink(pixels).sum() >= 4 or contains_paint(
                pixels, np.ones(pixels.shape[:2], bool), WATER_PAINTS, 5)
            if near_water and not include_water_review:
                stats['nearby water'] += 1
                continue
            if boundary_reasons(image, key):
                stats['uncertain boundary'] += 1
                continue
            crop, mask, _ = crop_hex(image, key)
            if crop is None or not mask.any():
                stats['incomplete artwork'] += 1
                continue
            pixels = rgb_array(crop)
            views = (image_patches(pixels, mask, 'palette'), image_patches(pixels[:, ::-1], mask[:, ::-1], 'palette'))
            label, margin = score_views(views, weights)
            if label != 'Woods' or margin < cutoff:
                stats['CNN uncertain or disagreed'] += 1
                continue
            row = dict(key=key, label=label, margin=margin, prior=records[key].get('terrain') or [])
            if near_water:
                stats['nearby water needs visual review'] += 1
                water_review.append(row)
            else:
                stats['candidates'] += 1
                accepted.append(row)
        boards[board] = dict(stats)
        if on_board is not None:
            on_board(board, boards[board])
    return dict(**fingerprints, boards=boards, candidates=accepted, water_review=water_review)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--queue', type=Path, required=True)
    parser.add_argument('--model', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--include-water-review', action='store_true',
                        help='Export separate visual-review candidates for Woods with water nearby.')
    args = parser.parse_args()
    with np.load(args.model / 'palette.npz', allow_pickle=False) as model:
        if str(model['input_mode']) != 'palette' or tuple(model['classes']) != CLASSES:
            raise ValueError('Expected a multiclass palette CNN.')
        weights = [model[field] for field in FIELDS]
    cutoff = json.loads((args.model / 'palette.json').read_bytes())['cutoffs']['Woods']
    queue = json.loads(args.queue.read_bytes())
    report = preview(queue, Path('map_terrain.json').read_bytes(), Path('map_transport.json').read_bytes(),
                     weights, cutoff, lambda board, stats: print(board, stats, flush=True), args.include_water_review)
    with args.output.open('x', encoding='utf-8') as output:
        json.dump(report, output, indent=2)


if __name__ == '__main__':
    main()
