"""Read-only strict artwork gates for feature-free vegetation candidates.

This is a candidate filter, not an independent historical verification system.
The CNN label, stored review state, and a validated visual pilot remain separate.
"""
import numpy as np

from audit_tools.verify_native_land import BACKGROUND, GRASS, core_masks, paint_blend, steppe_pixels
from audit_tools.woods_verification import plain_woods


def legible_number_box(pixels, geometry):
    """Defer erased/truncated printed numbering, without claiming OCR identity."""
    body, digits = core_masks(pixels.shape, geometry["bbox"], geometry["vertices"], inset=3)
    ink = body & digits & (pixels.max(axis=2) <= 110)
    y, x = np.nonzero(ink)
    return bool(len(x) >= 30 and x.max() - x.min() >= 23 and y.max() - y.min() >= 7)


def feature_free_pixels(pixels, geometry, ground, paints, tolerance):
    flat = pixels.reshape(-1, 3).astype(float)
    vegetation = np.max(np.abs(flat - ground), axis=1) <= tolerance
    for paint in paints:
        vegetation |= paint_blend(flat, ground, np.array(paint, dtype=float), tolerance)
    vegetation = vegetation.reshape(pixels.shape[:2])
    body, digits = core_masks(pixels.shape, geometry["bbox"], geometry["vertices"], inset=3)
    rim, _ = core_masks(pixels.shape, geometry["bbox"], geometry["vertices"], inset=-.75)
    # Native print antialiasing is not an exact RGB interpolation. Reuse the
    # existing native-land proportional-darkening tolerance, restricting zero
    # channels separately so water does not require division by zero.
    nonzero = ground > 0
    shade = pixels[:, :, nonzero].astype(float) / ground[nonzero]
    neutral_print = (np.ptp(shade, axis=2) <= .13) & (shade.max(axis=2) <= 1.03)
    if (~nonzero).any():
        neutral_print &= (pixels[:, :, ~nonzero] <= 3).all(axis=2)
    allowed_body = vegetation | (digits & neutral_print)
    # All unexpected ink away from the number box and regular thin grid defers.
    if not allowed_body[body].all():
        return False
    if not (vegetation | neutral_print)[rim & ~body].all():
        return False
    # Require the actual regular grid, so an overlap blank cannot masquerade
    # as a feature-free playable hex. Green tree ink is not neutral grid ink.
    x0, y0, _, _ = geometry["bbox"]
    vertices = np.asarray(geometry["vertices"])
    offsets = np.arange(-2, 3)[:, None]
    along = np.linspace(.16, .84, 32)
    for a, b in zip(vertices, np.roll(vertices, -1, axis=0)):
        dx, dy = b - a
        length = np.hypot(dx, dy)
        x = np.rint(a[0] + dx * along - x0 - offsets * dy / length).astype(int)
        y = np.rint(a[1] + dy * along - y0 + offsets * dx / length).astype(int)
        if not ((0 <= x) & (x < pixels.shape[1]) & (0 <= y) & (y < pixels.shape[0])).all():
            return False
        dark = (pixels[y, x].max(axis=2) <= 100) & neutral_print[y, x]
        if dark.any(axis=0).mean() < .8:
            return False
        # Printed borders can follow the regular hex edge. A broad continuous
        # stroke or repeated border bars must not be accepted as empty grid.
        if (dark.sum(axis=0) >= 4).mean() > .10:
            return False
    return True


def clean_woods_pixels(pixels, geometry):
    return plain_woods(pixels, geometry) and feature_free_pixels(
        pixels, geometry, np.array((197, 197, 162), dtype=float), ((2, 79, 3), (27, 79, 22)), 4)


def clean_steppe_pixels(pixels, geometry):
    return steppe_pixels(pixels, geometry["bbox"], geometry["vertices"]) and feature_free_pixels(
        pixels, geometry, BACKGROUND.astype(float), GRASS, 7)
