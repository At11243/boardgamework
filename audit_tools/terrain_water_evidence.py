"""Distinguish printed lake symbols from ambiguous water on native hex artwork."""

import numpy as np

from audit_tools.relief_features import WATER_PAINTS
from audit_tools.verify_native_land import core_masks
from maps.artwork_symbols import OPEN_WATER, blue_ink, compact_lake_dots, components


def interior_lake_dots(pixels, geometry):
    """Count intact lake-like marks while leaving other water for review."""
    dots, _ = interior_water_profile(pixels, geometry)
    return dots


def interior_water_profile(pixels, geometry):
    """Check enclosed symbols and broad water that extends into the hex."""
    args = pixels.shape, geometry['bbox'], geometry['vertices']
    interior, _ = core_masks(*args, inset=5)
    core, _ = core_masks(*args, inset=10)
    known = np.all(pixels == OPEN_WATER, axis=2)
    if np.count_nonzero(known & interior) < 8:
        return 0, False
    water = blue_ink(pixels)
    enclosed = np.zeros_like(water)
    broad_water = False
    minimum_core_water = max(100, .025 * np.count_nonzero(core))
    for blob in components(water):
        y, x = blob.T
        if len(blob) <= 180 and interior[y, x].all():
            enclosed[y, x] = True
        elif len(blob) > 180 and np.count_nonzero(core[y, x]) >= minimum_core_water:
            broad_water = True
    return compact_lake_dots(enclosed, known_ink=known), broad_water


def water_evidence(pixels, geometry):
    """Report clear land, enclosed lake dots, or water needing visual review."""
    args = pixels.shape, geometry['bbox'], geometry['vertices']
    outline, _ = core_masks(*args, inset=-.75)
    interior, _ = core_masks(*args, inset=2.5)
    wet = blue_ink(pixels)
    for color in WATER_PAINTS:
        wet |= np.all(pixels == color, axis=2)
    if not np.any(wet & outline):
        return 'none'
    if np.any(wet & outline & ~interior):
        return 'edge or continuous water'

    # Classify intact blobs from the full crop. Masking at the hex edge
    # first can turn a slice of a river or coast into a compact blob.
    known = np.all(pixels == OPEN_WATER, axis=2)
    enclosed = np.zeros_like(wet)
    substantial_blobs = 0
    for blob in components(wet):
        y, x = blob.T
        if not outline[y, x].any():
            continue
        if len(blob) > 180 or not interior[y, x].all():
            return 'edge or continuous water'
        enclosed[y, x] = True
        substantial_blobs += len(blob) >= 20
    matches = compact_lake_dots(enclosed, known_ink=known)
    if matches >= 2 and matches == substantial_blobs:
        return 'lake dots'
    return 'ambiguous interior water'


def lake_review_hint(label, margin, pixels, geometry):
    """Use enclosed dots to prioritize lake review, even beside edge water."""
    hint = {'suggestion': label, 'model_suggestion': label, 'distance_margin': margin}
    if pixels is None:
        hint.update(suggestion=None, review_reason='Lake artwork unavailable')
        return hint

    dots, broad_water = interior_water_profile(pixels, geometry)
    hint['enclosed_lake_dots'] = dots
    if dots and broad_water:
        hint.update(suggestion=None, review_reason='Lake-like marks and broad water inside hex; check surface')
    elif dots >= 2:
        hint.update(suggestion='Lakes', review_reason='Multiple distinct lake-like marks inside hex')
    elif label == 'Lakes' or dots == 1:
        hint.update(suggestion=None, review_reason='Check whether isolated blue ink is a lake symbol')
    return hint
