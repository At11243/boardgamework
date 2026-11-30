"""Fit a color-aware crossing CNN using explicitly reviewed pilot negatives."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from PySide6.QtGui import QImage, QImageReader

from audit_tools.map_vision_pilot import edge_sample
from audit_tools.model_agreement import load_cnn
from audit_tools.review_training import merge_labels
from audit_tools.train_review_crossing import ROOT, pixel_signature, scores, select_training, threshold
from audit_tools.transport_cnn import fit, forward, palette_crossing_grid
from maps.campaign_grid_definitions import barbarossa_grids


def main():
    path = ROOT / "palette-crossing.npz"
    if path.exists():
        raise ValueError("Checkpoint exists; preserve the experiment.")
    expanded = json.loads((ROOT / "expanded_labels.json").read_bytes())
    pilot = json.loads((ROOT / "pilot_transport_labels.json").read_bytes())
    rows, conflicts = merge_labels([("expanded", expanded), ("visual_pilot", pilot)])
    if conflicts:
        raise ValueError("Pilot labels conflict with existing truth.")
    # Preserve the prior source lists for deterministic selection/capping of
    # reviewed water/woodland additions; pilot labels remain explicitly distinct.
    previous = {(tuple(r["key"]), r["side"]): r for r in expanded["labels"]}
    for row in rows:
        p = previous.get((tuple(row["key"]), row["side"]))
        if p and row["sources"] == ["expanded"]:
            row["sources"] = p["sources"]
    selected = select_training(rows)
    chosen_ids = {(tuple(r["key"]), r["side"]) for r in selected}
    rows = [r for r in rows if r["role"] != "training" or (tuple(r["key"]), r["side"]) in chosen_ids]
    groups = defaultdict(list)
    for row in rows:
        groups[row["key"][0]].append(row)
    QImageReader.setAllocationLimit(2048)
    examples = []
    for board, members in groups.items():
        image = QImage(str(Path("assets/maps") / barbarossa_grids[board]["filename"]))
        for row in members:
            pixels = edge_sample(image, row["key"], row["side"])
            if pixels is not None:
                examples.append((row, pixels, pixel_signature(pixels)))
        del image
    roles = defaultdict(set)
    for row, _, digest in examples:
        roles[digest].add(row["role"])
    examples = [e for e in examples if len(roles[e[2]]) == 1]
    training, holdout = [], []
    for row, pixels, _ in examples:
        views = [palette_crossing_grid(p) for p in (pixels, pixels[:, ::-1])]
        if row["role"] == "training":
            training.extend((v, int(row["label"] == "Crossing")) for v in views)
        else:
            holdout.append((row, views))
    print("Palette crossing training views", len(training), "heldout", len(holdout), flush=True)
    weights = fit(training, 30, balanced=True, peak_pooling=True, learning_rate=.004, gradient_clip=.5)
    np.savez_compressed(path, kernel=weights[0], bias=weights[1], head=weights[2], intercept=weights[3],
                        classes=("No crossing", "Crossing"), contrast=False, input_mode="palette-crossing-v1",
                        training_boards=sorted({r["key"][0] for r, _, _ in examples if r["role"] == "training"}))
    predictions = []
    reference = load_cnn(ROOT / "expanded.npz", average_reflections=True,
                         expected_classes={"No crossing", "Crossing"})
    pixel_lookup = {(tuple(r["key"]), r["side"]): p for r, p, _ in examples}
    for row, views in holdout:
        logits = np.mean([forward(v, weights)[0] for v in views], axis=0)
        predicted = int(logits.argmax())
        old, old_margin = reference(pixel_lookup[tuple(row["key"]), row["side"]])
        predictions.append({"key": row["key"], "side": row["side"], "role": row["role"],
                            "actual": row["label"], "prediction": ("No crossing", "Crossing")[predicted],
                            "margin": float(abs(logits[1] - logits[0])), "reference": old,
                            "reference_margin": old_margin})
    cutoff = threshold([r for r in predictions if r["role"] == "calibration"])
    ref_cutoff = json.loads((ROOT / "crossing_comparison.json").read_bytes())["models"]["expanded"]["empty_margin_cutoff"]
    report = {"input_mode": "palette-crossing-v1", "parameters": sum(w.size for w in weights),
              "training_views": len(training), "epochs": 30, "cutoff": cutoff,
              "training_boards": sorted({r["key"][0] for r, _, _ in examples if r["role"] == "training"}),
              "calibration": scores([r for r in predictions if r["role"] == "calibration"], cutoff),
              "evaluation": scores([r for r in predictions if r["role"] == "evaluation"], cutoff),
              "reference_evaluation_same_rows": scores([{**r, "prediction": r["reference"], "margin": r["reference_margin"]}
                                                       for r in predictions if r["role"] == "evaluation"], ref_cutoff),
              "scope": "Crossing presence on curated board-held-out development data; pilot labels explicitly visual. No detail/border classification claim.",
              "predictions": predictions, "checkpoint_sha256": sha256(path.read_bytes()).hexdigest()}
    (ROOT / "palette-crossing.json").write_text(json.dumps(report, indent=2))
    print(json.dumps({k: v for k, v in report.items() if k != "predictions"}, indent=2), flush=True)


if __name__ == "__main__":
    main()
