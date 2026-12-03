"""Freeze feature-free native terrain candidates for a CNN-assisted visual pilot."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from PySide6.QtGui import QImage, QImageReader

from audit_tools.campaign_review import campaign_cells, pending_components
from audit_tools.clean_woods import clean_steppe_pixels, feature_free_pixels, legible_number_box
from audit_tools.terrain import crop_hex, rgb_array
from audit_tools.verify_plain_land import PAINT, uniform_land
from maps.campaign_grid_definitions import barbarossa_grids

ROOT = Path("audits/map_vision_pilot/cnn-resumed-20261127")


def has_positive_details(props):
    if props.get("details_review_deferred_reason"):
        return True
    for field in ("settlement", "port"):
        values = props.get(field) or {}
        if values.get("type") not in (None, "None", "Unknown", ""):
            return True
        if any(v not in (None, "None", "Unknown", "Absent", "", [], {})
               for name, v in values.items() if name != "type"):
            return True
    if any(props.get(f) == "Present" for f in
           ("port_fortification", "rocky_coast", "reefs", "restricted_waters", "navigation_hazard")):
        return True
    absent = (None, "None", "Unknown", "Absent", "Level", "", [], {})
    return any(v not in absent for side in props.get("hexsides", {}).values() for v in side.values())


def clean_water_pixels(pixels, geometry):
    # Blue fill and blue overprint do not identify a transport crossing.
    # Black/grey feature ink away from digits and thin grid still defers.
    red, green, blue = np.moveaxis(pixels.astype(float), -1, 0)
    native_blue = (blue > green + 15) & (green > red + 15) & (red < 130) & (blue < 230)
    # Substitute blue shades only in a working copy. Source artwork is intact.
    working = pixels.copy()
    working[native_blue] = (0, 111, 152)
    return feature_free_pixels(working, geometry, np.array((0, 111, 152), float), (), 3)


def main():
    raw, links = Path("map_terrain.json").read_bytes(), Path("map_transport.json").read_bytes()
    saved = {tuple(r["key"]): r["properties"] for r in json.loads(raw)["hexes"]}
    linked = {tuple(r[e + "_key"]) for r in json.loads(links)["connections"] for e in ("source", "target")}
    groups = defaultdict(list)
    for key in campaign_cells(Path("assets/maps")):
        props = saved.get(key, {})
        missing = pending_components(props)
        if (missing["terrain"] or not any(missing.values()) or has_positive_details(props)
                or props.get("review_status") not in (None, "Unknown", "Suggested", "Verified")
                or props.get("transport_review_status") not in (None, "Unknown", "Verified")):
            continue
        if missing["transport"] and key in linked:
            continue
        tags = props.get("terrain")
        if tags == ["Steppe"] or tags in (["Clear"], ["Desert"], ["Sandy Desert"], ["Lake/Sea"]):
            if tags == ["Lake/Sea"] and missing["details"]:
                continue
            groups[key[0]].append(key)
    accepted, boards = [], {}
    QImageReader.setAllocationLimit(2048)
    for board, keys in groups.items():
        image = QImage(str(Path("assets/maps") / barbarossa_grids[board]["filename"]))
        counts = Counter(considered=len(keys))
        for key in keys:
            props = saved[key]
            crop, _, geometry = crop_hex(image, key, padding=3)
            if crop is None:
                counts["clipped"] += 1
                continue
            pixels = rgb_array(crop)
            if not legible_number_box(pixels, geometry):
                counts["numbering requires review"] += 1
                continue
            tag = props["terrain"][0]
            if tag == "Steppe":
                passed = clean_steppe_pixels(pixels, geometry)
            elif tag == "Lake/Sea":
                passed = props.get("surface") == "Water" and clean_water_pixels(pixels, geometry)
            else:
                paint = next(np.array(c, float) for c, name in PAINT.items() if name == tag)
                passed = uniform_land(image, key) == tag and feature_free_pixels(pixels, geometry, paint, (), 3)
            if passed:
                accepted.append({"key": list(key), "terrain": tag, "pending": pending_components(props)})
                counts[tag] += 1
        boards[board] = dict(counts)
        print(board, dict(counts), flush=True)
        del image
    result = {"mode": "preview_only", "terrain_sha256": sha256(raw).hexdigest(),
              "transport_sha256": sha256(links).hexdigest(), "boards": boards, "candidates": accepted}
    (ROOT / "feature-free-preview.json").write_text(json.dumps(result, indent=2))
    print("Feature-free candidates", len(accepted), flush=True)


if __name__ == "__main__":
    main()
