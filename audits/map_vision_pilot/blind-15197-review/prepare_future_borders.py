"""Retrieve original artwork panels showing possible segmented borders."""
import json
from collections import defaultdict
from hashlib import sha256
from pathlib import Path

import numpy as np
from PySide6.QtGui import QImage, QImageReader

from apply_woods_borders import future_border_pattern
from prepare_remaining_inland import ROOT, panel_hint
from audit_tools.campaign_review import campaign_cells, pending_components
from audit_tools.preview_feature_free import has_positive_details
from audit_tools.terrain import crop_hex, rgb_array
from maps.campaign_grid_definitions import barbarossa_grids


def future_hint(pixels, geometry):
    vertices = np.array(geometry["vertices"]) - geometry["bbox"][:2]
    answers = []
    for side, (a, b) in enumerate(zip(vertices, np.roll(vertices, -1, axis=0))):
        delta = b - a
        perp = np.array((-delta[1], delta[0])) / np.linalg.norm(delta)
        samples = a + np.linspace(.08, .92, 51)[None, :, None] * delta
        samples = samples + np.arange(-17, 18)[:, None, None] * perp
        x, y = np.rint(samples).astype(int).transpose(2, 0, 1)
        if np.min(x) < 0 or np.min(y) < 0 or np.max(x) >= pixels.shape[1] or np.max(y) >= pixels.shape[0]:
            return []
        colors = pixels[y, x]
        dark = (colors.max(axis=-1) < 130) & (np.ptp(colors, axis=-1) < 25)
        if future_border_pattern(dark.sum(axis=0)):
            answers.append(side)
    return answers


def main():
    raw, links = [Path(name).read_bytes() for name in ("map_terrain.json", "map_transport.json")]
    records = {tuple(r["key"]): r["properties"] for r in json.loads(raw)["hexes"]}
    linked = {tuple(row[end + "_key"]) for row in json.loads(links)["connections"]
              for end in ("source", "target")}
    groups = defaultdict(list)
    for key in campaign_cells(Path("assets/maps")):
        props = records.get(key, {})
        pending = pending_components(props)
        if (pending["details"] and not has_positive_details(props)
                and not (pending["transport"] and key in linked)
                and props.get("surface") in (None, "", "Unknown", "Land")):
            groups[key[0]].append((key, props, pending))
    QImageReader.setAllocationLimit(2048)
    candidates = []
    for board, keys in sorted(groups.items()):
        img = QImage(str(Path("assets/maps") / barbarossa_grids[board]["filename"]))
        before = len(candidates)
        for key, props, pending in keys:
            crop, _, geo = crop_hex(img, key, padding=20)
            if crop is None:
                continue
            rgb = rgb_array(crop)
            sides = future_hint(rgb, geo)
            if not sides:
                continue
            close_crop, _, close_geo = crop_hex(img, key, padding=4)
            if close_crop is None:
                continue
            hint = panel_hint(rgb_array(close_crop), close_geo)
            tags = props.get("terrain") if not pending["terrain"] else hint[0] if hint else None
            if tags and props.get("terrain") in (None, [], tags):
                candidates.append(dict(key=key, terrain=tags, surface="Land", pending=pending,
                                       segmented_side_hint=sides))
        print(board, len(candidates) - before, flush=True)
        del img
    path = ROOT / "future-border-preview.json"
    with path.open("x", encoding="utf-8") as handle:
        json.dump(dict(candidates=candidates, terrain_sha256=sha256(raw).hexdigest(),
                       transport_sha256=sha256(links).hexdigest()), handle, indent=2)


if __name__ == "__main__":
    main()
