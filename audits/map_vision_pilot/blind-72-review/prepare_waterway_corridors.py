"""Retrieve visible Wadi and river panels from native artwork for direct review."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import sys

import numpy as np
from PySide6.QtGui import QImage, QImageReader

from audit_tools.campaign_review import campaign_cells, pending_components
from audit_tools.clean_woods import legible_number_box
from audit_tools.terrain import crop_hex, rgb_array
from audit_tools.verify_native_land import core_masks
from maps.artwork_symbols import blue_ink
from maps.campaign_grid_definitions import barbarossa_grids


ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT.parent / "blind-15197-review"))
from prepare_remaining_inland import PAINTS

EXTRA_PAINTS = {"Desert Hills": (183, 173, 129), "Desert Mountain": (150, 143, 108)}


def art_hint(image, geometry):
    interior, digits = core_masks(image.shape, geometry["bbox"], geometry["vertices"], inset=5)
    if not interior.any() or not legible_number_box(image, geometry):
        return None
    inside = image[interior & ~digits]
    wet = blue_ink(image)
    teal = (np.abs(image.astype(np.int16) - (110, 144, 122)).max(axis=2) <= 7)
    if teal.sum() < 50 and wet.sum() < 65:
        return None
    vertices = np.array(geometry["vertices"]) - geometry["bbox"][:2]
    results = defaultdict(list)
    for side, (a, b) in enumerate(zip(vertices, np.roll(vertices, -1, axis=0))):
        delta = b - a
        perp = np.array((-delta[1], delta[0])) / np.linalg.norm(delta)
        points = a + np.linspace(.20, .80, 21)[None, :, None] * delta
        points = points + np.arange(-16, 17)[:, None, None] * perp
        x, y = np.rint(points).astype(int).transpose(2, 0, 1)
        if np.min(x) < 0 or np.max(x) >= image.shape[1] or np.min(y) < 0 or np.max(y) >= image.shape[0]:
            continue
        for label, ink in (("Wadi", teal), ("Blue water", wet)):
            widths = ink[y, x].sum(axis=0)
            if (widths >= 3).mean() >= .73:
                results[label].append(side)
    if not results:
        return None
    fractions = {name: (inside == color).all(axis=1).mean()
                 for name, color in {**PAINTS, **EXTRA_PAINTS}.items()}
    base = max(fractions, key=fractions.get)
    if fractions[base] < .47:
        return None
    tags = [base]
    if base == "Sandy Desert" and (inside == (217, 215, 174)).all(axis=1).sum() > 100:
        tags = ["Salt Marsh"]
    if base == "Desert" and (inside == (150, 133, 116)).all(axis=1).sum() > 465:
        tags = ["Stony Desert"]
    trees = ((inside == (2, 79, 3)).all(axis=1) | (inside == (27, 79, 22)).all(axis=1)).sum()
    if trees > 325:
        tags = ["Woods"] if base == "Clear" else [base, "Woods"]
    if (inside == (113, 119, 51)).all(axis=1).sum() > 120:
        if tags == ["Clear"]:
            tags = ["Swamp"]
        elif tags == ["Woods"]:
            tags = ["Woods", "Swamp"]
    ink_count = int(((inside.max(axis=1) < 145) & (np.ptp(inside, axis=1) < 30)).sum())
    return tags, results, ink_count


def main():
    terrain, graph = [Path(p).read_bytes() for p in ("map_terrain.json", "map_transport.json")]
    records = {tuple(r["key"]): r["properties"] for r in json.loads(terrain)["hexes"]}
    occupied = {tuple(r[f"{e}_key"]) for r in json.loads(graph)["connections"]
                for e in ("source", "target")}
    by_board = defaultdict(list)
    for key in campaign_cells(Path("assets/maps")):
        record = records.get(key, {})
        missing = pending_components(record)
        if missing["details"] and record.get("surface") in (None, "", "Unknown", "Land"):
            if not missing["transport"] or key not in occupied:
                by_board[key[0]].append((key, record, missing))
    QImageReader.setAllocationLimit(2048)
    grouped = defaultdict(list)
    for board, keys in sorted(by_board.items()):
        artwork = QImage(str(Path("assets/maps") / barbarossa_grids[board]["filename"]))
        group_counts = Counter()
        for key, props, pending in keys:
            crop, _, geometry = crop_hex(artwork, key, padding=18)
            if crop is None:
                continue
            info = art_hint(rgb_array(crop), geometry)
            if info is None:
                continue
            tags, lines, ink = info
            if props.get("terrain"):
                if set(tags) != set(props["terrain"]):
                    continue
                tags = props["terrain"]
            if ink > 720:
                continue
            group = "Wadi" if set(lines) == {"Wadi"} else "Blue water"
            group_counts[group] += 1
            grouped[group].append(dict(key=key, terrain=tags, surface="Land", pending=pending,
                                       native_side_hint=lines, neutral_ink=ink))
        print(board, dict(group_counts), flush=True)
        del artwork
    for group, rows in grouped.items():
        selected = sorted(rows, key=lambda r: (sum(r["pending"].values()), r["neutral_ink"], r["key"]))[:240]
        output = ROOT / ("wadi-corridor-preview.json" if group == "Wadi" else "blue-water-corridor-preview.json")
        with output.open("x", encoding="utf-8") as stream:
            json.dump(dict(candidates=sorted(selected, key=lambda row: row["key"]),
                           terrain_sha256=sha256(terrain).hexdigest(),
                           transport_sha256=sha256(graph).hexdigest()), stream, indent=2)
        print(group, len(rows), len(selected), flush=True)


if __name__ == "__main__":
    main()
