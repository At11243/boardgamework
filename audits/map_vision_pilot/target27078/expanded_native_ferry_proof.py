"""Collect continued original ferry dashes through a partly crowded approach."""
from hashlib import sha256

import numpy as np

from audit_tools.map_vision_pilot import edge_sample
from audits.map_vision_pilot.target27078.native_transport_omissions import original_board
from maps.artwork_symbols import OPEN_WATER, DARK_WATER, components


def expanded_ferry_dashes(key, side):
    strip = edge_sample(original_board(key[0]), key, side, depth=47, endpoint_margin=-12)
    if strip is None:
        return None
    middle = len(strip) // 2
    dark = strip.max(axis=2) < 77
    dark[middle - 3:middle + 4] = False
    water = np.all(strip == OPEN_WATER, axis=2) | np.all(strip == DARK_WATER, axis=2)
    points = []
    for block in components(dark):
        y, x = block.T
        if not 11 <= len(block) <= 47 or x.min() < 11 or x.max() >= strip.shape[1] - 11:
            continue
        if np.ptp(x) > 13 or np.ptp(y) > 14 or y.min() < 3 or y.max() >= len(strip) - 3:
            continue
        center_x, center_y = float(np.median(x)), float(np.median(y) - middle)
        if not 6 <= abs(center_y) <= 42:
            continue
        if water[y.min() - 3:y.max() + 4, x.min() - 3:x.max() + 4].mean() < .50:
            continue
        points.append((center_x, center_y, len(block)))

    options = []
    for lower in (point for point in points if -25 <= point[1] < 0):
        for upper in (point for point in points if 0 < point[1] <= 25):
            span = upper[1] - lower[1]
            if span > 42:
                continue
            slope = (upper[0] - lower[0]) / span
            if abs(slope) > 1.15:
                continue
            intercept = lower[0] - slope * lower[1]
            if not 16 <= intercept < strip.shape[1] - 16:
                continue
            extensions = []
            for point in points:
                gap = min(abs(point[1] - lower[1]), abs(point[1] - upper[1]))
                if not lower[1] <= point[1] <= upper[1] and 6 <= gap <= 18:
                    if abs(point[0] - intercept - slope * point[1]) <= 3.4:
                        extensions.append(point)
            if extensions:
                third = min(extensions, key=lambda point: abs(point[0] - intercept - slope * point[1]))
                options.append((span, intercept, lower, upper, third))
    if not options or max(row[1] for row in options) - min(row[1] for row in options) > 6:
        return None
    _, intercept, lower, upper, third = min(options)
    return dict(
        approaches=[list(lower), list(upper), list(third)],
        center_intercept=intercept,
        columns=strip.shape[1],
        sha256=sha256(strip.tobytes()).hexdigest(),
        method="three aligned dashes",
    )
