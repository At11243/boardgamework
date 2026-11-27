"""Native artwork checks for confirming the Woods-only CNN label."""

import numpy as np

from audit_tools.relief_features import WATER_PAINTS, contains_paint
from audit_tools.terrain_water_evidence import water_evidence
from audit_tools.verify_native_land import core_masks
from maps.artwork_symbols import WOODS_PAINT, blue_ink


COMPETING_PAINT = ((206, 204, 164), (153, 157, 111), (119, 123, 79), (183, 173, 129),
                   (113, 119, 51), (219, 205, 148), (253, 242, 196), (116, 220, 159))
RELIEF_PAINT = {'Hills': (153, 157, 111), 'Mountain': (119, 123, 79)}


def distributed_trees(pixels, body, numbers):
    trees = np.any(np.all(pixels[:, :, None] == np.array(WOODS_PAINT), axis=3), axis=2)
    y, x = np.nonzero(trees & body & ~numbers)
    quadrants = 2 * (y >= pixels.shape[0] / 2) + (x >= pixels.shape[1] / 2)
    return bool(np.count_nonzero(np.bincount(quadrants, minlength=4) >= 35) >= 3)


def plain_woods(pixels, geometry):
    """Require repeated tree ink on clear ground, without competing features."""
    rim, _ = core_masks(pixels.shape, geometry['bbox'], geometry['vertices'], inset=1.5)
    body, numbers = core_masks(pixels.shape, geometry['bbox'], geometry['vertices'], inset=5)
    if not body.any() or np.all(pixels[body] == (197, 197, 162), axis=1).mean() < .25:
        return False
    if (contains_paint(pixels, rim, COMPETING_PAINT, 5) or contains_paint(pixels, rim, WATER_PAINTS, 4)
            or np.count_nonzero(blue_ink(pixels) & rim) >= 8):
        return False
    return distributed_trees(pixels, body, numbers)


def water_at_woods_boundary(pixels, geometry):
    """Distinguish water outside the hex from water touching its printed boundary."""
    inside, _ = core_masks(pixels.shape, geometry['bbox'], geometry['vertices'], inset=-.75)
    water = blue_ink(pixels)
    for color in WATER_PAINTS:
        water |= np.all(pixels == color, axis=2)
    if (water & inside).any():
        return 'touching'
    return 'outside' if water.sum() >= 4 else 'none'


def woods_with_lakes(pixels, geometry):
    """Require tree symbols and compact lake dots completely within the hex."""
    args = pixels.shape, geometry['bbox'], geometry['vertices']
    body, numbers = core_masks(*args, inset=5)
    rim, _ = core_masks(*args, inset=1)
    if (not body.any() or np.all(pixels[body] == (197, 197, 162), axis=1).mean() < .25
            or contains_paint(pixels, rim, COMPETING_PAINT, 5)
            or not distributed_trees(pixels, body, numbers)):
        return False
    return water_evidence(pixels, geometry) == 'lake dots'


def wooded_relief(pixels, geometry, relief):
    """Require independent, distributed evidence of the relief paint and tree symbols."""
    target = RELIEF_PAINT[relief]
    body, numbers = core_masks(pixels.shape, geometry['bbox'], geometry['vertices'], inset=5)
    rim, _ = core_masks(pixels.shape, geometry['bbox'], geometry['vertices'], inset=1.5)
    if not body.any() or not distributed_trees(pixels, body, numbers):
        return False
    base = np.all(pixels == target, axis=2) & body & ~numbers
    if base.sum() < .24 * body.sum():
        return False
    y, x = np.nonzero(base)
    quadrants = 2 * (y >= pixels.shape[0] / 2) + (x >= pixels.shape[1] / 2)
    if np.count_nonzero(np.bincount(quadrants, minlength=4) >= .035 * body.sum()) < 3:
        return False
    # Hill-colored skirts can surround a mountain center on this artwork.
    allowed = {target, RELIEF_PAINT['Hills']} if relief == 'Mountain' else {target}
    competing = tuple(color for color in COMPETING_PAINT if color not in allowed)
    return not (contains_paint(pixels, rim, competing, 5) or contains_paint(pixels, rim, WATER_PAINTS, 4)
                or np.count_nonzero(blue_ink(pixels) & rim) >= 8)
