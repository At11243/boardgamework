"""Read the native scale of saved river references for artwork comparison."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from PySide6.QtGui import QImage, QImageReader

from audit_tools.map_vision_pilot import edge_sample
from maps.artwork_symbols import blue_ink
from maps.campaign_grid_definitions import barbarossa_grids

ROOT = Path(__file__).parent

def signature(strip):
    blue = blue_ink(strip) & (strip[..., 0] < 110)
    x = blue[:, blue.shape[1]//4:-blue.shape[1]//4]
    return tuple(int(v) for v in np.percentile(x.sum(axis=0), (25, 50, 75)))

def main():
    rows = defaultdict(list)
    data = json.loads(Path('map_terrain.json').read_bytes())
    for item in data['hexes']:
        p = item['properties']
        if p.get('review_status') != 'Verified':
            continue
        for side, value in p.get('hexsides', {}).items():
            kind = value.get('waterway')
            if kind in ('Major River', 'Minor River'):
                rows[item['key'][0]].append((tuple(item['key']), int(side), kind))
    QImageReader.setAllocationLimit(2048)
    report = []
    for board, values in sorted(rows.items()):
        path = Path('assets/maps') / barbarossa_grids[board]['filename']
        image = QImage(str(path))
        ref = dict(artwork=str(path), sha256=sha256(path.read_bytes()).hexdigest())
        for key, side, kind in values:
            strip = edge_sample(image, key, side, depth=22)
            if strip is not None:
                report.append(dict(key=key, side=side, saved=kind, width=signature(strip), **ref))
        del image
    out = ROOT / 'native-river-reference-widths.json'
    out.write_text(json.dumps(report, indent=2))
    for kind in ('Major River', 'Minor River'):
        print(kind, Counter(x['width'][1] for x in report if x['saved']==kind))

if __name__ == '__main__':
    main()
