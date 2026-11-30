"""Retrieve northern land and coastal targets from native board pixels."""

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
PAINTS = {
    'Clear': (197,197,162), 'Steppe': (206,204,164), 'Hills': (153,157,111),
    'Mountain': (119,123,79), 'Swamp': (113,119,51), 'Woods': (2,79,3),
    'Lakes': (0,111,152), 'Alternative green': (200,200,166),
}


def main():
    ground, routes = [Path(f'map_{name}.json').read_bytes() for name in ('terrain','transport')]
    saved = {tuple(r['key']): r['properties'] for r in json.loads(ground)['hexes']}
    boards = defaultdict(list)
    held = set()
    for path in Path('map_batches').glob('campaign-review-20261128-target17197-*.json'):
        for row in json.loads(path.read_bytes()).get('deferred', []):
            if isinstance(row,dict) and 'key' in row:
                held.add(tuple(row['key']))
    for key in sorted(set(campaign_cells(Path('assets/maps'))) - held):
        props = saved.get(key,{})
        missing = pending_components(props)
        if key[0] in ('Map 5','Map 6') and missing['details'] and not missing['transport']:
            boards[key[0]].append((key, props, missing))
    QImageReader.setAllocationLimit(2048)
    selected = defaultdict(list)
    for board, rows in boards.items():
        image = QImage(str(Path('assets/maps') / barbarossa_grids[board]['filename']))
        for key, props, pending in rows:
            crop, _, geometry = crop_hex(image, key, padding=4)
            if crop is None:
                continue
            pixels = rgb_array(crop)
            inside, digits = core_masks(pixels.shape, geometry['bbox'], geometry['vertices'], inset=4)
            rgb = pixels[inside & ~digits].astype(np.int16)
            paints = {k: int((rgb==v).all(axis=1).sum()) for k,v in PAINTS.items()}
            dark = int(((np.ptp(rgb,axis=1)<26) & (rgb.max(axis=1)<145)).sum())
            coast = props.get('surface') == 'Mixed land/water'
            terrain = props.get('terrain') or ['Unknown']
            pos = has_positive_details(props)
            number = legible_number_box(pixels, geometry)
            if dark > 500 or (pos and (not coast or dark >= 170)) or (not number and dark > 90):
                continue
            selected[(board, coast, '+'.join(terrain))].append(dict(
                key=key, terrain=terrain, surface=props.get('surface', 'Land'), pending=pending,
                pixel_counts=paints, neutral_ink=dark, numbering=number, saved_details=pos,
            ))
        del image
    output = []
    for label, rows in sorted(selected.items()):
        rows.sort(key=lambda r:(not r['numbering'], r['saved_details'], r['neutral_ink'], r['key']))
        show = rows[:48] if label[1] else rows[:70]
        output.extend(sorted(show,key=lambda r:r['key']))
        print(label, len(rows), 'render', len(show), Counter((r['numbering'],r['saved_details']) for r in rows),flush=True)
    preview = dict(candidates=output, terrain_sha256=sha256(ground).hexdigest(), transport_sha256=sha256(routes).hexdigest())
    (ROOT/'northern-clusters-preview.json').write_text(json.dumps(preview,indent=2),encoding='utf-8')


if __name__ == '__main__':
    main()
