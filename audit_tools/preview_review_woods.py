"""Freeze strict woodland candidates without writing campaign verification."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

from PySide6.QtGui import QImage, QImageReader

from audit_tools.campaign_review import campaign_cells, pending_components
from audit_tools.clean_woods import clean_woods_pixels
from audit_tools.terrain import crop_hex, rgb_array
from maps.campaign_grid_definitions import barbarossa_grids


def main():
    output = Path("audits/map_vision_pilot/cnn-resumed-20261127/woods-preview.json")
    raw, links = Path("map_terrain.json").read_bytes(), Path("map_transport.json").read_bytes()
    saved = {tuple(r["key"]): r["properties"] for r in json.loads(raw)["hexes"]}
    groups = defaultdict(list)
    for key in campaign_cells(Path("assets/maps")):
        props = saved.get(key, {})
        missing = tuple(n for n, v in pending_components(props).items() if v)
        if missing == ("terrain", "details") and props.get("review_status") == "Suggested":
            groups[key[0]].append(key)
    QImageReader.setAllocationLimit(2048)
    accepted, counts = [], {}
    for board, keys in groups.items():
        image = QImage(str(Path("assets/maps") / barbarossa_grids[board]["filename"]))
        stats = Counter(considered=len(keys))
        for key in keys:
            crop, _, geometry = crop_hex(image, key, padding=3)
            if crop is None:
                stats["clipped"] += 1
            elif clean_woods_pixels(rgb_array(crop), geometry):
                accepted.append(list(key))
                stats["strict_candidates"] += 1
            else:
                stats["deferred"] += 1
        counts[board] = dict(stats)
        print(board, dict(stats), flush=True)
        del image
    result = {"mode": "preview_only", "terrain_sha256": sha256(raw).hexdigest(),
              "transport_sha256": sha256(links).hexdigest(), "boards": counts, "candidates": accepted}
    output.write_text(json.dumps(result, indent=2))
    print("Strict feature-free woodland candidates", len(accepted), flush=True)


if __name__ == "__main__":
    main()
