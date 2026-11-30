"""Measure the effect of reviewed-context terrain labels on the palette CNN.

Terrain values in the last pass were inherited from an already verified terrain
component. That provenance stays explicit; they are not new terrain transcriptions.
Neither training run edits mapping or promotes a verification status.
"""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile

from audit_tools.terrain_cnn import (CALIBRATION, EVALUATION, corpus, load_crops,
                                     terrain_target, train)


def main():
    root = Path("audits/map_vision_pilot")
    output = root / "cnn-resumed-20261127/terrain"
    output.mkdir(parents=True, exist_ok=True)
    if any(output.glob("*/palette.npz")):
        raise ValueError("Completed experiment exists; use a new output directory.")
    plan = json.loads((root / "verification-20261127/plan.json").read_bytes())
    raw = Path("map_terrain.json").read_bytes()
    with ZipFile("mapping_backups/before-verification-20261127-resumed.zip") as archive:
        before = json.loads(archive.read("map_terrain.json"))
    reviewed = [root / "cnn_terrain_review_20261126.json", root / "cnn_terrain_fresh_20261126.json",
                root / "cnn-woods-20261126/visually-reviewed-inland-woods.json"]
    original = {r[0]: r for r in corpus(Path("map_terrain.json"), reviewed, mapping_data=before)}
    expanded = dict(original)
    labels = []
    for row in plan["rows"]:
        props = row["before"]
        if props.get("surface") != "Land" or props.get("terrain_review_status") != "Verified":
            continue
        key = tuple(row["key"])
        label = terrain_target(props["terrain"])
        if key in original and original[key][1] != label:
            raise ValueError(f"Terrain review conflicts with existing visual truth: {key}")
        labels.append({"key": list(key), "label": label, "terrain": props["terrain"],
                       "terrain_source": props.get("terrain_component_verification_source"),
                       "sheet": row["sheet"], "panel": row["panel"],
                       "provenance": "Inherited verified terrain component; newly visually checked detail/transport context."})
        expanded[key] = (key, label, "inherited_terrain_reviewed_context")
    # Use precisely the same held-out set in both runs. No held-out board trains.
    heldout = {k: r for k, r in expanded.items() if k[0] in EVALUATION | CALIBRATION}
    baseline_rows = {**original, **heldout}
    all_crops = {r[0]: r for r in load_crops(sorted(expanded.values()))}
    (output / "label_provenance.json").write_text(json.dumps({"labels": labels,
        "baseline_keys": [list(k) for k in sorted(baseline_rows)],
        "expanded_keys": [list(k) for k in sorted(expanded)],
        "mapping_sha256": sha256(raw).hexdigest(),
        "unreadable_crops": [list(k) for k in sorted(expanded) if k not in all_crops],
        "scope": "Eight existing terrain classes. Other includes combinations such as Woods+Lakes; no new class inferred."}, indent=2))
    for name, selected in (("baseline", baseline_rows), ("expanded", expanded)):
        folder = output / name
        folder.mkdir(exist_ok=True)
        crops = [all_crops[k] for k in sorted(selected) if k in all_crops]
        print(name, "training label sources", dict(Counter(r[2] for r in crops if r[0][0] not in EVALUATION | CALIBRATION)), flush=True)
        train(crops, folder, 15, "palette")
    assert Path("map_terrain.json").read_bytes() == raw


if __name__ == "__main__":
    main()
