"""CNN/native-paint agreement on blank, unreviewed ground records (preview only)."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from PySide6.QtGui import QImage, QImageReader

from audit_tools.campaign_review import campaign_cells
from audit_tools.clean_woods import feature_free_pixels
from audit_tools.preview_feature_free import ROOT, has_positive_details
from audit_tools.terrain import crop_hex, rgb_array
from audit_tools.terrain_cnn import FIELDS, image_patches, score_views
from audit_tools.verify_plain_land import PAINT, uniform_land
from maps.campaign_grid_definitions import barbarossa_grids


def main():
    raw, links = Path("map_terrain.json").read_bytes(), Path("map_transport.json").read_bytes()
    records = {tuple(r["key"]): r["properties"] for r in json.loads(raw)["hexes"]}
    linked = {tuple(e[end + "_key"]) for e in json.loads(links)["connections"] for end in ("source", "target")}
    groups = defaultdict(list)
    for key in campaign_cells(Path("assets/maps")):
        props = records.get(key, {})
        if (props.get("terrain") in (None, []) and props.get("surface") in (None, "", "Unknown")
                and props.get("review_status") in (None, "Unknown")
                and props.get("transport_review_status") in (None, "Unknown")
                and not has_positive_details(props) and key not in linked):
            groups[key[0]].append(key)
    model = ROOT / "terrain/expanded/palette.npz"
    with np.load(model, allow_pickle=False) as checkpoint:
        weights = [checkpoint[f] for f in FIELDS]
    cutoffs = json.loads((model.with_suffix(".json")).read_bytes())["cutoffs"]
    QImageReader.setAllocationLimit(2048)
    accepted, boards = [], {}
    for board, keys in groups.items():
        image = QImage(str(Path("assets/maps") / barbarossa_grids[board]["filename"]))
        counts = Counter(considered=len(keys))
        for key in keys:
            label = uniform_land(image, key)
            # Clear currently has no calibrated acceptance cutoff. Do not
            # invent one or let uniform native paint silently override it.
            if label not in cutoffs:
                continue
            crop, _, geometry = crop_hex(image, key, padding=3)
            if crop is None:
                continue
            pixels = rgb_array(crop)
            paint = next(np.array(c, float) for c, name in PAINT.items() if name == label)
            if not feature_free_pixels(pixels, geometry, paint, (), 3):
                continue
            crop, mask, _ = crop_hex(image, key)
            pixels = rgb_array(crop)
            views = (image_patches(pixels, mask, "palette"),
                     image_patches(pixels[:, ::-1], mask[:, ::-1], "palette"))
            predicted, margin = score_views(views, weights)
            if predicted == label and margin >= cutoffs[label]:
                accepted.append({"key": list(key), "terrain": label, "cnn_margin": margin,
                                 "pending": {"terrain": True, "details": True, "transport": True}})
                counts[label] += 1
            else:
                counts["CNN deferred"] += 1
        boards[board] = dict(counts)
        print(board, dict(counts), flush=True)
        del image
    result = {"mode": "preview_only", "terrain_sha256": sha256(raw).hexdigest(),
              "transport_sha256": sha256(links).hexdigest(), "model": str(model),
              "model_sha256": sha256(model.read_bytes()).hexdigest(), "cutoffs": cutoffs,
              "boards": boards, "candidates": accepted}
    (ROOT / "new-ground-preview.json").write_text(json.dumps(result, indent=2))
    print("New-ground agreement candidates", len(accepted), flush=True)


if __name__ == "__main__":
    main()
