"""Preview and apply conservative terrain-only verification of plain water."""
import argparse
from collections import Counter
from hashlib import sha256
from itertools import groupby
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZipFile, ZIP_DEFLATED

import numpy as np
from PySide6.QtGui import QImage, QImageReader

from audit_tools.map_vision_pilot import WATER as WATER_RGB, edge_sample
from audit_tools.terrain import crop_hex, rgb_array
from maps.campaign_grid_definitions import barbarossa_grids
from maps.hex_model import is_playable_hex


WATER = np.array(WATER_RGB)
VERSION = "plain_water_v1"


def eligible(properties):
    # Preserve manually entered terrain, settlement and hexside information.
    return properties.get("review_status") not in ("Verified", "In progress") and all(
        properties.get(field) in (None, "", [], {}, "Unknown")
        for field in ("terrain", "surface", "settlement", "port", "hexsides")
    )


def plain_water(pixels, mask):
    if not mask.any():
        return False
    different = mask & np.any(pixels != WATER, axis=2)
    y, x = np.nonzero(different)
    height, width = mask.shape
    if not len(x):
        return True
    if len(x) > 0.035 * mask.sum() or not (
        x.min() >= .32 * width and x.max() < .68 * width
        and y.min() >= .09 * height and y.max() < .28 * height
    ):
        return False
    # Number ink can only darken the exact water background.
    ink = pixels[y, x].astype(float)
    return bool(np.all(ink[:, 0] <= 18) and np.all(ink[:, 1:] <= WATER[1:])
                and np.all(np.abs(152 * ink[:, 1] - 111 * ink[:, 2]) <= 1000))


def plain_water_edges(image, key):
    for side in range(6):
        strip = edge_sample(image, key, side)
        if strip is None:
            return False
        center = strip.shape[0] // 2
        # Check on both sides of the grid stroke, short of the next hex's digits.
        if np.any(strip[center - 9:center - 5] != WATER) or np.any(strip[center + 6:center + 10] != WATER):
            return False
    return True


def preview(raw, transport, boards, *, selected=None):
    records = json.loads(raw.decode("utf-8-sig"))["hexes"]
    linked = {tuple(link[endpoint]) for link in json.loads(transport.decode("utf-8-sig"))["connections"]
              for endpoint in ("source_key", "target_key")}
    unfinished = sorted(tuple(row["key"]) for row in records
                        if (not boards or row["key"][0] in boards) and eligible(row["properties"])
                        and (selected is None or tuple(row["key"]) in selected)
                        and tuple(row["key"]) not in linked and is_playable_hex(*row["key"]))
    QImageReader.setAllocationLimit(2048)
    accepted = []
    for board, keys in groupby(unfinished, key=lambda key: key[0]):
        image = QImage(str(Path("assets/maps") / barbarossa_grids[board]["filename"]))
        if image.isNull():
            raise ValueError(f"Unable to read artwork for {board}.")
        for key in keys:
            crop, mask, _ = crop_hex(image, key)
            if crop is not None and plain_water(rgb_array(crop), mask) and plain_water_edges(image, key):
                accepted.append(key)
        del image
    return {"version": VERSION, "terrain_sha256": sha256(raw).hexdigest(),
            "transport_sha256": sha256(transport).hexdigest(),
            "eligible": len(unfinished), "accepted": accepted}


def apply_plan(plan, terrain_path, transport_path, backup_path):
    raw, transport = terrain_path.read_bytes(), transport_path.read_bytes()
    if (plan["version"] != VERSION or sha256(raw).hexdigest() != plan["terrain_sha256"]
            or sha256(transport).hexdigest() != plan["transport_sha256"]):
        raise ValueError("Map or transport changed since preview. Generate a fresh preview.")
    data = json.loads(raw.decode("utf-8-sig"))
    keys = {tuple(key) for key in plan["accepted"]}
    edited = set()
    for row in data["hexes"]:
        key = tuple(row["key"])
        if key in keys and eligible(row["properties"]):
            row["properties"].update(surface="Water", terrain=["Lake/Sea"], review_status="Verified",
                                     terrain_verification_source=VERSION)
            edited.add(key)
    if keys != edited:
        raise ValueError("The preview contains a missing or ineligible hex.")
    if not edited:
        return 0
    save_mapping_with_backup(data, terrain_path, transport_path, backup_path, raw, transport)
    return len(edited)


def save_mapping_with_backup(data, terrain_path, transport_path, backup_path, raw, transport):
    backup_path.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(backup_path, "x", compression=ZIP_DEFLATED) as archive:
        archive.writestr(terrain_path.name, raw)
        archive.writestr(transport_path.name, transport)
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=terrain_path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(data, stream, indent=2, ensure_ascii=False)
        from time import sleep

        for attempt in range(5):
            if terrain_path.read_bytes() != raw or transport_path.read_bytes() != transport:
                raise ValueError("The map changed during save. Generate a fresh preview.")
            try:
                temporary.replace(terrain_path)
            except PermissionError:
                if attempt == 4:
                    raise
                sleep(.4 * (attempt + 1))
            else:
                break
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--board", action="append", choices=sorted(barbarossa_grids))
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--backup", type=Path)
    args = parser.parse_args()
    terrain, transport = Path("map_terrain.json"), Path("map_transport.json")
    if args.apply:
        if args.backup is None:
            parser.error("--apply needs --backup")
        plan = json.loads(args.plan.read_text(encoding="utf-8"))
        keys = {tuple(key) for key in plan["accepted"]}
        confirmed = preview(terrain.read_bytes(), transport.read_bytes(), None, selected=keys)
        if set(confirmed["accepted"]) != keys:
            raise ValueError("Some preview candidates no longer pass the artwork check.")
        print(f"Verified terrain for {apply_plan(plan, terrain, transport, args.backup)} hexes.")
    else:
        plan = preview(terrain.read_bytes(), transport.read_bytes(), args.board)
        args.plan.parent.mkdir(parents=True, exist_ok=True)
        with args.plan.open("x", encoding="utf-8") as stream:
            json.dump(plan, stream, indent=2)
        print(f"Accepted {len(plan['accepted'])} of {plan['eligible']} eligible hexes.")
        print(dict(Counter(key[0] for key in plan["accepted"])))


if __name__ == "__main__":
    main()
