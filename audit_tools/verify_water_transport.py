"""Preview and apply verification of open-water hexes with no transport artwork."""
import argparse
from collections import Counter
from hashlib import sha256
from itertools import groupby
import json
from pathlib import Path

import numpy as np
from PySide6.QtGui import QImage, QImageReader

from audit_tools.auto_verify_water import eligible, plain_water, save_mapping_with_backup
from audit_tools.map_vision_pilot import possible_ferry, edge_sample
from audit_tools.terrain import crop_hex, rgb_array
from audit_tools.whole_hex_preview import clean_water_properties, grid_only_water_image, reciprocal_edges
from maps.campaign_grid_definitions import barbarossa_grids
from maps.hex_model import is_playable_hex
from rapid_map_reviewer import canonical_hex_key


VERSION = "plain_water_transport_v1"


def water_artwork(image, key):
    crop, _, geometry = crop_hex(image, key)
    if crop is None:
        return False
    x0, y0, _, _ = geometry["bbox"]
    y, x = np.ogrid[y0:y0 + crop.height(), x0:x0 + crop.width()]
    mask = np.ones((crop.height(), crop.width()), dtype=bool)
    vertices = geometry["vertices"]
    for (ax, ay), (bx, by) in zip(vertices, [*vertices[1:], vertices[0]]):
        dx, dy = bx - ax, by - ay
        # Narrow exclusion band for the regular printed grid. The edge check
        # below independently checks for thick overprint on the grid itself.
        mask &= dx * (y + .5 - ay) - dy * (x + .5 - ax) >= 3.5 * np.hypot(dx, dy)
    return plain_water(rgb_array(crop), mask) and grid_only_water_image(image, key)


def eligible_transport(properties, key, linked):
    return (key not in linked and properties.get("transport_review_status") in (None, "Unknown")
            and clean_water_properties(properties))


def preview(raw, transport, selected=None):
    data = json.loads(raw.decode("utf-8-sig"))
    records = {tuple(row["key"]): row["properties"] for row in data["hexes"]
               if is_playable_hex(*row["key"]) and canonical_hex_key(row["key"]) == tuple(row["key"])}
    linked = {canonical_hex_key(link[f"{end}_key"]) for link in
              json.loads(transport.decode("utf-8-sig"))["connections"] for end in ("source", "target")}
    accepted = []
    QImageReader.setAllocationLimit(2048)
    for board, group in groupby(sorted(records), key=lambda key: key[0]):
        keys = list(group)
        candidates = [key for key in keys if (selected is None or key in selected)
                      and eligible_transport(records[key], key, linked)]
        if not candidates:
            continue
        opposite = reciprocal_edges(keys)
        image = QImage(str(Path("assets/maps") / barbarossa_grids[board]["filename"]))
        if image.isNull():
            raise ValueError(f"Cannot read {board} artwork.")
        for key in candidates:
            twins = [opposite.get((key, side)) for side in range(6)]
            if not all(twins) or not water_artwork(image, key):
                continue
            for neighbor, side in twins:
                strip = edge_sample(image, neighbor, side)
                if strip is None or possible_ferry(strip):
                    break
            else:
                accepted.append(key)
        del image
    return {"version": VERSION, "terrain_sha256": sha256(raw).hexdigest(),
            "transport_sha256": sha256(transport).hexdigest(), "accepted": accepted}


def apply_plan(plan, terrain_path, transport_path, backup_path):
    raw, transport = terrain_path.read_bytes(), transport_path.read_bytes()
    if (plan["version"] != VERSION or plan["terrain_sha256"] != sha256(raw).hexdigest()
            or plan["transport_sha256"] != sha256(transport).hexdigest()):
        raise ValueError("Mapping data changed since preview. Generate a fresh plan.")
    intended = {tuple(key) for key in plan["accepted"]}
    if intended != set(preview(raw, transport, intended)["accepted"]):
        raise ValueError("Some candidates no longer pass the artwork check.")
    data = json.loads(raw.decode("utf-8-sig"))
    for row in data["hexes"]:
        if tuple(row["key"]) not in intended:
            continue
        properties = row["properties"]
        if eligible(properties):
            properties.update(surface="Water", terrain=["Lake/Sea"], review_status="Verified",
                              terrain_verification_source=VERSION)
        properties.update(transport_review_status="Verified", transport_verification_source=VERSION)
    if intended:
        save_mapping_with_backup(data, terrain_path, transport_path, backup_path, raw, transport)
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
        plan = json.loads(args.plan.read_bytes())
        print(f"Verified {apply_plan(plan, terrain, transport, args.backup)} water hexes.")
    else:
        plan = preview(terrain.read_bytes(), transport.read_bytes())
        args.plan.parent.mkdir(parents=True, exist_ok=True)
        with args.plan.open("x", encoding="utf-8") as stream:
            json.dump(plan, stream, indent=2)
        print(f"Found {len(plan['accepted'])} candidates.", dict(Counter(key[0] for key in plan["accepted"])))


if __name__ == "__main__":
    main()
