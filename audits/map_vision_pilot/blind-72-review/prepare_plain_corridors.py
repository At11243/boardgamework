"""Retrieve low-ink native artwork, prioritizing existing transport reviews."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from PySide6.QtGui import QImage, QImageReader

from audit_tools.campaign_review import campaign_cells, pending_components
from audit_tools.clean_woods import legible_number_box
from audit_tools.preview_feature_free import has_positive_details
from audit_tools.terrain import crop_hex, rgb_array
from audit_tools.verify_native_land import core_masks
from maps.campaign_grid_definitions import barbarossa_grids


ROOT = Path(__file__).parent
GROUND = {'Steppe': (206, 204, 164), 'Mountain': (119, 123, 79),
          'Clear': (197, 197, 162), 'Hills': (153, 157, 111),
          'Desert': (219, 205, 148), 'Sandy Desert': (253, 242, 196)}


def main():
    raw = Path('map_terrain.json').read_bytes()
    graph = Path('map_transport.json').read_bytes()
    data = {tuple(r['key']): r['properties'] for r in json.loads(raw)['hexes']}
    seen = set()
    for folder in (ROOT, ROOT.parent / 'blind-15197-review'):
        for path in folder.glob('*manifest.json'):
            for panels in json.loads(path.read_bytes()).get('sheets', {}).values():
                if isinstance(panels, list):
                    seen.update(tuple(r['key']) for r in panels if 'key' in r)
    boards = defaultdict(list)
    for key in campaign_cells(Path('assets/maps')):
        if key in seen:
            continue
        p = data.get(key, {})
        pending = pending_components(p)
        if pending['details'] and not has_positive_details(p) and p.get('surface') in (None, '', 'Land', 'Unknown'):
            boards[key[0]].append((key, p, pending))
    candidates = defaultdict(list)
    QImageReader.setAllocationLimit(2048)
    for board, rows in sorted(boards.items()):
        image = QImage(str(Path('assets/maps') / barbarossa_grids[board]['filename']))
        counts = Counter()
        for key, p, pending in rows:
            crop, _, geometry = crop_hex(image, key, padding=4)
            if crop is None:
                continue
            rgb = rgb_array(crop)
            if not legible_number_box(rgb, geometry):
                continue
            body, digits = core_masks(rgb.shape, geometry['bbox'], geometry['vertices'], inset=4)
            full, _ = core_masks(rgb.shape, geometry['bbox'], geometry['vertices'], inset=0)
            colors = rgb[body & ~digits]
            r, g, b = np.moveaxis(rgb.astype(np.int16), -1, 0)
            if ((b > g + 8) & (g > r + 10) & (r < 115) & full).any():
                continue
            neutral = ((np.abs(r - g) < 24) & (np.abs(r - b) < 40) & (r < 145))
            extra = int((neutral & body & ~digits).sum())
            if extra > 115:
                continue
            if ((g > r + 13) & (g > b + 15) & (g < 118) & full).sum() > 20:
                continue
            paints = {tag: np.all(colors == value, axis=1).mean() for tag, value in GROUND.items()}
            major = max(paints, key=paints.get)
            if paints[major] < .64:
                continue
            tags = [major]
            if major == 'Clear' and paints['Hills'] >= .12:
                tags = ['Hills']
            if major == 'Clear' and paints['Mountain'] >= .12:
                tags = ['Mountain']
            if p.get('terrain') and p['terrain'] != tags:
                counts['stored mismatch'] += 1
                continue
            counts[tags[0]] += 1
            candidates[tags[0]].append(dict(key=key, terrain=tags, surface='Land', pending=pending,
                                             low_ink=extra))
        print(board, dict(counts), flush=True)
        del image
    final = []
    for label, rows in sorted(candidates.items()):
        rows.sort(key=lambda val: (val['pending']['transport'], val['low_ink'], val['key']))
        final.extend(sorted(rows[:480], key=lambda val: val['key']))
        print(label, len(rows), flush=True)
    with (ROOT / 'plain-corridor-preview.json').open('x', encoding='utf-8') as f:
        json.dump(dict(candidates=final, terrain_sha256=sha256(raw).hexdigest(),
                       transport_sha256=sha256(graph).hexdigest()), f, indent=2)


if __name__ == '__main__':
    main()
