"""Replay original printed navigation-hazard evidence."""

from hashlib import sha256

import numpy as np

from audit_tools.map_vision_pilot import (
    crossing_stroke_review,
    edge_sample,
    possible_ferry,
    vertex_crossing_score,
)
from audit_tools.terrain import crop_hex, rgb_array
from audit_tools.verify_native_land import core_masks
from audits.map_vision_pilot.target27078.native_transport_omissions import original_board
from maps.artwork_symbols import OPEN_WATER, DARK_WATER, coastal_land_mask, components

HAZARD_INK = ((29,31,28),(38,42,46),(0,37,53),(29,20,0),(28,28,20))
HAZARD_FIELDS = ('rocky_coast', 'reefs', 'restricted_waters')


def native_stipple(key):
    cut,_,geometry=crop_hex(original_board(key[0]),key,padding=8)
    if cut is None:
        return None
    rgb=rgb_array(cut)
    core,digits=core_masks(rgb.shape,geometry['bbox'],geometry['vertices'],inset=6)
    water=np.all(rgb==OPEN_WATER,axis=2)|np.all(rgb==DARK_WATER,axis=2)
    dark=(rgb.max(axis=2)<80)&~water&core&~digits
    points=[]
    for component in components(dark):
        if not 3<=len(component)<=65:
            continue
        y,x=component.T
        dy,dx=np.ptp(y)+1,np.ptp(x)+1
        if max(dy,dx)>14 or min(dy,dx)<2 or not .35<=dy/dx<=3:
            continue
        window=water[y.min()-3:y.max()+4,x.min()-3:x.max()+4]
        if window.size==0 or window.mean()<=.55:
            continue
        values=rgb[y,x]
        stock=sum(np.all(values==color,axis=1).sum() for color in HAZARD_INK)
        if stock<.8*len(values):
            continue
        points.append([int(x.min()),int(y.min()),int(dx),int(dy),int(stock)])
    if len(points)<5 or sum(p[-1] for p in points)<35:
        return None
    return {'native_crop_sha256':sha256(rgb.tobytes()).hexdigest(),'native_stipple_components':points,
            'native_stipple_pixels':sum(p[-1] for p in points),'covered_land':int(coastal_land_mask(rgb,core).sum())}



def check_navigation_hazards(receipt):
    proofs = {}
    for row in receipt.get('approvals', ()):
        if proof := row.get('reviewed_navigation_hazard'):
            key = tuple(row['key'])
            assert row['surface'] in ('Mixed land/water', 'Water')
            assert proof == native_stipple(key)
            proofs[key] = proof

    edits = {}
    for edit in receipt['edits']:
        key = tuple(edit['key'])
        before = edit['before']
        after = edit.get('after', before | edit.get('patch', {}))
        if before.get('navigation_hazard') != after.get('navigation_hazard'):
            assert before.get('navigation_hazard') in (None, 'Unknown')
            assert before.get('review_status') != 'Verified'
            assert after.get('navigation_hazard') == 'Present' and key in proofs
        if key in proofs:
            assert after.get('navigation_hazard') == 'Present'
            edits[key] = proofs[key]
        assert all(before.get(field) == after.get(field) for field in HAZARD_FIELDS)
    assert edits == proofs


def empty_route_proof(key):
    """Confirm all six original strips on a manually read empty layout."""
    source = original_board(key[0])
    strips = [edge_sample(source, key, side, depth=24, endpoint_margin=2)
              for side in range(6)]
    if any(strip is None or crossing_stroke_review(strip, allow_bend=True)
           or possible_ferry(strip) or vertex_crossing_score(strip) >= .60 for strip in strips):
        return None
    return [sha256(strip.tobytes()).hexdigest() for strip in strips]


def check_hazard_route_absences(receipt, network):
    confirmations = receipt.get("native_hazard_no_route_proof", ())
    if not confirmations:
        return
    targets = {tuple(edit["key"]) for edit in receipt["edits"]}
    links = {tuple(row[f"{end}_key"])
             for row in network["connections"]
             for end in ("source", "target")}
    assert not receipt.get("added_connections")
    for confirmation in confirmations:
        key = tuple(confirmation["key"])
        assert key not in links and key in targets
        assert confirmation["native_hazard"] == native_stipple(key)
        assert confirmation["source_strip_hashes"] == empty_route_proof(key)
