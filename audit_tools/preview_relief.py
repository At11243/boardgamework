"""Read-only Hills and Mountain verification preview for a saved campaign queue."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from PySide6.QtGui import QImage, QImageReader

from audit_tools.map_vision_pilot import edge_sample
from audit_tools.relief_features import relief_boundary_reason, relief_review_reasons, relief_vertex_water
from audit_tools.terrain import crop_hex, rgb_array
from audit_tools.terrain_cnn import CLASSES, FIELDS, image_patches, score_views
from maps.campaign_grid_definitions import barbarossa_grids
from maps.mapping_fields import terrain_component_verified


def boundary_reasons(image, key):
    reasons = set()
    for side in range(6):
        reason = relief_boundary_reason(edge_sample(image, key, side, depth=12))
        if reason:
            reasons.add(reason)
    return sorted(reasons)


def preview(queue, raw, links, weights, cutoffs):
    if queue['terrain_sha256'] != sha256(raw).hexdigest() or queue['transport_sha256'] != sha256(links).hexdigest():
        raise ValueError('Review queue does not match the saved map.')
    records = {tuple(row['key']): row['properties'] for row in json.loads(raw)['hexes']}
    boards = defaultdict(list)
    for row in queue['hexes']:
        key = tuple(row['key'])
        props = records.get(key, {})
        suggestion = row.get('terrain_suggestion') or {}
        tags = suggestion.get('terrain')
        if (row['pending']['terrain'] and row['pending']['details'] and suggestion.get('surface') == 'Land'
                and tags in (['Hills'], ['Mountain']) and not terrain_component_verified(props)
                and props.get('review_status') in (None, 'Unknown', 'Suggested')
                and props.get('surface') in (None, '', 'Unknown', 'Land') and props.get('terrain') in (None, [], tags)):
            boards[key[0]].append((key, tags[0]))

    accepted, summaries = [], {}
    QImageReader.setAllocationLimit(2048)
    for board, rows in sorted(boards.items()):
        image = QImage(str(Path('assets/maps') / barbarossa_grids[board]['filename']))
        if image.isNull():
            raise ValueError(f'Cannot open {board} artwork')
        counts = Counter(considered=len(rows))
        for key, expected in rows:
            crop, mask, geometry = crop_hex(image, key)
            if crop is None or not mask.any():
                counts['incomplete artwork'] += 1
                continue
            pixels = rgb_array(crop)
            reasons = relief_review_reasons(pixels, geometry, expected)
            if reasons:
                counts.update(reasons)
                continue
            reasons = boundary_reasons(image, key)
            if reasons:
                counts.update(reasons)
                continue
            context, _, context_geometry = crop_hex(image, key, padding=4)
            if context is None or relief_vertex_water(rgb_array(context), context_geometry):
                counts['Water near vertex or corner unavailable'] += 1
                continue
            views = (image_patches(pixels, mask, 'palette'), image_patches(pixels[:, ::-1], mask[:, ::-1], 'palette'))
            label, margin = score_views(views, weights)
            if label != expected or margin < cutoffs.get(expected, float('inf')):
                counts['CNN uncertain or disagreed'] += 1
                continue
            counts[label] += 1
            accepted.append(dict(key=key, label=label, margin=margin))
        summaries[board] = dict(counts)
        print(board, dict(counts), flush=True)
    return dict(terrain_sha256=queue['terrain_sha256'], transport_sha256=queue['transport_sha256'],
                boards=summaries, candidates=accepted)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--queue', type=Path, required=True)
    parser.add_argument('--model', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    queue = json.loads(args.queue.read_bytes())
    with np.load(args.model / 'palette.npz', allow_pickle=False) as model:
        if str(model['input_mode']) != 'palette' or tuple(model['classes']) != CLASSES:
            raise ValueError('Expected the multiclass palette CNN.')
        weights = [model[field] for field in FIELDS]
    cutoffs = json.loads((args.model / 'palette.json').read_bytes())['cutoffs']
    report = preview(queue, Path('map_terrain.json').read_bytes(), Path('map_transport.json').read_bytes(), weights, cutoffs)
    with args.output.open('x', encoding='utf-8') as stream:
        json.dump(report, stream, indent=2)


if __name__ == '__main__':
    main()
