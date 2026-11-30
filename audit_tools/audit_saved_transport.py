"""Find printed crossing candidates on transport-verified hexes with no saved links."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

from PySide6.QtGui import QImage, QImageReader

from audit_tools.map_vision_pilot import crossing_stroke_review, edge_sample, possible_ferry
from audit_tools.terrain import crop_hex, rgb_array
from maps.campaign_grid_definitions import barbarossa_grids
from maps.hex_model import is_playable_hex
from rapid_map_reviewer import canonical_hex_key, detect_edge_crossings


def audit_board(image, records):
    counts = Counter(considered=len(records))
    candidates = []
    for key, props in records:
        crop, _, geometry = crop_hex(image, key, padding=8)
        if crop is None:
            counts['crop unavailable'] += 1
            continue
        surface = props.get('surface', 'Unknown')
        counts['scanned'] += 1
        if surface == 'Water':
            counts['water scanned'] += 1
        else:
            counts['land, coastal or unknown scanned'] += 1
        x, y, _, _ = geometry['bbox']
        _, native, _ = detect_edge_crossings(
            rgb_array(crop).astype('float32'), x, y, *geometry['center'], geometry['vertices'],
        )
        edges = []
        for side in range(6):
            strip = edge_sample(image, key, side)
            if strip is None:
                counts['edge unavailable'] += 1
                continue
            stroke = crossing_stroke_review(strip) if surface != 'Water' else None
            ferry = possible_ferry(strip) if surface != 'Land' else False
            native_hint = str(side) in native
            if stroke or ferry or native_hint:
                edges.append(dict(side=side, native=native_hint, stroke=stroke, ferry=ferry))
        if edges:
            counts['flagged'] += 1
            candidates.append(dict(key=key, surface=surface, edges=edges,
                                   prior_source=props.get('transport_verification_source')))
    return dict(counts), candidates


def audit(terrain, transport, output, boards):
    raw, links = terrain.read_bytes(), transport.read_bytes()
    linked = set()
    for row in json.loads(links)['connections']:
        for field in ('source_key', 'target_key'):
            key = tuple(row[field])
            if is_playable_hex(*key):
                linked.add(canonical_hex_key(key))

    targets = defaultdict(list)
    seen = set()
    excluded = Counter()
    for row in json.loads(raw)['hexes']:
        key = tuple(row['key'])
        props = row['properties']
        if key[0] not in boards or props.get('transport_review_status') != 'Verified':
            continue
        if not is_playable_hex(*key):
            excluded['nonplayable record'] += 1
            continue
        shared_key = canonical_hex_key(key)
        if shared_key in linked:
            excluded['has saved link'] += 1
        elif shared_key in seen:
            excluded['duplicate physical hex'] += 1
        else:
            seen.add(shared_key)
            targets[shared_key[0]].append((shared_key, props))

    output.mkdir(parents=True, exist_ok=True)
    fingerprints = dict(terrain_sha256=sha256(raw).hexdigest(), transport_sha256=sha256(links).hexdigest())
    QImageReader.setAllocationLimit(2048)
    totals = Counter()
    for board, records in sorted(targets.items()):
        path = output / f"map-{board.split()[-1]}.json"
        if path.is_file():
            saved = json.loads(path.read_bytes())
            if any(saved.get(field) != digest for field, digest in fingerprints.items()):
                raise ValueError(f'Saved audit for {board} uses a different map')
            totals.update(saved['counts'])
            print(board, saved['counts'], '(existing audit)', flush=True)
            continue
        image = QImage(str(Path('assets/maps') / barbarossa_grids[board]['filename']))
        if image.isNull():
            raise ValueError(f'Cannot open {board} artwork')
        counts, candidates = audit_board(image, records)
        result = dict(**fingerprints, board=board, counts=counts, candidates=candidates)
        with path.open('x', encoding='utf-8') as stream:
            json.dump(result, stream)
        totals.update(counts)
        print(board, counts, flush=True)
        del image
    print('Total:', dict(totals), 'Excluded:', dict(excluded), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--board', action='append', choices=sorted(barbarossa_grids))
    args = parser.parse_args()
    audit(Path('map_terrain.json'), Path('map_transport.json'), args.output, args.board or barbarossa_grids)
