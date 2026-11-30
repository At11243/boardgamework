"""Native artwork checks for approving single-terrain CNN relief predictions."""

import numpy as np

from audit_tools.verify_native_land import GRASS, core_masks
from maps.artwork_symbols import DARK_WATER, OPEN_WATER, WOODS_PAINT, blue_ink, compact_lake_dots


WATER_PAINTS = (OPEN_WATER, DARK_WATER, (110, 156, 199), (63, 137, 181),
                (110, 144, 122), (123, 154, 157), (82, 130, 150), (135, 167, 157))


def contains_paint(pixels, mask, colors, minimum):
    return sum(np.count_nonzero(mask & np.all(pixels == color, axis=2)) for color in colors) >= minimum


def relief_boundary_reason(strip):
    """Compare ink on both sides of the printed edge, with either orientation."""
    if strip is None or len(strip) < 25 or strip.shape[1] <= 16:
        return 'Incomplete hexside artwork'
    center = len(strip) // 2
    dark = strip.max(axis=2) < 78
    if dark[center - 6:center + 7, 8:-8].any(axis=0).mean() < .65:
        return 'Incomplete hexside artwork'

    # Check the brown relief bands in the banks as well as in the hex. A band
    # can run right up to the shared grid line while lying on just one side.
    near_edge = strip[center - 11:center + 12, 3:-3]
    mask = np.ones(near_edge.shape[:2], dtype=bool)
    if contains_paint(near_edge, mask, ((83, 71, 46), (75, 62, 37)), 18):
        return 'Brown relief ink near shared hexside'

    # Several broad runs offset from the grid can be sawteeth facing the
    # neighbor. A single transverse stroke such as a road has one run.
    for bank in (dark[center - 12:center - 4], dark[center + 5:center + 13]):
        projection = (bank[:, 3:-3].sum(axis=0) >= 2)
        changes = np.diff(np.r_[False, projection, False].astype(np.int8))
        runs = np.flatnonzero(changes == -1) - np.flatnonzero(changes == 1)
        if np.count_nonzero(runs >= 2) >= 3 and runs.sum() >= 9:
            return 'Repeated dark marks beside shared hexside'
    return None


def relief_vertex_water(pixels, geometry):
    """Check the corner neighborhoods omitted by the edge-aligned strips."""
    x0, y0, _, _ = geometry['bbox']
    y, x = np.ogrid[:pixels.shape[0], :pixels.shape[1]]
    rim, _ = core_masks(pixels.shape, geometry['bbox'], geometry['vertices'], inset=-3)
    corners = np.zeros(pixels.shape[:2], dtype=bool)
    for vx, vy in geometry['vertices']:
        corners |= (x + x0 + .5 - vx)**2 + (y + y0 + .5 - vy)**2 <= 10**2
    corners &= rim
    sample = pixels[corners].astype(np.int16)
    return np.count_nonzero(blue_ink(sample)) >= 4 or contains_paint(pixels, corners, WATER_PAINTS, 4)


def relief_review_reasons(pixels, geometry, terrain):
    """Flag evidence the primary Hills/Mountain classifier can overlook."""
    if terrain not in ('Hills', 'Mountain'):
        raise ValueError('Expected Hills or Mountain')
    bbox, vertices = geometry['bbox'], geometry['vertices']
    rim, _ = core_masks(pixels.shape, bbox, vertices, inset=1.5)
    body, _ = core_masks(pixels.shape, bbox, vertices, inset=4)
    interior, _ = core_masks(pixels.shape, bbox, vertices, inset=8)
    if not interior.any():
        return ['Unreadable artwork']

    reasons = []
    lake_ink = np.all(pixels == OPEN_WATER, axis=2) | np.all(pixels == (63, 137, 181), axis=2)
    if compact_lake_dots(blue_ink(pixels) & rim, known_ink=lake_ink):
        reasons.append('Possible lake dots')
    # Narrow rivers and coast fragments can sit entirely between the grid and
    # the old interior mask. Keep those cases for visual review.
    if contains_paint(pixels, rim, WATER_PAINTS, 6):
        reasons.append('Water or river near hex edge')
    if contains_paint(pixels, rim, WOODS_PAINT, 10):
        reasons.append('Possible woods')
    if (contains_paint(pixels, rim, ((113, 119, 51), (183, 173, 129)), 10)
            or contains_paint(pixels, body, GRASS, 8)):
        reasons.append('Possible additional terrain paint')
    # Thick dark-brown bands are easy to miss in pooled color features.
    # Leave their exact interpretation to hexside review.
    if (contains_paint(pixels, rim, ((83, 71, 46), (75, 62, 37)), 18)
            or contains_paint(pixels, rim, ((63, 66, 63), (63, 68, 71)), 70)):
        reasons.append('Heavy line or hexside ink')
    return reasons
