"""Native-resolution color and shape checks shared by the map review tools."""

import numpy as np


OPEN_WATER = (0, 111, 152)
DARK_WATER = (0, 76, 107)
WOODS_PAINT = ((2, 79, 3), (27, 79, 22))
LAND_PAINT = (
    (197, 197, 162), (206, 204, 164), (200, 200, 166),
    (219, 205, 148), (253, 242, 196), (153, 157, 111),
    (119, 123, 79), (183, 173, 129), *WOODS_PAINT,
)


def blue_ink(rgb):
    if rgb.dtype == np.uint8:
        rgb = rgb.astype(np.int16)
    red, green, blue = np.moveaxis(rgb, -1, 0)
    return (blue - red >= 18) & (green - red >= 7) & (blue >= 110)


def coastal_land_mask(rgb, hex_mask):
    """Find coherent native land paint and nearby texture inside a coastal hex."""
    paint = np.zeros(hex_mask.shape, dtype=bool)
    for color in LAND_PAINT:
        paint |= np.all(rgb == color, axis=2)
    paint |= (rgb.min(axis=2) > 232) & (np.ptp(rgb, axis=2) < 12)
    paint &= hex_mask
    # Printed labels use a thin pale outline. Require some solid ground
    # before counting the surrounding pixels as land.
    height, width = paint.shape
    padded = np.pad(paint, 2)
    cores = paint.copy()
    for y in range(5):
        for x in range(5):
            cores &= padded[y:y + height, x:x + width]
    red, green, blue = np.moveaxis(rgb.astype(np.int16), 2, 0)
    sea = (blue >= 55) & (blue - red >= 18) & (green - red >= 7)
    if cores.sum() < 12:
        # On narrow islands the shoreline may enclose only a few pixels of
        # ground across. Look for black shoreline ink *between* paint and sea.
        if paint.sum() < 30:
            return np.zeros_like(paint)
        dark = hex_mask & (rgb.max(axis=2) <= 35) & (np.ptp(rgb, axis=2) <= 8)
        y, x = np.where(dark)
        shore = np.zeros(len(y), dtype=bool)
        land_pad, sea_pad = np.pad(paint, 2), np.pad(sea, 2)
        y, x = y + 2, x + 2
        for dy, dx in ((0, 1), (1, 0), (0, -1), (-1, 0)):
            land_ahead = land_pad[y + dy, x + dx] | land_pad[y + 2 * dy, x + 2 * dx]
            sea_behind = sea_pad[y - dy, x - dx] | sea_pad[y - 2 * dy, x - 2 * dx]
            shore |= land_ahead & sea_behind
        if shore.sum() < 18:
            return np.zeros_like(paint)

    # Stay close to actual land paint and retain dark and fine terrain marks.
    near_paint = paint.copy()
    for _ in range(3):
        padded = np.pad(near_paint, 1)
        near_paint |= (padded[:-2, 1:-1] | padded[2:, 1:-1]
                       | padded[1:-1, :-2] | padded[1:-1, 2:])
        near_paint &= hex_mask & ~sea
    return near_paint


def components(mask):
    remaining = set(map(tuple, np.argwhere(mask)))
    result = []
    while remaining:
        first = remaining.pop()
        stack = [first]
        points = []
        while stack:
            y, x = stack.pop()
            points.append((y, x))
            for neighbor in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
                if neighbor in remaining:
                    remaining.remove(neighbor)
                    stack.append(neighbor)
        result.append(np.array(points))
    return result


