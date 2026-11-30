"""Retrieve coherent native woodland and lake groups for manual approval."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import sys

import numpy as np
from PySide6.QtGui import QImage, QImageReader

from audit_tools.campaign_review import campaign_cells, pending_components
from audit_tools.clean_woods import legible_number_box
from audit_tools.preview_feature_free import has_positive_details
from audit_tools.terrain import crop_hex, rgb_array
from audit_tools.verify_native_land import core_masks
from maps.artwork_symbols import blue_ink, WOODS_PAINT
from maps.campaign_grid_definitions import barbarossa_grids

ROOT = Path(__file__).parent
GROUND = {
    "Clear": (197, 197, 162), "Steppe": (206, 204, 164), "Hills": (153, 157, 111),
    "Mountain": (119, 123, 79), "Desert": (219, 205, 148), "Desert Hills": (183, 173, 129),
}


def retrieve(pixels, geometry):
    rgb = pixels.astype(np.int16)
    parts = rgb.shape, geometry["bbox"], geometry["vertices"]
    interior, digits = core_masks(*parts, inset=5)
    body = interior & ~digits
    rim, _ = core_masks(*parts, inset=0)
    if not legible_number_box(rgb, geometry):
        return None
    values = rgb[body]
    if not len(values):
        return None
    neutral = (np.ptp(values, axis=1) <= 26) & (values.max(axis=1) <= 130)
    if neutral.sum() > 160:
        return None
    forest = np.logical_or.reduce([np.all(rgb == ink, axis=2) for ink in WOODS_PAINT]) & body
    y, x = np.nonzero(forest)
    h, w = body.shape
    quarters = np.bincount(2 * (y >= h / 2) + (x >= w / 2), minlength=4)
    if len(y) > 25 and (quarters >= 35).sum() < 3:
        return None
    paints = {tag: np.all(values == paint, axis=1).mean() for tag, paint in GROUND.items()}
    base = max(paints, key=paints.get)
    if paints[base] < .46:
        return None
    if base == "Clear":
        if paints["Mountain"] >= .14:
            base = "Mountain"
        elif paints["Hills"] >= .22:
            base = "Hills"
    terrain = [base]
    if len(y) > 260:
        terrain = ["Woods"] if base == "Clear" else [base, "Woods"]
    elif len(y) > 25:
        return None
    swamp = np.all(values == (113, 119, 51), axis=1).sum()
    if swamp > 120:
        terrain = ["Swamp"] if terrain == ["Clear"] else [*terrain, "Swamp"]
    elif swamp > 20:
        return None
    # Witness isolated dots with a native blue core; screen out broad water,
    # shorelines, marsh canals and side-following waterways.
    blue = blue_ink(rgb) & (rgb[..., 0] < 105)
    wet = (blue & rim).sum()
    if wet > 40:
        if wet > 1550 or (blue & rim & ~interior).sum() > 95:
            return None
        from audit_tools.terrain_water_evidence import interior_water_profile
        dots, broad = interior_water_profile(pixels, geometry)
        if broad or dots < 2:
            return None
        terrain = ["Lakes"] if terrain == ["Clear"] else [*terrain, "Lakes"]
    elif wet > 6:
        return None
    return terrain, int(neutral.sum())


def main():
    raw = Path("map_terrain.json").read_bytes()
    links = Path("map_transport.json").read_bytes()
    records = {tuple(r["key"]): r["properties"] for r in json.loads(raw)["hexes"]}
    occupied = {tuple(r[end + "_key"]) for r in json.loads(links)["connections"]
                for end in ("source", "target")}
    by_board = defaultdict(list)
    for key in sorted(campaign_cells(Path("assets/maps"))):
        props = records.get(key, {})
        pending = pending_components(props)
        if (pending["details"] and props.get("surface") in (None, "", "Unknown", "Land")
                and not has_positive_details(props) and (not pending["transport"] or key not in occupied)):
            by_board[key[0]].append((key, props, pending))
    QImageReader.setAllocationLimit(2048)
    selected = defaultdict(list)
    for board, rows in sorted(by_board.items()):
        file = Path("assets/maps") / barbarossa_grids[board]["filename"]
        image = QImage(str(file))
        local = Counter()
        for key, props, pending in rows:
            crop, _, geometry = crop_hex(image, key, padding=4)
            if crop is None:
                continue
            result = retrieve(rgb_array(crop), geometry)
            if result is None:
                continue
            terrain, ink = result
            known = props.get("terrain")
            if known and set(known) != set(terrain):
                local["stored terrain differs"] += 1
                continue
            terrain = known or terrain
            selected[tuple(terrain)].append(dict(key=key, pending=pending, terrain=terrain, surface="Land", native_ink=ink))
            local[tuple(terrain)] += 1
        print(board, dict(local), flush=True)
        del image
    candidates = []
    for label, rows in sorted(selected.items()):
        rows.sort(key=lambda x: (sum(x["pending"].values()), x["native_ink"], x["key"]))
        candidates.extend(sorted(rows[:240], key=lambda x: x["key"]))
    report = dict(candidates=candidates, terrain_sha256=sha256(raw).hexdigest(),
                  transport_sha256=sha256(links).hexdigest())
    (ROOT / "woodland-lake-preview.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("Panels",len(candidates),flush=True)


if __name__ == "__main__":
    main()
