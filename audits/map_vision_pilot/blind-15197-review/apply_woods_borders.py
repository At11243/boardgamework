"""Preview and save directly inspected woodland border details."""
import argparse
from collections import defaultdict
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from PySide6.QtGui import QImage

from apply_sample_transport import ROOT, atomic, editor_neighbor, encoded
from audit_tools.auto_verify_water import save_mapping_with_backup
from audit_tools.campaign_review import campaign_cells, pending_components
from audit_tools.complete_hex_pass import counts
from audit_tools.preview_feature_free import has_positive_details
from audit_tools.review_training import edge_id
from audit_tools.terrain import region_for, rgb_array
from maps.hex_model import hex_center, hex_vertices
from maps.mapping_fields import validate_extra_fields


SOURCE = "native_woods_border_20261127"
INTERNAL = "Internal Border"
INTERNATIONAL = "International Border"
REVIEWED = {
    "single-woods-01.png": {
        5: "01", 6: "234", 9: "015", 10: "34", 12: "045",
        26: "123", 27: "045", 29: "5", 31: "45", 32: "45", 33: "12",
        35: "012", 39: "01", 40: "045", 41: "05", 42: "01",
        45: "05", 46: "01", 47: "34", 48: "01",
    },
    "single-woods-02.png": {
        1: "0", 2: "234", 3: "05", 4: "234", 5: "23", 6: "23", 8: "0",
        9: "14", 10: "012", 11: "12", 12: "4", 14: "05", 16: "12",
    },
}


def field_value(props, side):
    return props.get("hexsides", {}).get(str(side), {}).get("border")


def border_profiles(pixels, key, panel, *, segmented=False):
    grid = region_for(key)["grid"]
    center = np.array(hex_center(grid, *key[2:]))
    vertices = np.array(hex_vertices(grid, *center)) - center
    column, row = (panel - 1) % 8, (panel - 1) // 8
    origin = np.array((column * 170 + 85, row * 205 + 88))
    profiles = []
    along = np.linspace(.08, .92, 51) if segmented else np.linspace(.15, .85, 31)
    for a, b in zip(vertices, np.roll(vertices, -1, axis=0)):
        delta = b - a
        perpendicular = np.array((-delta[1], delta[0])) / np.linalg.norm(delta)
        samples = origin + a + along[None, :, None] * delta
        samples = samples + np.arange(-18, 19)[:, None, None] * perpendicular
        x, y = np.rint(samples).astype(int).transpose(2, 0, 1)
        colors = pixels[y, x]
        dark = (colors.max(axis=-1) < 130) & (np.ptp(colors, axis=-1) < 25)
        profiles.append(dark.sum(axis=0))
    return profiles


def border_widths(pixels, key, panel):
    return [int(np.median(profile)) for profile in border_profiles(pixels, key, panel)]


