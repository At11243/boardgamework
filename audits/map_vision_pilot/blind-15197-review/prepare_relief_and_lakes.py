"""Retrieve additional distinctive relief and enclosed lake artwork."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from PySide6.QtGui import QImage, QImageReader

from prepare_remaining_inland import ROOT
from audit_tools.campaign_review import campaign_cells, pending_components
from audit_tools.clean_woods import legible_number_box
from audit_tools.preview_feature_free import has_positive_details
from audit_tools.terrain import crop_hex, rgb_array
from audit_tools.terrain_water_evidence import water_evidence
from audit_tools.verify_native_land import core_masks
from maps.artwork_symbols import blue_ink
from maps.campaign_grid_definitions import barbarossa_grids


def terrain_hint(image, geometry):
    arguments = image.shape, geometry["bbox"], geometry["vertices"]
    inner, digits = core_masks(*arguments, inset=5)
    rgb = image[inner & ~digits]
    if not len(rgb):
        return None
    def paint(c):
        return np.all(rgb == c, axis=1).mean()
    core = image[image.shape[0] // 2 - 8:image.shape[0] // 2 + 9,
                 image.shape[1] // 2 - 8:image.shape[1] // 2 + 9]
    if paint((183, 173, 129)) >= .40 and np.all(core == (183, 173, 129), axis=2).mean() > .40:
        tags = ["Desert Hills"]
    else:
        tags = []
        if paint((153, 157, 111)) > .40:
            tags.append("Hills")
        if paint((119, 123, 79)) > .42:
            tags = ["Mountain"]
        if paint((206, 204, 164)) >= .46 and paint((128, 140, 105)) > .003:
            tags.append("Steppe")
    if paint((2, 79, 3)) + paint((27, 79, 22)) >= .045:
        tags.append("Woods")
    if paint((113, 119, 51)) >= .012 and paint((195, 195, 160)) >= .013:
        tags.append("Swamp")
    blue = blue_ink(image)
    if (blue & inner).sum() >= 45:
        if water_evidence(image, geometry) != "lake dots":
            return None
        tags.append("Lakes")
    if "Lakes" not in tags and "Desert Hills" not in tags:
        return None
    if not legible_number_box(image, geometry):
        return None
    rgb = rgb.astype(int)
    neutral = ((np.ptp(rgb, axis=1) < 31) & (rgb.max(axis=1) < 144)).sum()
    return tags, int(neutral)


def main():
    raw, transport = [Path(p).read_bytes() for p in ("map_terrain.json", "map_transport.json")]
    records = {tuple(r["key"]): r["properties"] for r in json.loads(raw)["hexes"]}
    occupied = {tuple(c[f"{end}_key"]) for c in json.loads(transport)["connections"]
                for end in ("source", "target")}
    seen = set()
    for name in ("lakes-coherent-manifest.json", "relief-plain-manifest.json", "ranked-visual-next-manifest.json"):
        manifest = json.loads((ROOT / name).read_bytes())
        seen.update(tuple(panel["key"]) for rows in manifest["sheets"].values() for panel in rows)
    groups = defaultdict(list)
    for key in campaign_cells(Path("assets/maps")):
        props = records.get(key, {})
        pending = pending_components(props)
        if (key not in seen and pending["details"] and not has_positive_details(props)
                and not (pending["transport"] and key in occupied)
                and props.get("surface") in (None, "", "Unknown", "Land")):
            groups[key[0]].append((key, props, pending))
    QImageReader.setAllocationLimit(2048)
    choices = defaultdict(list)
    for board, keys in sorted(groups.items()):
        img = QImage(str(Path("assets/maps") / barbarossa_grids[board]["filename"]))
        counts = Counter()
        for key, props, pending in keys:
            crop, _, geometry = crop_hex(img, key, padding=4)
            if crop is None:
                continue
            hint = terrain_hint(rgb_array(crop), geometry)
            if hint is None:
                continue
            tags, neutral = hint
            if (props.get("terrain") and set(props["terrain"]) != set(tags)) or neutral > 1100:
                continue
            tags = props.get("terrain") or tags
            counts[tuple(tags)] += 1
            choices[tuple(tags)].append(dict(key=key, terrain=tags, surface="Land",
                                           pending=pending, retrieval_ink=neutral))
        print(board, dict(counts), flush=True)
        del img
    chosen = []
    for label, rows in sorted(choices.items()):
        subset = sorted(rows, key=lambda r: (r["retrieval_ink"], r["key"]))[:96]
        chosen.extend(sorted(subset, key=lambda r: r["key"]))
        print(label, len(rows), len(subset), flush=True)
    with (ROOT / "additional-relief-lakes-preview.json").open("x", encoding="utf-8") as stream:
        json.dump(dict(candidates=chosen, terrain_sha256=sha256(raw).hexdigest(),
                       transport_sha256=sha256(transport).hexdigest()), stream, indent=2)


if __name__ == "__main__":
    main()
