"""Preview and apply terrain-component review for uniform native land artwork."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
from random import Random
import json

import numpy as np
from PySide6.QtGui import QImage, QImageReader

from audit_tools.auto_verify_water import eligible, save_mapping_with_backup
from audit_tools.terrain import crop_hex, rgb_array
from maps.campaign_grid_definitions import barbarossa_grids
from maps.hex_model import is_playable_hex
from rapid_map_reviewer import canonical_hex_key

VERSION = "uniform_native_land_v2"
PAINT = {(197, 197, 162): "Clear", (219, 205, 148): "Desert", (253, 242, 196): "Sandy Desert"}


def uniform_land(image, key):
    crop, _, geometry = crop_hex(image, key)
    if crop is None:
        return None
    a = rgb_array(crop)
    h, w = a.shape[:2]
    paint = tuple(a[h // 2, w // 2])
    if paint not in PAINT:
        return None
    x0, y0, _, _ = geometry["bbox"]
    yy, xx = np.ogrid[y0:y0 + h, x0:x0 + w]
    interior = np.ones((h, w), dtype=bool)
    vertices = geometry["vertices"]
    for (ax, ay), (bx, by) in zip(vertices, [*vertices[1:], vertices[0]]):
        dx, dy = bx - ax, by - ay
        interior &= dx * (yy + .5 - ay) - dy * (xx + .5 - ax) >= 4 * np.hypot(dx, dy)
    y, x = np.ogrid[:h, :w]
    digits = (y >= .09 * h) & (y < .28 * h) & (x >= .30 * w) & (x < .70 * w)
    if not (interior & ~digits).any() or not np.all(a[interior & ~digits] == paint):
        return None
    ink = a[interior & digits].astype(float) / np.array(paint)
    if not len(ink) or np.ptp(ink, axis=1).max() > .13 or ink.max() > 1.03:
        return None
    # A board overlap can erase the grid and leave an apparently uniform
    # background. Check all six printed sides before accepting the crop.
    offsets = np.arange(-3, 4)[:, None]
    along = np.linspace(.16, .84, 24)
    for (ax, ay), (bx, by) in zip(vertices, [*vertices[1:], vertices[0]]):
        dx, dy = bx - ax, by - ay
        length = np.hypot(dx, dy)
        x = np.rint(ax + dx * along - x0 - offsets * dy / length).astype(int)
        y = np.rint(ay + dy * along - y0 + offsets * dx / length).astype(int)
        # Vertical sides can lie at the crop edge. Discard samples outside
        # rather than treating them as part of the stroke.
        inside = (0 <= x) & (x < w) & (0 <= y) & (y < h)
        dark = (a[y.clip(0, h - 1), x.clip(0, w - 1)].max(axis=2) <= 100) & inside
        if dark.any(axis=0).mean() < .80:
            return None
    return PAINT[paint]


def preview(raw, transport, board, selected=None):
    QImageReader.setAllocationLimit(2048)
    by_board = defaultdict(list)
    for row in json.loads(raw.decode("utf-8-sig"))["hexes"]:
        key = tuple(row["key"])
        props = row["properties"]
        if ((board is not None and key[0] != board) or (selected is not None and key not in selected)
                or props.get("terrain_review_status") == "Verified"
                or not eligible(props) or not is_playable_hex(*key) or canonical_hex_key(key) != key):
            continue
        by_board[key[0]].append(key)
    accepted = []
    for name in ([board] if board is not None else barbarossa_grids):
        image = QImage(str(Path("assets/maps") / barbarossa_grids[name]["filename"]))
        if image.isNull():
            raise ValueError(f"Cannot read {name} artwork.")
        for key in by_board.get(name, ()):
            label = uniform_land(image, key)
            if label:
                accepted.append({"key": list(key), "terrain": label})
        del image
    return {"version": VERSION, "board": board, "terrain_sha256": sha256(raw).hexdigest(),
            "transport_sha256": sha256(transport).hexdigest(), "accepted": accepted}


def apply_plan(plan, terrain_path, transport_path, backup_path):
    raw, transport = terrain_path.read_bytes(), transport_path.read_bytes()
    if (plan["version"] != VERSION or plan["terrain_sha256"] != sha256(raw).hexdigest()
            or plan["transport_sha256"] != sha256(transport).hexdigest()):
        raise ValueError("Map or transport changed since preview. Generate a fresh preview.")
    wanted = {tuple(row["key"]): row["terrain"] for row in plan["accepted"]}
    current = preview(raw, transport, plan["board"], set(wanted))
    proposed = {tuple(r["key"]): r["terrain"] for r in current["accepted"]}
    if len(wanted) != len(plan["accepted"]) or len(proposed) != len(current["accepted"]) or wanted != proposed:
        raise ValueError("Some pilot candidates no longer pass the artwork check.")
    data = json.loads(raw.decode("utf-8-sig"))
    for row in data["hexes"]:
        key = tuple(row["key"])
        if key in wanted:
            row["properties"].update(surface="Land", terrain=[wanted[key]], terrain_review_status="Verified",
                                     terrain_component_verification_source=VERSION)
    if wanted:
        save_mapping_with_backup(data, terrain_path, transport_path, backup_path, raw, transport)
    return len(wanted)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--board", choices=sorted(barbarossa_grids))
    scope.add_argument("--all-boards", action="store_true")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--backup", type=Path)
    args = parser.parse_args()
    terrain, transport = Path("map_terrain.json"), Path("map_transport.json")
    if args.apply:
        if args.backup is None:
            parser.error("--apply needs --backup")
        print(f"Verified terrain only for {apply_plan(json.loads(args.plan.read_bytes()), terrain, transport, args.backup)} hexes.")
    else:
        if (args.board is None and not args.all_boards) or (args.limit is not None and args.limit < 1):
            parser.error("preview needs --board or --all-boards, and any limit must be positive")
        plan = preview(terrain.read_bytes(), transport.read_bytes(), args.board)
        accepted = plan["accepted"]
        if args.limit is not None and len(accepted) > args.limit:
            plan["accepted"] = Random(f"{VERSION}:{args.board}").sample(accepted, args.limit)
        with args.plan.open("x", encoding="utf-8") as stream:
            json.dump(plan, stream, indent=2)
        print(f"{len(accepted)} candidates. Selected {len(plan['accepted'])}.",
              dict(Counter(row["terrain"] for row in plan["accepted"])))


if __name__ == "__main__":
    main()
