"""Screen legacy suggestions for dry, directly readable native land panels."""

from collections import Counter, defaultdict
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

import numpy as np
from PySide6.QtGui import QImage, QImageReader

from audit_tools.campaign_review import campaign_cells, pending_components
from audit_tools.clean_woods import legible_number_box
from audit_tools.map_vision_pilot import edge_sample
from audit_tools.preview_feature_free import has_positive_details
from audit_tools.terrain import crop_hex, rgb_array
from audit_tools.verify_native_land import core_masks
from maps.artwork_symbols import blue_ink
from maps.campaign_grid_definitions import barbarossa_grids

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT.parent / 'blind-15197-review'))
from prepare_remaining_inland import PAINTS
from apply_sample_transport import editor_neighbor

LEGACY_COMMIT = '67acddb'
EARLIER_COMMIT = '8fc849c'
PAINTS = {k:v for k,v in PAINTS.items() if k in ('Clear','Steppe','Hills','Mountain')}


def historical_suggestions():
    def stored(rev):
        raw = subprocess.check_output(['git','show',rev+':map_terrain.json'])
        return {tuple(r['key']):r['properties'] for r in json.loads(raw)['hexes']}
    old = stored(LEGACY_COMMIT)
    earlier = stored(EARLIER_COMMIT)
    return {k:p for k,p in old.items() if k not in earlier and p.get('review_status') == 'Suggested'}


def matching_suggestion(props, old):
    return (old is not None and props.get('review_status') == 'Suggested'
            and props.get('surface') == old.get('surface') == 'Land'
            and props.get('terrain') == old.get('terrain') and not any(
                name.startswith('terrain_') for name in props))


def terrain_hint(rgb, geometry, *, lake_review=False, river_review=False,
                 weather_review=False, mixed_review=False):
    shape = rgb.shape, geometry['bbox'], geometry['vertices']
    body, nums = core_masks(*shape, inset=4)
    rim, _ = core_masks(*shape, inset=-1)
    values = rgb[body & ~nums]
    if not legible_number_box(rgb, geometry):
        return None
    paints = {name: int((values == color).all(axis=1).sum()) for name,color in PAINTS.items()}
    if max(paints.values()) < 2100:
        return None
    woods = ((rgb==(2,79,3)).all(axis=2)|(rgb==(27,79,22)).all(axis=2)) & body & ~nums
    swamp = (rgb==(113,119,51)).all(axis=2) & body & ~nums
    grass = ((rgb==(128,140,105)).all(axis=2)|(rgb==(114,125,91)).all(axis=2)) & body & ~nums
    tags = []
    for label, mask, minimum in (('Woods',woods,450), ('Swamp',swamp,110), ('Steppe',grass,55)):
        y,x = np.where(mask)
        quarters = np.bincount(2*(y>=rgb.shape[0]/2)+(x>=rgb.shape[1]/2),minlength=4)
        distributed = sum(quarters >= (6 if label != 'Woods' else 35))
        if len(y) >= minimum and distributed >= 3:
            tags.append(label)
        elif len(y) >= minimum/3 and not mixed_review:
            return None
    if paints['Mountain'] >= 1650:
        tags.insert(0,'Mountain')
    elif paints['Mountain'] > 90 and not mixed_review:
        return None
    elif paints['Hills'] >= 1450:
        tags.insert(0,'Hills')
    elif paints['Hills'] > 95 and not mixed_review:
        return None
    if not tags:
        tags = ['Clear']
    if not mixed_review and (('Steppe' in tags and 'Swamp' in tags)
                            or (paints['Steppe'] > 1000 and 'Steppe' not in tags)):
        return None
    teal = (np.abs(rgb.astype(np.int16)-(110,144,122)).max(axis=2)<=8)
    blue = blue_ink(rgb)
    inside_blue = int((blue & body).sum())
    if (teal & rim).sum()>20:
        return None
    if lake_review:
        if not 35 <= inside_blue <= 2100:
            return None
        actual = (rgb==(0,111,152)).all(axis=2)
        if (actual & body).sum() < .43 * inside_blue or (actual & rim & ~body).sum() > 170:
            return None
        if (blue & rim & ~actual).sum() - (blue & body & ~actual).sum() > 260:
            return None
        tags = ['Lakes'] if tags == ['Clear'] else [*tags,'Lakes']
    elif river_review:
        if not 30 <= (blue & rim).sum() or inside_blue > 1900:
            return None
        actual = (rgb==(0,111,152)).all(axis=2)
        if (actual & rim).sum() < .49 * (blue & rim).sum():
            return None
    elif weather_review:
        weather = (rgb==(158,184,189)).all(axis=2) | (rgb==(110,156,199)).all(axis=2)
        if (weather & rim).sum() < 180:
            return None
        actual = (rgb==(0,111,152)).all(axis=2) | (rgb==(63,137,181)).all(axis=2)
        if (actual & rim).sum()>450:
            return None
    elif (blue & rim).sum()>8:
        return None
    danger = ((rgb==(83,71,46)).all(axis=2)|(rgb==(75,62,37)).all(axis=2)) & rim
    if danger.sum()>8:
        return None
    ink = np.ptp(values,axis=1)<=29
    dark = int((ink & (values.max(axis=1)<=145)).sum())
    if dark > (280 if weather_review or mixed_review else 190 if lake_review else 125):
        return None
    return tags,dark,paints


