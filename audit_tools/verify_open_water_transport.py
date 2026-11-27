"""Preview and apply empty transport on verified water with clean edge artwork."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from PySide6.QtGui import QImage, QImageReader

from audit_tools.auto_verify_water import save_mapping_with_backup
from audit_tools.terrain import region_for, rgb_array
from maps.campaign_grid_definitions import barbarossa_grids
from maps.hex_model import hex_center, hex_vertices
from rapid_map_reviewer import canonical_hex_key


VERSION = "open_water_empty_transport_v1"


def blue_water(pixels):
    """Only the two blue paints and their antialiased transition."""
    red, green, blue = np.moveaxis(pixels.astype(np.int16), -1, 0)
    return ((red <= 2) & (74 <= green) & (green <= 113) & (105 <= blue) & (blue <= 154)
            & (np.abs(45 * (green - 76) - 35 * (blue - 107)) <= 115))


def distance_to_ray(x, y, dx, dy):
    length = np.hypot(dx, dy)
    along = (dx * x + dy * y) / length
    across = (dx * y - dy * x) / length
    return np.hypot(across, np.minimum(along, 0))


def clean_perimeter(image, center, vertices):
    """Check both approaches, including the three grid rays at each vertex."""
    left, top = np.floor(vertices.min(axis=0) - 11).astype(int)
    right, bottom = np.ceil(vertices.max(axis=0) + 12).astype(int)
    if left < 0 or top < 0 or right > image.width() or bottom > image.height():
        return False
    rgb = rgb_array(image.copy(left, top, right - left, bottom - top))
    water = blue_water(rgb)
    if not water[round(center[1]) - top, round(center[0]) - left]:
        return False
    y, x = np.ogrid[top:bottom, left:right]
    perimeter = np.zeros(water.shape, dtype=bool)
    grid = np.zeros(water.shape, dtype=bool)
    for i, (ax, ay) in enumerate(vertices):
        dx, dy = vertices[(i + 1) % 6] - vertices[i]
        length = np.hypot(dx, dy)
        along = (dx * (x - ax) + dy * (y - ay)) / length
        across = np.abs(dx * (y - ay) - dy * (x - ax)) / length
        span = (0 <= along) & (along <= length)
        perimeter |= span & (across <= 10)
        grid |= span & (across <= 4)
        corner = (x - ax)**2 + (y - ay)**2 <= 10**2
        perimeter |= corner
        # Two rays belong to this hex, and the third separates its neighbors.
        for vx, vy in (vertices[i - 1] - vertices[i], vertices[(i + 1) % 6] - vertices[i],
                       vertices[i] - center):
            grid |= corner & (distance_to_ray(x - ax, y - ay, vx, vy) <= 4)
        # Limit the grid stroke to five pixels across each regular side.
        t = np.linspace(10, length - 10, round(length) - 19)
        offsets = np.arange(-4, 5)[:, None]
        sx = np.rint(ax + (dx * t - dy * offsets) / length).astype(int) - left
        sy = np.rint(ay + (dy * t + dx * offsets) / length).astype(int) - top
        hits = (~water[sy, sx]).sum(axis=0)
        if hits.max() > 5 or (hits > 0).mean() < .70:
            return False
    # The masked grid may contain dark ink, but never road colors or white labels.
    dark_grid = np.all(rgb <= (24, 111, 152), axis=-1)
    return bool((water | (grid & dark_grid))[perimeter].all())


def previews(queue, raw, links, selected=None):
    fingerprints = {"terrain_sha256": sha256(raw).hexdigest(), "transport_sha256": sha256(links).hexdigest()}
    if queue.get("campaign_review") != 1 or any(queue.get(k) != v for k, v in fingerprints.items()):
        raise ValueError("Review queue does not match the saved map.")
    records = {tuple(entry["key"]): entry["properties"] for entry in json.loads(raw)["hexes"]}
    linked = {canonical_hex_key(edge[f"{end}_key"]) for edge in json.loads(links)["connections"]
              for end in ("source", "target")}
    by_board = defaultdict(list)
    for row in queue["hexes"]:
        key = tuple(row["key"])
        if ((selected is not None and key not in selected) or key in linked or row["edges"]
                or row.get("transport_model_sides") != list(range(6))
                or row["pending"] != {"terrain": False, "details": False, "transport": True}):
            continue
        props = records[key]
        if (props.get("surface") == "Water" and props.get("terrain") == ["Lake/Sea"]
                and props.get("review_status") == "Verified" and props.get("transport_review_status") in (None, "Unknown")
                and not any(props.get(field) for field in ("port", "settlement", "hexsides"))):
            by_board[key[0]].append(key)
    QImageReader.setAllocationLimit(2048)
    accepted = []
    for board, keys in sorted(by_board.items()):
        image = QImage(str(Path("assets/maps") / barbarossa_grids[board]["filename"]))
        if image.isNull():
            raise ValueError(f"Cannot load {board} artwork.")
        for key in keys:
            grid = region_for(key)["grid"]
            center = np.array(hex_center(grid, *key[2:]))
            if clean_perimeter(image, center, np.array(hex_vertices(grid, *center))):
                accepted.append(key)
        del image
    return {"version": VERSION, **fingerprints, "accepted": accepted,
            "candidates": sum(map(len, by_board.values()))}


def apply_plan(plan, queue, terrain_path, transport_path, backup_path):
    raw, links = terrain_path.read_bytes(), transport_path.read_bytes()
    wanted = {tuple(key) for key in plan["accepted"]}
    current = previews(queue, raw, links, wanted)
    if (not wanted or len(wanted) != len(plan["accepted"]) or wanted != set(current["accepted"])
            or any(plan[k] != current[k] for k in ("version", "terrain_sha256", "transport_sha256"))):
        raise ValueError("The transport plan no longer matches the queue or artwork.")
    data = json.loads(raw)
    edited = set()
    for row in data["hexes"]:
        key = tuple(row["key"])
        if key in wanted:
            if key in edited:
                raise ValueError(f"Duplicate terrain record for {key}.")
            row["properties"].update(transport_review_status="Verified", transport_verification_source=VERSION)
            edited.add(key)
    save_mapping_with_backup(data, terrain_path, transport_path, backup_path, raw, links)
    return len(edited)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--queue", type=Path, required=True)
    parser.add_argument("--plan", type=Path, required=True)
    args = parser.parse_args()
    queue = json.loads(args.queue.read_bytes())
    plan = previews(queue, Path("map_terrain.json").read_bytes(), Path("map_transport.json").read_bytes())
    with args.plan.open("x", encoding="utf-8") as stream:
        json.dump(plan, stream)
    print(f"{len(plan['accepted']):,} of {plan['candidates']:,} eligible water hexes passed.",
          dict(Counter(key[0] for key in plan["accepted"])))


if __name__ == "__main__":
    main()