def settlement_symbol(rgb, hex_mask):
    """Return the suggested type and marker position in the native crop."""
    dark = (rgb.max(axis=2) <= 90) & (np.ptp(rgb, axis=2) <= 35)
    if (dark & hex_mask).sum() < 40:
        return None, None
    # Major cities use a fine rectangular lattice of dark type.
    fine = rgb.max(axis=2) < 48
    dots = (fine[2:-2, 2:-2] & hex_mask[2:-2, 2:-2] & ~fine[:-4, 2:-2]
            & ~fine[4:, 2:-2] & ~fine[2:-2, :-4] & ~fine[2:-2, 4:])
    if dots.sum() >= 100:
        for d in range(3, 8):
            lattice = dots[d:, d:] & dots[:-d, d:] & dots[d:, :-d] & dots[:-d, :-d]
            if lattice.sum() >= 32:
                y, x = np.where(lattice)
                if np.ptp(y) >= 15 and np.ptp(x) >= 15:
                    return "Major City", (round(x.mean()) + d + 2, round(y.mean()) + d + 2)
    padded = np.pad(dark, 1)
    nearby = (dark | padded[1:-1, :-2] | padded[1:-1, 2:]
              | padded[:-2, 1:-1] | padded[2:, 1:-1])
    rows, cols = np.where(hex_mask & ~dark)
    height, width = dark.shape
    for radius in (11, 12, 13):
        inside = ((rows >= radius) & (rows < height - radius)
                  & (cols >= radius) & (cols < width - radius))
        y, x = rows[inside], cols[inside]
        corners = nearby[y - radius, x] & nearby[y + radius, x]
        corners &= nearby[y, x - radius] & nearby[y, x + radius]
        y, x = y[corners, None], x[corners, None]
        if not len(x):
            continue
        offset = np.arange(2, radius - 1)
        sides = [nearby[y + sy * offset, x + sx * (radius - offset)].mean(axis=1)
                 for sy, sx in ((-1, -1), (-1, 1), (1, 1), (1, -1))]
        interior = sum(dark[y[:, 0] + dy, x[:, 0] + dx]
                       for dy, dx in ((0, 0), (-5, 0), (5, 0), (0, -5), (0, 5)))
        found = np.flatnonzero((np.min(sides, axis=0) >= .82) & (interior == 0))
        if len(found):
            return "Point of Interest", (int(x[found[0], 0]), int(y[found[0], 0]))

    # Large towns and small cities share the outer ring. Only the small
    # city carries a filled core separated from the ring by a pale gap.
    rows, cols = np.where(hex_mask)
    angles = np.arange(24) * (2 * np.pi / 24)
    for radius in (14, 16, 18, 20):
        inside = ((rows >= radius) & (rows < height - radius)
                  & (cols >= radius) & (cols < width - radius))
        y, x = rows[inside], cols[inside]
        corners = nearby[y - radius, x] & nearby[y + radius, x]
        corners &= nearby[y, x - radius] & nearby[y, x + radius]
        y, x = y[corners, None], x[corners, None]
        if not len(x):
            continue
        ring_y, ring_x = (np.rint(radius * fn(angles)).astype(int) for fn in (np.sin, np.cos))
        round_enough = nearby[y + ring_y, x + ring_x].mean(axis=1) >= .92
        gap_y, gap_x = (np.rint(radius * .74 * fn(angles)).astype(int) for fn in (np.sin, np.cos))
        open_gap = dark[y + gap_y, x + gap_x].mean(axis=1) <= .16
        for i in np.flatnonzero(round_enough & open_gap):
            cy, cx = int(y[i, 0]), int(x[i, 0])
            core = dark[cy - 5:cy + 6, cx - 5:cx + 6].mean()
            if core >= .85:
                return "Small City", (cx, cy)
            if core <= .10:
                return "Large Town", (cx, cy)

    for blob in components(dark & hex_mask):
        if not 175 <= len(blob) <= 460:
            continue
        span = np.ptp(blob, axis=0) + 1
        if (16 <= span.min() and span.max() <= 25 and span.max() - span.min() <= 3
                and .69 <= len(blob) / span.prod() <= .86):
            center = (blob.min(axis=0) + blob.max(axis=0)) / 2
            distance = np.linalg.norm((blob - center) / (span / 2), axis=1)
            if (distance <= 1.11).mean() >= .98:
                return "Town", (round(center[1]), round(center[0]))
    return None, None


