"""Corroborate hand-read ferry marks on the original paired water approaches."""

from hashlib import sha256

import numpy as np

from audit_tools.map_vision_pilot import edge_sample
from audit_tools.review_training import edge_id
from audits.map_vision_pilot.target27078.expanded_native_ferry_proof import expanded_ferry_dashes
from audits.map_vision_pilot.target27078.native_transport_omissions import original_board
from maps.artwork_symbols import OPEN_WATER, DARK_WATER, components


def native_ferry_dashes(key, side):
    strip = edge_sample(original_board(key[0]), key, side, depth=47, endpoint_margin=-12)
    if strip is None:
        return None
    middle = len(strip) // 2
    dark = strip.max(axis=2) < 77
    dark[middle - 3:middle + 4] = False
    water = np.all(strip == OPEN_WATER, axis=2) | np.all(strip == DARK_WATER, axis=2)

    candidates = []
    for block in components(dark):
        y, x = block.T
        if not 12 <= len(block) <= 48 or x.min() < 13 or x.max() >= strip.shape[1] - 13:
            continue
        if np.ptp(x) > 13 or np.ptp(y) > 14 or y.min() < 3 or y.max() >= len(strip) - 3:
            continue
        cx, cy = float(np.median(x)), float(np.median(y) - middle)
        if not 6 <= abs(cy) <= 19:
            continue
        shore = water[y.min() - 3:y.max() + 4, x.min() - 3:x.max() + 4]
        if shore.mean() < .52:
            continue
        candidates.append((cx, cy, len(block)))

    lower = [point for point in candidates if point[1] < 0]
    upper = [point for point in candidates if point[1] > 0]
    if len(lower) != 1 or len(upper) != 1:
        return None
    x0, y0, _ = lower[0]
    x1, y1, _ = upper[0]
    if abs(x1 - x0) > 14:
        return None
    return dict(approaches=[list(lower[0]), list(upper[0])],
                center_intercept=x0 + (x1 - x0) * (-y0 / (y1 - y0)),
                columns=strip.shape[1], sha256=sha256(strip.tobytes()).hexdigest())


def direct_or_expanded_ferry(key, side):
    return native_ferry_dashes(key, side) or expanded_ferry_dashes(key, side)


def check_ferry_approaches(receipt):
    signed = receipt.get("native_ferry_approach_proof", ())
    if not signed:
        return
    new = {
        frozenset((tuple(row[f"{end}_key"]), row[f"{end}_side"]) for end in ("source", "target"))
        for row in receipt["added_connections"] if row["type"] == "Ferry"
    }
    assert len(new) == len(receipt["added_connections"])
    for row in signed:
        first, second = row["endpoints"]
        a, b = (tuple(first["key"]), first["side"]), (tuple(second["key"]), second["side"])
        assert a[0][0] == b[0][0] and edge_id(*a) == edge_id(*b)
        assert frozenset((a, b)) in new
        p, q = first["source"], second["source"]
        assert direct_or_expanded_ferry(*a) == p and direct_or_expanded_ferry(*b) == q
        assert p["columns"] == q["columns"]
        assert abs(p["center_intercept"] + q["center_intercept"] - p["columns"] + 1) <= 3
    assert len(signed) == len(new)