def future_border_pattern(profile):
    marks = np.flatnonzero(np.diff(np.r_[False, profile >= 10, False]))
    lengths = marks[1::2] - marks[::2]
    return bool(np.count_nonzero((lengths >= 6) & (lengths <= 15)) >= 2
                and .22 <= (profile >= 10).mean() <= .72)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--seams", action="store_true")
    args = parser.parse_args()
    terrain, transport = Path("map_terrain.json"), Path("map_transport.json")
    raw, links = terrain.read_bytes(), transport.read_bytes()
    old = json.loads(raw)
    records = {tuple(r["key"]): r["properties"] for r in old["hexes"]}
    manifest = json.loads((ROOT / "new-single-manifest.json").read_bytes())
    playable = set(campaign_cells(Path("assets/maps")))
    endpoints = defaultdict(list)
    for key in sorted(playable):
        for side in range(6):
            endpoints[edge_id(key, side)].append((key, side))
    targets = {}
    selected = ({"single-woods-01.png": {45: "05"}, "single-woods-02.png": {10: "012", 11: "12"}}
                if args.seams else REVIEWED)
    for sheet, panels in selected.items():
        pixels = rgb_array(QImage(str(ROOT / sheet)))
        for number, marked in panels.items():
            row = manifest["sheets"][sheet][number - 1]
            key = tuple(row["key"])
            assert row["panel"] == number and key in playable and not row["clipped"]
            assert pending_components(records[key]) == dict(terrain=False, details=True, transport=False)
            source = manifest["source_artwork"][key[0]]
            assert sha256(Path(source["file"]).read_bytes()).hexdigest() == source["sha256"]
            border = INTERNATIONAL if sheet.endswith("02.png") and number == 10 else INTERNAL
            targets[key] = dict(sheet=sheet, panel=number,
                                sheet_sha256=sha256((ROOT / sheet).read_bytes()).hexdigest(),
                                borders={int(side): border for side in marked},
                                side_widths=border_widths(pixels, key, number))

    accepted, deferred = {}, []
    for key, target in targets.items():
        reasons, paired = [], []
        props = records[key]
        copy = deepcopy(props)
        existing_reason = copy.pop("details_review_deferred_reason", None)
        if existing_reason and not existing_reason.startswith("Printed border or boundary outline"):
            reasons.append(f"Existing deferral requires adjudication: {existing_reason}")
        for side, fields in copy.get("hexsides", {}).items():
            if int(side) in target["borders"] and fields.get("border") == target["borders"][int(side)]:
                fields["border"] = "Unknown"
        if has_positive_details(copy):
            reasons.append("Existing positive detail needs separate reconciliation.")
        for side, width in enumerate(target["side_widths"]):
            label = target["borders"].get(side)
            if (label == INTERNAL and not 6 <= width <= 10
                    or label == INTERNATIONAL and not 11 <= width <= 16
                    or label is None and width >= 6):
                reasons.append(f"Side {side}: ink-width check flags the artwork interpretation.")
        for side, label in target["borders"].items():
            others = [p for p in endpoints[edge_id(key, side)] if p != (key, side)]
            if not others and args.seams:
                opposite = editor_neighbor(key, side)
                if opposite is not None and opposite[0] in playable:
                    others = [opposite]
            if len(others) != 1:
                reasons.append(f"Side {side}: no unique playable paired endpoint.")
                continue
            other, reverse = others[0]
            if other in targets and targets[other]["borders"].get(reverse) != label:
                reasons.append(f"Side {side}: paired target's artwork interpretation differs.")
            for endpoint, index in ((key, side), (other, reverse)):
                values = records.get(endpoint, {})
                previous = field_value(values, index)
                if previous not in (None, "None", "Unknown", label):
                    reasons.append(f"Side {side}: protected saved border {previous!r} differs.")
                if previous != label and values.get("review_status") == "Verified":
                    reasons.append(f"Side {side}: saved verified endpoint omits this border.")
            paired.append(dict(side=side, label=label, neighbor_key=other, neighbor_side=reverse))
        if reasons:
            deferred.append(dict(key=key, **target, reasons=reasons))
        else:
            accepted[key] = {**target, "paired": paired}

    updated = deepcopy(old)
    index = {tuple(r["key"]): r["properties"] for r in updated["hexes"]}
    touched = set()
    for key, target in accepted.items():
        current = index[key]
        current.update(review_status="Verified", details_verification_source=SOURCE)
        current.pop("details_review_deferred_reason", None)
        for edge in target["paired"]:
            for endpoint, side in ((key, edge["side"]), (edge["neighbor_key"], edge["neighbor_side"])):
                if endpoint not in index:
                    index[endpoint] = {}
                    updated["hexes"].append(dict(key=list(endpoint), properties=index[endpoint]))
                index[endpoint].setdefault("hexsides", {}).setdefault(str(side), {})["border"] = edge["label"]
                touched.add(endpoint)
    edits = []
    for key in sorted(touched):
        before, after = records.get(key, {}), index[key]
        validate_extra_fields(after)
        new = key not in records
        scope = "Reviewed target" if key in accepted else "Paired border endpoint only"
        edits.append(dict(key=key, before=before, after=after, new_record=new, scope=scope))
    before, after = counts(old, playable), counts(updated, playable)
    assert after["fully_verified"] - before["fully_verified"] == len(accepted)
    name = "woods-border-seams-i" if args.seams else "woods-borders-d"
    backup = Path(f"mapping_backups/before-blind-15197-{name}-20261127.zip")
    batch = Path(f"map_batches/campaign-review-20261127-blind-15197-{name}.json")
    preview = ROOT / ("woods-border-seams-preview.json" if args.seams else "woods-borders-preview.json")
    report = dict(source=SOURCE, legend="UICFB PDF page 4", manifest=str(ROOT / "new-single-manifest.json"),
                  before=before, after=after, backup=str(backup), deferred=deferred, edits=edits,
                  approvals=[dict(key=k, **v) for k, v in accepted.items()],
                  terrain_sha256=sha256(raw).hexdigest(), transport_sha256=sha256(links).hexdigest())
    if args.apply:
        assert accepted and not batch.exists() and preview.read_bytes() == encoded(report)
        save_mapping_with_backup(updated, terrain, transport, backup, raw, links)
        assert json.loads(terrain.read_bytes()) == updated and transport.read_bytes() == links
        with ZipFile(backup) as archive:
            assert archive.testzip() is None and archive.read(terrain.name) == raw
            assert archive.read(transport.name) == links
        atomic(batch, encoded(report))
    else:
        atomic(preview, encoded(report))
    print(json.dumps(dict(approvals=len(accepted), after=after, deferred=deferred), indent=2))


if __name__ == "__main__":
    main()
