"""Freeze known crossing labels and an unscored, unseen-edge final challenge."""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import random

from PySide6.QtGui import QImage, QImageReader

from audit_tools.campaign_review import campaign_cells
from audit_tools.map_vision_pilot import edge_sample
from audit_tools.review_training import edge_id, merge_labels, validate_training_rows
from audit_tools.train_review_crossing import select_training


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--labels', type=Path, action='append')
    parser.add_argument('--exclude-challenge', type=Path, action='append', default=[])
    args = parser.parse_args()
    root = args.root
    if (root / 'experiment.json').exists():
        raise ValueError('Frozen experiment exists.')
    sources = args.labels or [Path('audits/map_vision_pilot/cnn-positive-20261127/future-merged-labels.json'),
               Path('audits/map_vision_pilot/cnn-resumed-20261127/new_transport_labels.json')]
    rows, conflicts = merge_labels([(str(p), json.loads(p.read_bytes())) for p in sources])
    if conflicts:
        raise ValueError('Known visual label conflicts need resolution before fitting.')
    validate_training_rows(rows)
    (root / 'known-labels.json').write_text(json.dumps({'labels': rows}, indent=2))
    selected = {edge_id(r['key'], r['side']) for r in select_training(rows)}
    fitting = [r for r in rows if r['role'] != 'training' or edge_id(r['key'], r['side']) in selected]
    (root / 'fitting-labels.json').write_text(json.dumps({'labels': fitting}, indent=2))
    known = {edge_id(r['key'], r['side']) for r in rows}
    for path in args.exclude_challenge:
        known.update(edge_id(r['key'], r['side'])
                     for r in json.loads(path.read_bytes())['labels'])
    by_board = defaultdict(list)
    for key in campaign_cells(Path('assets/maps')):
        if key[0] in ('Map 8', 'Map 11'):
            by_board[key[0]].append(key)
    # Sampling uses source keys only, never neural predictions or new truth.
    from maps.campaign_grid_definitions import barbarossa_grids
    rng = random.Random(2026112703)
    queue, chosen = [], set()
    QImageReader.setAllocationLimit(2048)
    for board in ('Map 8', 'Map 11'):
        image = QImage(str(Path('assets/maps') / barbarossa_grids[board]['filename']))
        near = [(r['key'], (r['side'] + delta) % 6) for r in rows
                if r['key'][0] == board and r['label'] == 'Crossing' for delta in (-1, 1)]
        random_edges = [(key, side) for key in by_board[board] for side in range(6)]
        rng.shuffle(near)
        rng.shuffle(random_edges)
        for bucket, pool in (('near_known_route', near), ('random_playable_edge', random_edges)):
            count = 0
            for key, side in pool:
                identity = edge_id(key, side)
                if identity in known or identity in chosen:
                    continue
                strip = edge_sample(image, key, side, depth=36, endpoint_margin=-8)
                if strip is None:
                    continue
                chosen.add(identity)
                queue.append({'kind': 'transport', 'key': list(key), 'side': side, 'label': '',
                              'role': 'evaluation', 'retrieval': bucket, 'queue_id': len(queue) + 1})
                count += 1
                if count == 24:
                    break
            if count != 24:
                raise ValueError('Insufficient unreadied challenge edges.')
        del image
    (root / 'fresh-queue.json').write_text(json.dumps({'labels': queue,
        'scope': 'New physical edges on training-excluded Maps 8/11. Blind labels and predictions remain separate. Geometry deduplicated against all known labels.'}, indent=2))
    config = {'variants': {'narrow': {'depth': 24, 'endpoint_margin': 3, 'input_mode': 'rgb'},
                           'context': {'depth': 36, 'endpoint_margin': -8, 'input_mode': 'edge-context-v1'}},
              'filters': 8, 'epochs': 30, 'learning_rate': .004, 'peak_pooling': True,
              'reflection_views': 2, 'selection': 'Map 9 macro recall, tie fewer missed crossings, then narrow.',
              'fresh_test_opened_after_selection': False,
              'sources': {str(p): sha256(p.read_bytes()).hexdigest() for p in sources},
              'excluded_challenges': {str(p): sha256(p.read_bytes()).hexdigest()
                                      for p in args.exclude_challenge},
              'fitting_sha256': sha256((root / 'fitting-labels.json').read_bytes()).hexdigest(),
              'fresh_queue_sha256': sha256((root / 'fresh-queue.json').read_bytes()).hexdigest()}
    (root / 'experiment.json').write_text(json.dumps(config, indent=2))
    print('Known edges', len(rows), 'fitting rows', len(fitting), 'fresh unscored edges', len(queue), flush=True)


if __name__ == '__main__':
    main()
