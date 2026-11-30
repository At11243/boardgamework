"""Check for empty transport on verified, uniform inland hexes and their neighbors."""

import argparse
from collections import Counter, defaultdict
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from PySide6.QtGui import QImage, QImageReader

from audit_tools.auto_verify_water import save_mapping_with_backup
from audit_tools.map_vision_pilot import edge_sample
from audit_tools.terrain import region_for, rgb_array
from audit_tools.verify_plain_land import PAINT, uniform_land
from audit_tools.whole_hex_preview import reciprocal_edges
from maps.campaign_grid_definitions import barbarossa_grids
from maps.hex_model import hex_center, hex_vertices, is_playable_hex
from maps.mapping_fields import terrain_component_verified
from rapid_map_reviewer import canonical_hex_key

VERSION = "uniform_land_transport_v1"
COLORS = {label: np.array(color) for color, label in PAINT.items()}
UNIFORM_TERRAIN = {(label,) for label in COLORS}


def grid_ink(pixels, paint):
    """The dark grid can only darken the adjacent native paint."""
    tint = pixels.astype(float) / paint
    return bool(not len(tint) or (tint.max() <= 1.03 and np.ptp(tint, axis=1).max() <= .15))


def clean_edge(strip, paint):
    if strip is None:
        return False
    center = len(strip) // 2
    same = np.all(strip == paint, axis=2)
    outside = np.abs(np.arange(len(strip)) - center) > 3
    return (same[outside].all() and (~same).sum(axis=0).max() <= 4
            and grid_ink(strip[~same], paint))


def cell_vertices(key):
    grid = region_for(key)["grid"]
    return np.asarray(hex_vertices(grid, *hex_center(grid, *key[2:])))


def clean_vertex(image, center, neighbors, paint):
    """Check the area omitted from the straight edge strips."""
    radius = 8
    left, top = map(int, np.floor(center - radius))
    right, bottom = map(int, np.ceil(center + radius + 1))
    if left < 0 or top < 0 or right > image.width() or bottom > image.height():
        return False
    pixels = rgb_array(image.copy(left, top, right - left, bottom - top))
    y, x = np.mgrid[top:bottom, left:right]
    dx, dy = x + .5 - center[0], y + .5 - center[1]
    patch = dx * dx + dy * dy <= radius * radius
    grid = np.zeros(patch.shape, dtype=bool)
    for vertices in neighbors:
        matches = np.flatnonzero(np.linalg.norm(vertices - center, axis=1) < .01)
        for index in matches:
            for adjacent in (index - 1, (index + 1) % 6):
                vx, vy = vertices[adjacent] - center
                length = np.hypot(vx, vy)
                grid |= ((dx * vx + dy * vy >= -length)
                         & (np.abs(dx * vy - dy * vx) <= 2.4 * length))
    same = np.all(pixels == paint, axis=2)
    return bool(same[patch & ~grid].all() and grid_ink(pixels[patch & ~same], paint))


def preview(terrain, transport, selected=None):
    rows = {}
    by_board = defaultdict(list)
    for row in json.loads(terrain.decode("utf-8-sig"))["hexes"]:
        key = tuple(row["key"])
        if is_playable_hex(*key) and canonical_hex_key(key) == key:
            rows[key] = row["properties"]
            by_board[key[0]].append(key)
    if len(rows) != sum(map(len, by_board.values())):
        raise ValueError("Duplicate map keys.")
    linked = {canonical_hex_key(tuple(edge[f"{endpoint}_key"]))
              for edge in json.loads(transport.decode("utf-8-sig"))["connections"]
              for endpoint in ("source", "target")}
    QImageReader.setAllocationLimit(2048)
    accepted = []
    for board, keys in by_board.items():
        candidates = [key for key in keys if (selected is None or key in selected)
                      and key not in linked and terrain_component_verified(rows[key])
                      and rows[key].get("surface") == "Land"
                      and tuple(rows[key].get("terrain") or ()) in UNIFORM_TERRAIN
                      and rows[key].get("transport_review_status") in (None, "Unknown")]
        if not candidates:
            continue
        opposite = reciprocal_edges(keys)
        image = QImage(str(Path("assets/maps") / barbarossa_grids[board]["filename"]))
        if image.isNull():
            raise ValueError(f"Cannot read {board} artwork.")

        @lru_cache(maxsize=None)
        def solid(key):
            return uniform_land(image, key)

        for key in candidates:
            label = rows[key]["terrain"][0]
            paint = COLORS[label]
            opposite_sides = [opposite.get((key, side)) for side in range(6)]
            if not all(opposite_sides) or solid(key) != label:
                continue
            if not all(solid(neighbor) == label for neighbor, _ in opposite_sides):
                continue
            if not all(clean_edge(edge_sample(image, key, side, depth=10), paint) for side in range(6)):
                continue
            vertices = cell_vertices(key)
            neighbors = [vertices, *(cell_vertices(neighbor) for neighbor, _ in opposite_sides)]
            if all(clean_vertex(image, vertex, neighbors, paint) for vertex in vertices):
                accepted.append(key)
        del image
    return {"version": VERSION, "terrain_sha256": sha256(terrain).hexdigest(),
            "transport_sha256": sha256(transport).hexdigest(), "accepted": accepted}


def apply_plan(plan, terrain_path, transport_path, backup_path):
    raw, links = terrain_path.read_bytes(), transport_path.read_bytes()
    if (plan["version"] != VERSION or plan["terrain_sha256"] != sha256(raw).hexdigest()
            or plan["transport_sha256"] != sha256(links).hexdigest()):
        raise ValueError("The map changed since preview. Generate a fresh plan.")
    intended = {tuple(key) for key in plan["accepted"]}
    if len(intended) != len(plan["accepted"]) or intended != set(preview(raw, links, intended)["accepted"]):
        raise ValueError("Some candidates no longer pass the artwork check.")
    data = json.loads(raw.decode("utf-8-sig"))
    for row in data["hexes"]:
        if tuple(row["key"]) in intended:
            row["properties"].update(transport_review_status="Verified", transport_verification_source=VERSION)
    if intended:
        save_mapping_with_backup(data, terrain_path, transport_path, backup_path, raw, links)
    return len(intended)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--backup", type=Path)
    args = parser.parse_args()
    terrain, transport = Path("map_terrain.json"), Path("map_transport.json")
    if args.apply:
        if args.backup is None:
            parser.error("--apply requires --backup")
        print(f"Verified transport only for {apply_plan(json.loads(args.plan.read_bytes()), terrain, transport, args.backup)} hexes.")
    else:
        plan = preview(terrain.read_bytes(), transport.read_bytes())
        with args.plan.open("x", encoding="utf-8") as stream:
            json.dump(plan, stream, indent=2)
        print(f"{len(plan['accepted'])} candidates.", dict(Counter(key[0] for key in plan["accepted"])))


if __name__ == "__main__":
    main()
