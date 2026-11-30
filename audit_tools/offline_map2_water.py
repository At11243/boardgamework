"""Preview Map 2 open-water transport verification on a disconnected Windows host."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from random import Random
import sys

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

import numpy as np

from audit_tools.offline_transport_audit import (
    REGIONS, geometry, page, require_disconnected, write_report,
)
from audit_tools.windows_map_rgb import open_rgb
from maps.campaign_grid_definitions import barbarossa_grids
from maps.hex_model import is_playable_hex, printed_hex_number

BOARD = "Map 2"
QUEUE = PROJECT / "map_batches/campaign-review-20261126-single-review.json"
OUTPUT = PROJECT / "tmp/offline-map2-water"
GRID_INK = ((6, 63, 88), (0, 3, 0), (0, 37, 53), (6, 14, 19))
WATER_OVERPRINT = ((17, 99, 136), (4, 102, 144), (0, 97, 139), (0, 112, 160),
                   (0, 116, 157), (0, 106, 147), (0, 113, 155))
POSITIVE_LABELS = {"Crossing", "Ferry", "High Capacity Ferry"}


def water_background(rgb):
    red, green, blue = np.moveaxis(rgb.astype(np.int16), -1, 0)
    water = ((red <= 2) & (74 <= green) & (green <= 113) & (105 <= blue) & (blue <= 154)
             & (np.abs(45 * (green - 76) - 35 * (blue - 107)) <= 115))
    for color in WATER_OVERPRINT:
        water |= np.all(rgb == color, axis=-1)
    return water


def grid_mask(x, y, vertices, width):
    center = vertices.mean(axis=0)
    grid = np.zeros((y.shape[0], x.shape[1]), dtype=bool)
    inside = np.ones_like(grid)
    for index, (ax, ay) in enumerate(vertices):
        dx, dy = vertices[(index + 1) % 6] - vertices[index]
        length = np.hypot(dx, dy)
        along = (dx * (x - ax) + dy * (y - ay)) / length
        across = (dx * (y - ay) - dy * (x - ax)) / length
        inside &= across >= -9
        grid |= (along >= -1) & (along <= length + 1) & (np.abs(across) <= width)
        dx, dy = vertices[index] - center
        length = np.hypot(dx, dy)
        along = (dx * (x - ax) + dy * (y - ay)) / length
        across = (dx * (y - ay) - dy * (x - ax)) / length
        distance = np.hypot(across, np.minimum(along, 0))
        grid |= ((x - ax)**2 + (y - ay)**2 <= 12**2) & (distance <= width)
    return inside, grid


def complete_grid(image, vertices):
    for index, a in enumerate(vertices):
        b = vertices[(index + 1) % 6]
        length = np.linalg.norm(b - a)
        tangent = (b - a) / length
        normal = np.array((-tangent[1], tangent[0]))
        half = int(length / 2) - 3
        columns = np.arange(-half + 5, half - 4)
        if len(columns) < 16:
            return False
        points = ((a + b) / 2 + columns[None, :, None] * tangent
                  + np.arange(-9, 10)[:, None, None] * normal)
        x, y = np.moveaxis(np.rint(points).astype(int), -1, 0)
        if x.min() < 0 or y.min() < 0 or x.max() >= image.shape[1] or y.max() >= image.shape[0]:
            return False
        stroke = (~water_background(image[y, x])).sum(axis=0)
        present = stroke > 0
        if (stroke.max() > 6 or present.mean() < .94
                or any(part.mean() < .85 for part in np.array_split(present, 4))):
            return False
    return True


def inspect(image, vertices):
    left, top = np.floor(vertices.min(axis=0) - 13).astype(int)
    right, bottom = np.ceil(vertices.max(axis=0) + 13).astype(int)
    if left < 0 or top < 0 or right > image.shape[1] or bottom > image.shape[0]:
        return "clipped artwork"
    rgb = image[top:bottom, left:right]
    y, x = np.ogrid[top:bottom, left:right]
    inside, original_grid = grid_mask(x, y, vertices, 3.5)
    _, aligned_grid = grid_mask(x, y, vertices, 5.5)
    x0, y0 = vertices.min(axis=0)
    width, height = np.ptp(vertices, axis=0)
    digits = ((x >= x0 + .30 * width) & (x < x0 + .70 * width)
              & (y >= y0 + .075 * height) & (y < y0 + .27 * height))
    ink = inside & ~water_background(rgb)
    if (ink & digits).sum() > .50 * digits.sum():
        return "overprinted number area"
    residual = ink & ~(original_grid | digits)
    count = np.count_nonzero(residual)
    if (count > 25 or (residual & ~aligned_grid).any()
            or not set(map(tuple, rgb[residual].tolist())).issubset(GRID_INK)):
        return "unexplained ink near or inside hex"
    red, green, blue = rgb[ink].astype(np.int32).T
    if not ((red <= 24) & (green <= 111) & (blue <= 152)
            & (np.abs(152 * green - 111 * blue) <= 1600)).all():
        return "other ink color"
    if not complete_grid(image, vertices):
        return "thick or incomplete printed grid"
    return "aligned grid" if count else "clean grid"


def snapshot():
    raw = (PROJECT / "map_terrain.json").read_bytes()
    links = (PROJECT / "map_transport.json").read_bytes()
    queue_bytes = QUEUE.read_bytes()
    queue = json.loads(queue_bytes)
    hashes = dict(terrain_sha256=sha256(raw).hexdigest(), transport_sha256=sha256(links).hexdigest(),
                  queue_sha256=sha256(queue_bytes).hexdigest())
    if any(queue.get(field) != hashes[field] for field in ("terrain_sha256", "transport_sha256")):
        raise SystemExit("Review queue does not match the saved map.")
    props = {tuple(row["key"]): row["properties"] for row in json.loads(raw)["hexes"]}
    # One saved link on a seam can be represented by more than one board key.
    from maps.campaign_layout import barbarossa_boards
    offsets = {row[0]: np.array(row[2:4]) for row in barbarossa_boards}

    def location(key):
        return geometry(key).mean(axis=0) + offsets[key[0]]

    endpoints = {tuple(edge[f"{end}_key"]) for edge in json.loads(links)["connections"]
                 for end in ("source", "target")}
    positions = np.asarray([location(key) for key in endpoints]).reshape(-1, 2)
    keys = []
    exclusions = Counter()
    for row in queue["hexes"]:
        key = tuple(row["key"])
        if key[0] != BOARD or row["pending"] != dict(terrain=False, details=False, transport=True):
            continue
        p = props[key]
        if (p.get("surface") != "Water" or p.get("terrain") != ["Lake/Sea"]
                or p.get("review_status") != "Verified" or p.get("transport_review_status") not in (None, "Unknown")
                or any(p.get(field) for field in ("port", "settlement", "hexsides"))):
            exclusions["saved details or transport need individual review"] += 1
        elif row["edges"] or row.get("transport_model_sides") != list(range(6)):
            exclusions["model flagged a crossing or lacks six sides"] += 1
        elif not is_playable_hex(*key) or ((positions - location(key))**2).sum(axis=1).min(initial=np.inf) <= 64:
            exclusions["nonplayable or existing route"] += 1
        else:
            keys.append(key)
    return hashes, keys, exclusions


def artwork_path(board):
    return PROJECT / "assets/maps" / barbarossa_grids[board]["filename"]


def check_controls():
    keys_by_board = {}
    for filename in ("ferry_review_audit.json", "coastal_vertex_challenge.json"):
        path = PROJECT / "audits/map_vision_pilot" / filename
        for row in json.loads(path.read_bytes())["labels"]:
            if row["label"] in POSITIVE_LABELS:
                key = tuple(row["key"])
                keys_by_board.setdefault(key[0], set()).add(key)
    controls = []
    for board, keys in sorted(keys_by_board.items()):
        require_disconnected()
        with open_rgb(artwork_path(board)) as image:
            for key in sorted(keys):
                outcome = inspect(image, geometry(key))
                if outcome in ("aligned grid", "clean grid"):
                    raise SystemExit(f"Known crossing passed the check at {key}. No plan written.")
                controls.append(dict(key=key, result=outcome))
    return controls


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inventory", action="store_true", help="Read records without decoding artwork.")
    args = parser.parse_args()
    if not args.inventory:
        require_disconnected()
    hashes, keys, exclusions = snapshot()
    print(f"{len(keys):,} candidates. Other Map 2 transport-only hexes: {dict(exclusions)}.", flush=True)
    if args.inventory:
        return
    if (OUTPUT / "preview.json").exists():
        raise SystemExit(f"A completed preview already exists in {OUTPUT}.")
    controls = check_controls()
    require_disconnected()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    results = []
    buckets = {"aligned grid": [], "clean grid": []}
    with open_rgb(artwork_path(BOARD)) as image:
        for index, key in enumerate(keys):
            if index % 128 == 0:
                require_disconnected()
            result = inspect(image, geometry(key))
            record = dict(key=key, result=result,
                          printed=printed_hex_number(REGIONS[key[:2]], *key[2:]))
            results.append(record)
            if result in buckets:
                buckets[result].append(record)
        sheets = {}
        for category, rows in buckets.items():
            sample = Random(f"map2-water-{category}").sample(rows, min(60, len(rows)))
            for start in range(0, len(sample), 30):
                require_disconnected()
                batch = sample[start:start + 30]
                name = f"{category.replace(' ', '-')}-{start // 30 + 1}.png"
                page(image, batch, OUTPUT / name)
                sheets[name] = [row["key"] for row in batch]
    require_disconnected()
    if snapshot()[0] != hashes:
        raise SystemExit("The map or queue changed during the scan. No plan written.")
    counts = dict(Counter(row["result"] for row in results))
    write_report(OUTPUT / "preview.json", dict(**hashes, board=BOARD, exclusions=dict(exclusions),
                 counts=counts, results=results, controls=controls, sheets=sheets))
    print(f"Preview complete. {counts}. {len(controls)} crossing controls rejected.", flush=True)
    print(OUTPUT / "preview.json")


if __name__ == "__main__":
    main()