def port_symbol(rgb, hex_mask):
    """Return a printed port class and marker position when the anchor is clear."""
    dark = (rgb.max(axis=2) <= 65) & (np.ptp(rgb, axis=2) <= 22)
    if (dark & hex_mask).sum() < 55:
        return None, None
    water = blue_ink(rgb)
    rows, cols = np.where(hex_mask)
    height, width = dark.shape
    fits = (rows >= 16) & (rows < height - 35) & (cols >= 24) & (cols < width - 24)
    rows, cols = rows[fits], cols[fits]
    for solid_box in (True, False):
        if solid_box:
            # The filled frame reverses the anchor to water-colored or pale ink.
            framed = dark[rows + 6, cols - 10] & dark[rows + 6, cols + 10]
            y, x = rows[framed], cols[framed]
            ink = water | (rgb.min(axis=2) >= 85)
        else:
            y, x, ink = rows, cols, dark
        padded = np.pad(ink, 1)
        near = ink | padded[1:-1, :-2] | padded[1:-1, 2:] | padded[:-2, 1:-1] | padded[2:, 1:-1]
        stock = near[y, x - 5] & near[y, x] & near[y, x + 5]
        stock &= near[y - 6, x] & near[y + 6, x] & near[y + 12, x] & near[y + 22, x]
        for cy, cx in zip(y[stock], x[stock]):
            bar = ink[cy - 1:cy + 2, cx - 5:cx + 6].any(axis=0)
            stem = ink[cy + 2:cy + 22, cx - 1:cx + 2].any(axis=1)
            if bar.mean() < .90 or stem.mean() < .90:
                continue
            if (ink[cy + 4:cy + 11, cx - 5:cx - 2].mean() > .25
                    or ink[cy + 4:cy + 11, cx + 3:cx + 6].mean() > .25
                    or ink[cy - 4, cx - 1:cx + 2].mean() > .67):
                continue
            wings = [(14, 12), (16, 10), (20, 7), (22, 4)]
            if any(sum(near[cy + dy, cx + side * dx] for dy, dx in wings) < 3 for side in (-1, 1)):
                continue
            if solid_box:
                box = dark[cy - 8:cy + 27, cx - 13:cx + 14]
                if box.mean() >= .70:
                    return "Great Port", (int(cx), int(cy + 10))
                continue
            # The box outline is often one antialiased gray pixel wide.
            gray = rgb[cy - 16:cy + 35, cx - 24:cx + 24].mean(axis=2)
            frame = dark[cy - 16:cy + 35, cx - 24:cx + 24].copy()
            frame[:, 2:-2] |= gray[:, 2:-2] + 23 < np.minimum(gray[:, :-4], gray[:, 4:])
            frame[2:-2, :] |= gray[2:-2, :] + 23 < np.minimum(gray[:-4, :], gray[4:, :])
            left, right = (max(frame[10:42, 24 + side * x].mean() for x in range(14, 22))
                           for side in (-1, 1))
            top = frame[2:9, 12:37].mean(axis=1).max()
            bottom = frame[41:51, 12:37].mean(axis=1).max()
            edges = (left, right, top, bottom)
            if min(edges) >= .74:
                label = "Large Port"
            elif min(edges) >= .28 and sum(edge < .74 for edge in edges) >= 2:
                label = "General Port"
            elif max(edges) <= .28:
                label = "Small Port"
            else:
                label = "Port class unclear"
            return label, (int(cx), int(cy + 10))
    return None, None


def compact_lake_dots(water, *, known_ink=None):
    """Count filled lake symbols with a solid interior and a compact outline."""
    core = np.pad(water, 1)
    solid = water & core[2:, 1:-1] & core[:-2, 1:-1] & core[1:-1, 2:] & core[1:-1, :-2]
    count = 0
    for blob in components(water):
        if not 20 <= len(blob) <= 180:
            continue
        if known_ink is not None and known_ink[blob[:, 0], blob[:, 1]].sum() < 8:
            continue
        height, width = np.ptp(blob, axis=0) + 1
        if (min(height, width) >= 5 and max(height, width) <= 20
                and len(blob) >= .55 * height * width
                and solid[blob[:, 0], blob[:, 1]].sum() >= 12):
            count += 1
    return count


def hexside_river_candidate(pixels, center):
    """Check for a continuous blue stroke with land at both banks.

    Columns follow the side; rows are native pixels along the side's normal.
    Return a median observed width for review, with zero meaning no candidate.
    """
    exact = np.all(pixels[center - 10:center + 11] == OPEN_WATER, axis=2)
    widths = exact.sum(axis=0)
    if (widths >= 2).mean() < .75:
        return 0
    banks = blue_ink(pixels[:6]), blue_ink(pixels[-6:])
    if any(bank.mean() > .12 for bank in banks):
        return 0
    return int(np.median(widths))
