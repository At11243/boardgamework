"""Verify the terrain component of hexes filled with native water paint."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from PySide6.QtGui import QImage, QImageReader

from audit_tools.auto_verify_water import eligible, save_mapping_with_backup
from audit_tools.map_vision_pilot import edge_sample
from audit_tools.terrain import crop_hex, region_for, rgb_array
from maps.artwork_symbols import DARK_WATER, OPEN_WATER
from maps.campaign_grid_definitions import barbarossa_grids
from maps.hex_model import hex_center, is_playable_hex
from maps.mapping_fields import terrain_component_verified
from rapid_map_reviewer import canonical_hex_key


VERSION = "open_water_terrain_v1"


def water_paint(pixels):
    return np.all(pixels == OPEN_WATER, axis=-1) | np.all(pixels == DARK_WATER, axis=-1)


def dark_water_ink(pixels):
    # Antialiased black digits and blue zone lines can add a few red levels.
    rgb = pixels.astype(np.int32)
    return ((rgb[..., 0] <= 24) & (rgb[..., 1] <= 111) & (rgb[..., 2] <= 152)
            & (np.abs(152 * rgb[..., 1] - 111 * rgb[..., 2]) <= 1600))


def water_core(pixels, inset):
    height, width = inset.shape
    y, x = np.ogrid[:height, :width]
    number = (y >= .09 * height) & (y < .28 * height) & (x >= .30 * width) & (x < .70 * width)
    other = inset & ~water_paint(pixels)
    return (inset.any() and not (other & ~number).any() and other.sum() <= .07 * inset.sum()
            and bool(dark_water_ink(pixels[other]).all()))


def water_rim(pixels, inset, geometry):
    left, top, _, _ = geometry["bbox"]
    y, x = np.ogrid[top:top + pixels.shape[0], left:left + pixels.shape[1]]
    inside = np.ones(pixels.shape[:2], dtype=bool)
    vertices = geometry["vertices"]
    for (ax, ay), (bx, by) in zip(vertices, [*vertices[1:], vertices[0]]):
        dx, dy = bx - ax, by - ay
        inside &= dx * (y + .5 - ay) - dy * (x + .5 - ax) >= 1.5 * np.hypot(dx, dy)
    return bool(dark_water_ink(pixels[inside & ~inset]).all())


def water_side(strip):
    if strip is None or strip.shape[1] <= 20:
        return False
    band = strip[:, 10:-10]
    middle = len(band) // 2
    approach = band[middle + 9:middle + 15]
    black = np.all(band[middle - 6:middle + 7] <= (18, 70, 96), axis=-1)
    return (black.any(axis=0).mean() >= .70 and water_paint(approach).mean() >= .90
            and bool(dark_water_ink(approach).all()))


def water_hex(image, key):
    grid = region_for(key)["grid"]
    x, y = hex_center(grid, *key[2:])
    if image.pixelColor(round(x), round(y)).getRgb()[:3] not in (OPEN_WATER, DARK_WATER):
        return False
    crop, inset, geometry = crop_hex(image, key)
    if crop is None:
        return False
    pixels = rgb_array(crop)
    return (water_core(pixels, inset) and water_rim(pixels, inset, geometry)
            and all(water_side(edge_sample(image, key, side, depth=16)) for side in range(6)))


def preview(raw, transport, selected=None):
    QImageReader.setAllocationLimit(2048)
    candidates = defaultdict(list)
    for row in json.loads(raw.decode("utf-8-sig"))["hexes"]:
        key = tuple(row["key"])
        properties = row["properties"]
        if ((selected is None or key in selected) and eligible(properties) and not terrain_component_verified(properties)
                and is_playable_hex(*key) and canonical_hex_key(key) == key):
            candidates[key[0]].append(key)
    accepted = []
    for board, keys in sorted(candidates.items()):
        image = QImage(str(Path("assets/maps") / barbarossa_grids[board]["filename"]))
        if image.isNull():
            raise ValueError(f"Cannot read {board} artwork.")
        accepted.extend(key for key in keys if water_hex(image, key))
        del image
    return {"version": VERSION, "terrain_sha256": sha256(raw).hexdigest(),
            "transport_sha256": sha256(transport).hexdigest(), "accepted": accepted}


def apply_plan(plan, terrain_path, transport_path, backup_path):
    raw, links = terrain_path.read_bytes(), transport_path.read_bytes()
    if (plan["version"] != VERSION or plan["terrain_sha256"] != sha256(raw).hexdigest()
            or plan["transport_sha256"] != sha256(links).hexdigest()):
        raise ValueError("Mapping data changed since preview. Generate a fresh plan.")
    wanted = {tuple(key) for key in plan["accepted"]}
    if len(wanted) != len(plan["accepted"]) or wanted != set(preview(raw, links, wanted)["accepted"]):
        raise ValueError("Some candidates no longer pass the artwork check.")
    data = json.loads(raw.decode("utf-8-sig"))
    edited = set()
    for row in data["hexes"]:
        key = tuple(row["key"])
        if key not in wanted:
            continue
        if key in edited:
            raise ValueError(f"Duplicate map record for {key}.")
        row["properties"].update(surface="Water", terrain=["Lake/Sea"], terrain_review_status="Verified",
                                 terrain_component_verification_source=VERSION)
        edited.add(key)
    if edited:
        save_mapping_with_backup(data, terrain_path, transport_path, backup_path, raw, links)
    return len(edited)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--backup", type=Path)
    args = parser.parse_args()
    terrain, transport = Path("map_terrain.json"), Path("map_transport.json")
    if args.apply:
        if args.backup is None:
            parser.error("--apply needs --backup")
        count = apply_plan(json.loads(args.plan.read_bytes()), terrain, transport, args.backup)
        print(f"Verified terrain only for {count:,} water hexes.")
        return
    plan = preview(terrain.read_bytes(), transport.read_bytes())
    with args.plan.open("x", encoding="utf-8") as stream:
        json.dump(plan, stream, indent=2)
    print(f"{len(plan['accepted']):,} terrain candidates.", dict(Counter(key[0] for key in plan["accepted"])))


if __name__ == "__main__":
    main()