def river_width_hints(image,key):
    widths = {}
    for side in range(6):
        strip = edge_sample(image,key,side,depth=19,endpoint_margin=13)
        if strip is None:
            return None
        blue = blue_ink(strip) & (strip[...,0] < 110)
        counts = blue.sum(axis=0)
        width = int(np.median(counts))
        coverage = (counts>=3).mean()
        if width >= 4 and coverage >= .84 and blue.sum() <= blue.size*.55:
            if 4 <= width <= 10:
                widths[side] = 'Minor River'
            elif 12 <= width <= 19:
                widths[side] = 'Major River'
            else:
                return None
        elif width >= 3:
            return None
    return widths


def usable_waterways(key, props, hints, records, history):
    other = deepcopy(props)
    local = other.get('hexsides',{})
    for side, label in hints.items():
        opposite = editor_neighbor(key,side)
        if opposite is None:
            return False
        for endpoint, s in ((key,side),opposite):
            current = records.get(endpoint,{})
            saved = current.get('hexsides',{}).get(str(s),{})
            value = saved.get('waterway')
            if value == label:
                continue
            if current.get('review_status') == 'Verified':
                return False
            old_side = history.get(endpoint,{}).get('hexsides',{}).get(str(s),{})
            if value not in (None,'Unknown') and not (current.get('review_status') == 'Suggested'
                    and value == 'None' and saved == old_side):
                return False
        if local.get(str(side),{}).get('waterway') == label:
            local[str(side)].pop('waterway')
    return not has_positive_details(other)


def main():
    lake_review = '--lakes' in sys.argv
    river_review = '--rivers' in sys.argv
    weather_review = '--weather' in sys.argv
    mixed_review = '--mixed' in sys.argv
    raw, routes = [Path(f'map_{n}.json').read_bytes() for n in ('terrain','transport')]
    records = {tuple(r['key']):r['properties'] for r in json.loads(raw)['hexes']}
    history = historical_suggestions()
    by_board = defaultdict(list)
    observed = set()
    if river_review or weather_review or mixed_review:
        for name in ('legacy-lakes-rivers-observations.json','legacy-dry-observation-deferrals.json'):
            path = ROOT/name
            if path.exists():
                observed.update(tuple(x['key']) for x in json.loads(path.read_bytes()))
    for key in sorted(set(campaign_cells(Path('assets/maps'))) - observed):
        props = records.get(key,{})
        misses = pending_components(props)
        if (misses['terrain'] and misses['details'] and not misses['transport']
                and matching_suggestion(props,history.get(key))
                and (river_review or not has_positive_details(props))):
            by_board[key[0]].append((key,props,misses))
    QImageReader.setAllocationLimit(2048)
    groups = defaultdict(list)
    for board, targets in sorted(by_board.items()):
        image = QImage(str(Path('assets/maps') / barbarossa_grids[board]['filename']))
        totals = Counter()
        for key,props,pending in targets:
            crop,_,geometry = crop_hex(image,key,padding=4)
            if crop is None:
                continue
            hint = terrain_hint(rgb_array(crop),geometry,lake_review=lake_review,river_review=river_review,
                                weather_review=weather_review,mixed_review=mixed_review)
            if hint is None:
                continue
            labels,ink,paints = hint
            rivers = river_width_hints(image,key) if river_review else {}
            if river_review and (not rivers or not usable_waterways(key,props,rivers,records,history)):
                continue
            groups[tuple(labels)].append(dict(key=key,pending=pending,terrain=labels,surface='Land',
                native_ink=ink,paints=paints,prior_terrain=props['terrain'],water_width_hints=rivers))
            totals[tuple(labels)] += 1
        print(board,len(targets),dict(totals),flush=True)
        del image
    result = dict(candidates=[r for rows in sorted(groups.items()) for r in rows[1]],
                  terrain_sha256=sha256(raw).hexdigest(),transport_sha256=sha256(routes).hexdigest())
    preview = ('legacy-lakes-preview.json' if lake_review else 'legacy-rivers-preview.json'
               if river_review else 'legacy-weather-preview.json' if weather_review
               else 'legacy-mixed-preview.json' if mixed_review else 'legacy-land-preview.json')
    (ROOT/preview).write_text(json.dumps(result,indent=2),encoding='utf-8')
    print('Total',len(result['candidates']))


if __name__ == '__main__':
    main()
