"""Preview terrain verification using native Steppe and Hills artwork."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from PySide6.QtGui import QImage, QImageReader

from audit_tools.auto_verify_water import eligible, save_mapping_with_backup
from audit_tools.terrain import crop_hex, rgb_array
from maps.campaign_grid_definitions import barbarossa_grids
from maps.mapping_fields import terrain_component_verified


VERSIONS = {"Steppe": "native_steppe_v2", "Hills": "native_hills_v1"}
BACKGROUND = np.array((206, 204, 164))
GRASS = np.array(((128, 140, 105), (114, 125, 91), (166, 175, 139)))
HILL_PAINT = np.array((153, 157, 111))
CLEAR_PAINT = np.array((197, 197, 162))
# Opaque terrain colors are distinct from the overlay ink that prints over them.
OTHER_TERRAIN_PAINT = ((153, 157, 111), (119, 123, 79), (183, 173, 129), (113, 119, 51),
                       (2, 79, 3), (27, 79, 22), (0, 111, 152), (0, 76, 107))


def core_masks(shape, bbox, vertices, *, inset=3.5):
    h, w = shape[:2]
    x0, y0, _, _ = bbox
    y, x = np.ogrid[:h, :w]
    interior = np.ones((h, w), dtype=bool)
    for (ax, ay), (bx, by) in zip(vertices, [*vertices[1:], vertices[0]]):
        dx, dy = bx - ax, by - ay
        interior &= dx * (y + y0 + .5 - ay) - dy * (x + x0 + .5 - ax) >= inset * np.hypot(dx, dy)
    numbers = (y >= .09 * h) & (y < .28 * h) & (x >= .30 * w) & (x < .70 * w)
    return interior, numbers


def paint_blend(pixels, start, end, tolerance):
    slope = end - start
    amount = np.clip((pixels - start) @ slope / (slope @ slope), 0, 1)
    return np.max(np.abs(pixels - (start + amount[:, None] * slope)), axis=1) <= tolerance


def steppe_pixels(pixels, bbox, vertices):
    h, w = pixels.shape[:2]
    interior, numbers = core_masks(pixels.shape, bbox, vertices)
    body = interior & ~numbers
    if not body.any() or np.all(pixels[body] == BACKGROUND, axis=-1).mean() < .86:
        return False
    rim, _ = core_masks(pixels.shape, bbox, vertices, inset=1.5)
    inside_pixels = pixels[rim]
    for paint in OTHER_TERRAIN_PAINT:
        if np.all(inside_pixels == paint, axis=-1).any():
            return False

    # Positive evidence must include several spatially separated grass marks.
    marks = np.zeros((h, w), dtype=bool)
    for paint in GRASS:
        marks |= np.all(pixels == paint, axis=-1)
    marks &= body
    yy, xx = np.nonzero(marks)
    quadrants = 2 * (yy >= h / 2) + (xx >= w / 2)
    if np.count_nonzero(np.bincount(quadrants, minlength=4) >= 4) < 3:
        return False

    ink = pixels[body & ~np.all(pixels == BACKGROUND, axis=-1)].astype(float)
    blends = np.zeros(len(ink), dtype=bool)
    for paint in GRASS:
        blends |= paint_blend(ink, BACKGROUND, paint, 7)
    # Numbers, narrow route strokes, and grid overprint use nearly neutral
    # ink. Admit strong darkening only inside a small fraction of the hex.
    shade = ink / BACKGROUND
    print_ink = ((np.ptp(shade, axis=1) <= .10) & (shade.max(axis=1) <= .83))
    if not np.all(blends | print_ink) or np.count_nonzero(~blends & print_ink) > .045 * body.sum():
        return False
    digits = pixels[interior & numbers].astype(float)
    darkness = digits / BACKGROUND
    other = np.ptp(darkness, axis=1) > .13
    return bool((darkness <= 1.03).all() and other.sum() <= 4)


def hills_pixels(pixels, bbox, vertices):
    interior, numbers = core_masks(pixels.shape, bbox, vertices)
    rgb = pixels[interior & ~numbers]
    hill = np.all(rgb == HILL_PAINT, axis=1)
    if not len(rgb) or hill.mean() < .65:
        return False
    rim, _ = core_masks(pixels.shape, bbox, vertices, inset=1.5)
    inside_pixels = pixels[rim]
    for paint in (*OTHER_TERRAIN_PAINT[1:], *GRASS):
        if np.all(inside_pixels == paint, axis=-1).any():
            return False
    clear = np.all(rgb == CLEAR_PAINT, axis=1)
    if not paint_blend(rgb[~(hill | clear)].astype(float), HILL_PAINT, CLEAR_PAINT, 4).all():
        return False
    digits = np.unique(pixels[interior & numbers], axis=0).astype(float)
    allowed = paint_blend(digits, HILL_PAINT, CLEAR_PAINT, 4)
    for paint in (HILL_PAINT, CLEAR_PAINT):
        shade = digits / paint
        allowed |= (np.ptp(shade, axis=1) <= .17) & (shade.max(axis=1) <= 1.04)
    return bool(allowed.all())


def preview(queue, raw, links, selected=None, *, terrain="Steppe"):
    criterion = {"Steppe": steppe_pixels, "Hills": hills_pixels}[terrain]
    fingerprints = {"terrain_sha256": sha256(raw).hexdigest(), "transport_sha256": sha256(links).hexdigest()}
    if queue.get("campaign_review") != 1 or any(queue.get(k) != v for k, v in fingerprints.items()):
        raise ValueError("The review queue does not match the saved map.")
    records = {tuple(entry["key"]): entry["properties"] for entry in json.loads(raw)["hexes"]}
    by_board = defaultdict(list)
    for row in queue["hexes"]:
        key = tuple(row["key"])
        if ((selected is None or key in selected) and row["pending"]["terrain"]
                and row.get("terrain_suggestion") == {"surface": "Land", "terrain": [terrain]}
                and eligible(records[key]) and not terrain_component_verified(records[key])):
            by_board[key[0]].append(key)
    accepted = []
    QImageReader.setAllocationLimit(2048)
    for board, keys in sorted(by_board.items()):
        image = QImage(str(Path("assets/maps") / barbarossa_grids[board]["filename"]))
        if image.isNull():
            raise ValueError(f"Cannot load {board} artwork.")
        for key in keys:
            crop, _, geometry = crop_hex(image, key)
            if crop is not None and criterion(rgb_array(crop), geometry["bbox"], geometry["vertices"]):
                accepted.append(key)
        del image
    return {"version": VERSIONS[terrain], "terrain": terrain, **fingerprints, "accepted": accepted,
            "candidates": sum(map(len, by_board.values()))}


def apply_plan(plan, queue, terrain_path, transport_path, backup_path):
    raw, links = terrain_path.read_bytes(), transport_path.read_bytes()
    wanted = {tuple(key) for key in plan["accepted"]}
    terrain = plan.get("terrain", "Steppe")
    current = preview(queue, raw, links, wanted, terrain=terrain)
    if (not wanted or len(wanted) != len(plan["accepted"]) or wanted != set(current["accepted"])
            or any(plan[k] != current[k] for k in ("version", "terrain_sha256", "transport_sha256"))):
        raise ValueError("The native terrain plan no longer matches the queue or artwork.")
    data = json.loads(raw)
    edited = set()
    for row in data["hexes"]:
        key = tuple(row["key"])
        if key in wanted:
            if key in edited:
                raise ValueError(f"Duplicate terrain record for {key}.")
            row["properties"].update(surface="Land", terrain=[terrain], terrain_review_status="Verified",
                                     terrain_component_verification_source=current["version"])
            edited.add(key)
    save_mapping_with_backup(data, terrain_path, transport_path, backup_path, raw, links)
    return len(edited)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--queue", type=Path, required=True)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--terrain", choices=VERSIONS, default="Steppe")
    args = parser.parse_args()
    queue = json.loads(args.queue.read_bytes())
    plan = preview(queue, Path("map_terrain.json").read_bytes(), Path("map_transport.json").read_bytes(),
                   terrain=args.terrain)
    with args.plan.open("x", encoding="utf-8") as stream:
        json.dump(plan, stream)
    print(f"{len(plan['accepted']):,} of {plan['candidates']:,} {args.terrain} candidates passed.",
          dict(Counter(key[0] for key in plan["accepted"])))


if __name__ == "__main__":
    main()
