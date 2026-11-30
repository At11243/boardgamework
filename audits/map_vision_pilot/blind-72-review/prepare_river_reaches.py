"""Retrieve clear native narrow-river stretches for individual artwork decisions."""
from collections import Counter, defaultdict
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

import numpy as np
from PySide6.QtGui import QImage, QImageReader

from audit_tools.campaign_review import campaign_cells, pending_components
from audit_tools.preview_feature_free import has_positive_details
from audit_tools.terrain import crop_hex, rgb_array
from audit_tools.verify_native_land import core_masks
from maps.artwork_symbols import blue_ink
from maps.campaign_grid_definitions import barbarossa_grids
from prepare_waterway_corridors import art_hint

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT.parent / "blind-15197-review"))
from apply_sample_transport import editor_neighbor

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--branch", action="store_true")
    options = parser.parse_args()
    raw = Path("map_terrain.json").read_bytes()
    graph = Path("map_transport.json").read_bytes()
    records = {tuple(r["key"]): r["properties"] for r in json.loads(raw)["hexes"]}
    incident = {tuple(c[f"{end}_key"]) for c in json.loads(graph)["connections"]
                for end in ("source", "target")}
    cells = set(campaign_cells(Path("assets/maps")))
    seen = set()
    if options.branch:
        earlier = json.loads((ROOT / "river-reach-manifest.json").read_bytes())
        seen = {tuple(row["key"]) for row in earlier["candidates"]}
    boards = defaultdict(list)
    for key in sorted(cells):
        if key in seen:
            continue
        p = records.get(key, {})
        missing = pending_components(p)
        if (missing["details"] and not has_positive_details(p)
                and p.get("surface") in (None, "", "Unknown", "Land")
                and not (missing["transport"] and key in incident)):
            boards[key[0]].append((key, p, missing))
    QImageReader.setAllocationLimit(2048)
    selected = []
    for board, entries in sorted(boards.items()):
        image = QImage(str(Path("assets/maps") / barbarossa_grids[board]["filename"]))
        counts = Counter()
        for key, props, missing in entries:
            crop, _, geometry = crop_hex(image, key, padding=18)
            if crop is None:
                continue
            pixels = rgb_array(crop)
            hint = art_hint(pixels, geometry)
            if hint is None:
                continue
            tags, lines, ink = hint
            if ink > (500 if options.branch else 100) or set(lines) != {"Blue water"} or (props.get("terrain") and props["terrain"] != tags):
                continue
            # Rendering hints only: preserve saved conflicts and screen out
            # thick water fills, pale zone bands and apparent opposing coastlines.
            band = blue_ink(pixels) & (pixels[..., 0] < 110)
            inner, _ = core_masks(pixels.shape, geometry["bbox"], geometry["vertices"], inset=14)
            if (band & inner).sum() > (340 if options.branch else 120):
                continue
            vertices = np.array(geometry["vertices"]) - geometry["bbox"][:2]
            river_sides = []
            incompatible = False
            for side, (a, b) in enumerate(zip(vertices, np.roll(vertices, -1, axis=0))):
                delta = b - a
                unit = np.array((-delta[1], delta[0])) / np.linalg.norm(delta)
                points = a + np.linspace(.19, .81, 21)[None, :, None] * delta
                points = points + np.arange(-17, 18)[:, None, None] * unit
                x, y = np.rint(points).astype(int).transpose(2, 0, 1)
                widths = band[y, x].sum(axis=0)
                if np.median(widths) < 3:
                    continue
                if np.median(widths) not in range(5 if options.branch else 6, 11) or np.percentile(widths, 75) > (14 if options.branch else 11):
                    incompatible = True
                    break
                opposite = editor_neighbor(key, side)
                if opposite is None or opposite[0] not in cells:
                    incompatible = True
                    break
                reverse_key, reverse_side = opposite
                reverse = records.get(reverse_key, {})
                water = reverse.get("hexsides", {}).get(str(reverse_side), {}).get("waterway")
                if water not in (None, "Unknown", "Minor River") or (
                    reverse.get("review_status") == "Verified" and water != "Minor River"
                ):
                    incompatible = True
                    break
                river_sides.append(side)
            if incompatible or sorted(lines["Blue water"]) != river_sides:
                continue
            counts[tuple(tags)] += 1
            selected.append(dict(key=key, terrain=tags, surface="Land", pending=missing,
                                 river_side_hint=river_sides, source_neutral_ink=ink))
        print(board, dict(counts), flush=True)
        del image
    name = "river-branch-preview.json" if options.branch else "river-reach-preview.json"
    with (ROOT / name).open("x", encoding="utf-8") as f:
        json.dump(dict(candidates=selected, terrain_sha256=sha256(raw).hexdigest(),
                       transport_sha256=sha256(graph).hexdigest()), f, indent=2)

if __name__ == "__main__":
    main()
