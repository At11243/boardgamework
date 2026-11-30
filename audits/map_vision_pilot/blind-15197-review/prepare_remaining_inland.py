"""Retrieve low-ink inland artwork for visual review of pending map records."""
import json
from collections import defaultdict
from hashlib import sha256
from pathlib import Path

import numpy as np
from PySide6.QtGui import QImage, QImageReader

from audit_tools.campaign_review import campaign_cells, pending_components
from audit_tools.clean_woods import legible_number_box
from audit_tools.preview_feature_free import has_positive_details
from audit_tools.terrain import crop_hex, rgb_array
from audit_tools.verify_native_land import core_masks
from maps.campaign_grid_definitions import barbarossa_grids


ROOT = Path(__file__).parent
PAINTS = {
    "Clear": (197, 197, 162),
    "Hills": (153, 157, 111),
    "Mountain": (119, 123, 79),
    "Steppe": (206, 204, 164),
    "Desert": (219, 205, 148),
    "Sandy Desert": (253, 242, 196),
}


def panel_hint(pixels, geometry):
    body, nums = core_masks(pixels.shape, geometry["bbox"], geometry["vertices"], inset=4)
    red, green, blue = np.moveaxis(pixels.astype(int), -1, 0)
    water = (blue > green + 8) & (green > red + 8)
    rim, _ = core_masks(pixels.shape, geometry["bbox"], geometry["vertices"], inset=0)
    if (water & rim).sum() > 4 or not legible_number_box(pixels, geometry):
        return None
    land = pixels[body & ~nums]
    fractions = {name: np.all(land == color, axis=1).mean() for name, color in PAINTS.items()}
    main = max(fractions, key=fractions.get)
    if fractions[main] < .37:
        return None
    woods = (green > red + 13) & (green > blue + 13) & (green < 115)
    y, x = np.nonzero(woods & body & ~nums)
    h, w = body.shape
    quarters = np.bincount(2 * (y >= h / 2) + (x >= w / 2), minlength=4)
    tags = [main]
    if len(y) > 220 and (quarters >= 35).sum() >= 3:
        tags = ["Woods"] if main == "Clear" else [main, "Woods"]
    elif len(y) >= 25:
        return None
    if main == "Clear":
        for alternative, minimum in (("Hills", .19), ("Mountain", .15)):
            if fractions[alternative] >= minimum:
                tags = [alternative, "Woods"] if tags == ["Woods"] else [alternative]
    dark = (np.abs(red - green) < 25) & (np.abs(red - blue) < 38) & (red < 155)
    extra = (dark & body & ~nums).sum()
    return tags, int(extra)


def main():
    raw, links = [Path(name).read_bytes() for name in ("map_terrain.json", "map_transport.json")]
    properties = {tuple(r["key"]): r["properties"] for r in json.loads(raw)["hexes"]}
    linked = {tuple(row[end + "_key"]) for row in json.loads(links)["connections"]
              for end in ("source", "target")}
    seen = set()
    for path in ROOT.glob("*manifest.json"):
        for rows in json.loads(path.read_bytes()).get("sheets", {}).values():
            seen.update(tuple(row["key"]) for row in rows if "key" in row)
    groups = defaultdict(list)
    for key in campaign_cells(Path("assets/maps")):
        props = properties.get(key, {})
        pending = pending_components(props)
        if (key not in seen and pending["details"]
                and not (pending["transport"] and key in linked)
                and not has_positive_details(props)
                and props.get("surface") in (None, "", "Land", "Unknown")):
            groups[key[0]].append((key, props, pending))
    QImageReader.setAllocationLimit(2048)
    found = defaultdict(list)
    for board, keys in sorted(groups.items()):
        image = QImage(str(Path("assets/maps") / barbarossa_grids[board]["filename"]))
        for key, props, pending in keys:
            crop, _, geometry = crop_hex(image, key, padding=4)
            if crop is None:
                continue
            hint = panel_hint(rgb_array(crop), geometry)
            if hint is None:
                continue
            tags, extra = hint
            if props.get("terrain") not in (None, [], tags) or extra > 400:
                continue
            found[tuple(tags)].append(dict(key=key, terrain=tags, surface="Land",
                                          pending=pending, neutral_ink_pixels=extra))
        print(board, "scanned", len(keys), flush=True)
        del image
    candidates = []
    for tags, rows in sorted(found.items()):
        chosen = sorted(rows, key=lambda r: (r["neutral_ink_pixels"], r["key"]))[:144]
        candidates.extend(sorted(chosen, key=lambda r: r["key"]))
        print("/".join(tags), len(rows), len(chosen), flush=True)
    path = ROOT / "remaining-inland-preview.json"
    with path.open("x", encoding="utf-8") as handle:
        json.dump(dict(candidates=candidates, terrain_sha256=sha256(raw).hexdigest(),
                       transport_sha256=sha256(links).hexdigest()), handle, indent=2)


if __name__ == "__main__":
    main()
