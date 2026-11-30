"""Score two-model agreement on visually adjudicated artwork."""
import argparse
from collections import Counter
from itertools import groupby
import json
from pathlib import Path

import numpy as np
from PySide6.QtGui import QImage, QImageReader

from audit_tools.map_vision_pilot import (
    crop_hex, edge_sample, lake_shape_features, predict, rgb_array, transport_features, water_dominated_edge,
)
from audit_tools.transport_cnn import (
    aligned_crossing_patch_grids, crossing_patch_grids, forward, forward_crossing, kernel_width, patch_grid,
    reflection_mean,
    palette_crossing_grid,
    context_patch_grid,
)
from maps.campaign_grid_definitions import barbarossa_grids


def agreement_counts(rows):
    counts = Counter(total=0, agreed_correct=0, agreed_wrong=0, disagreed=0)
    for actual, first, second in rows:
        counts["total"] += 1
        if first != second:
            counts["disagreed"] += 1
        else:
            counts["agreed_correct" if first == actual else "agreed_wrong"] += 1
    return dict(counts)


def agreement_by_class(rows):
    grouped = {}
    for row in rows:
        grouped.setdefault(row[0], []).append(row)
    return {label: agreement_counts(group) for label, group in sorted(grouped.items())}


def margin_review_counts(rows, threshold):
    """Count accepted agreements and deferred rows at an exploratory logit margin."""
    counts = Counter(accepted_correct=0, accepted_wrong=0, deferred=0)
    for row in rows:
        if row.get("water_deferred") or row["baseline"] != row["cnn"] or row["cnn_margin"] < threshold:
            counts["deferred"] += 1
        else:
            counts["accepted_correct" if row["cnn"] == row["actual"] else "accepted_wrong"] += 1
    return dict(counts)


def load_cnn(path, evaluation_boards=(), average_reflections=False, expected_classes=None, *, expected_sampling=None):
    with np.load(path, allow_pickle=False) as model:
        if "training_boards" in model and set(model["training_boards"]).intersection(evaluation_boards):
            raise ValueError(f"{path} used an evaluation board for training.")
        multiscale = "context_kernel" in model
        layout = str(model["layout"]) if "layout" in model else "multiscale" if multiscale else "single"
        fields = ("kernel", "bias", "context_kernel", "context_bias") if multiscale else ("kernel", "bias")
        weights = [model[name] for name in (*fields, "head", "intercept")]
        classes = model["classes"].tolist()
        contrast = bool(model["contrast"])
        local_contrast = bool(model["local_contrast"]) if "local_contrast" in model else False
        average_opposite = bool(model["average_opposite"]) if "average_opposite" in model else False
        input_mode = str(model["input_mode"]) if "input_mode" in model else "rgb"
        sampling = (int(model['sampling_depth']), int(model['sampling_endpoint_margin'])) if 'sampling_depth' in model else (24, 3)
    if expected_classes is not None and set(classes) != expected_classes:
        raise ValueError(f"{path} predicts {classes}, expected {sorted(expected_classes)}.")

    if input_mode not in ("rgb", "palette-crossing-v1", "edge-context-v1"):
        raise ValueError(f"Unsupported CNN input mode: {input_mode}")
    if (sampling != (24, 3) and expected_sampling != sampling) or (expected_sampling is not None and expected_sampling != sampling):
        raise ValueError(f"Checkpoint requires explicit sampling acknowledgement {sampling}.")
    if input_mode == 'edge-context-v1' and (multiscale or weights[0].shape[0] != 75 or sampling != (36, -8)):
        raise ValueError('Edge context checkpoint requires one native 5x5 branch and sampling (36, -8).')
    if input_mode == "palette-crossing-v1" and (multiscale or weights[0].shape[0] != 250):
        raise ValueError("Palette crossing checkpoint must have one 250-input native patch branch.")
    size = kernel_width(weights) if input_mode == "rgb" else 5
    make_grids = aligned_crossing_patch_grids if layout in ("aligned", "matched") else crossing_patch_grids

    def score(pixels):
        if input_mode == 'edge-context-v1':
            if pixels.ndim != 3 or pixels.shape[0] != 73 or pixels.shape[2] != 3:
                raise ValueError('Context checkpoint requires a 73-row RGB strip from its declared sampler.')
            return forward(context_patch_grid(pixels, contrast), weights)[0]
        if input_mode == "palette-crossing-v1":
            return forward(palette_crossing_grid(pixels), weights)[0]
        if multiscale:
            return forward_crossing(make_grids(pixels, contrast, local_contrast), weights,
                                    matched=layout == "matched")[0]
        return forward(patch_grid(pixels, contrast, local_contrast, size), weights)[0]

    def classify(pixels):
        if average_reflections or average_opposite:
            orientations = (pixels, pixels[:, ::-1])
            if average_opposite:
                orientations += (pixels[::-1], pixels[::-1, ::-1])
            logits = reflection_mean([score(view) for view in orientations])
        else:
            logits = score(pixels)
        best = int(logits.argmax())
        runner_up = np.delete(logits, best).max()
        return classes[best], float(logits[best] - runner_up)

    return classify


def run(labels_path, baseline_path, lakes_path, crossing_path, type_path, *, average_reflections=False):
    rows = json.loads(labels_path.read_text(encoding="utf-8"))["labels"]
    valid_labels = {"terrain": {"Lakes", "No lakes"},
                    "transport": {"Crossing", "No crossing", "Road/track", "Rail"}}
    unique = {(row["kind"], tuple(row["key"]), row.get("side")) for row in rows}
    if not rows or len(unique) != len(rows) or any(
        row.get("label") not in valid_labels.get(row["kind"], set()) for row in rows
    ):
        raise ValueError("Use unique, visually adjudicated lake or transport labels.")
    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    boards = {row["key"][0] for row in rows}
    for task in ("lakes", "crossing", "transport_type"):
        overlap = boards.intersection(baseline[task]["training_boards"])
        if overlap:
            raise ValueError(f"The baseline {task} used these evaluation boards: {sorted(overlap)}")
    cnn_lakes = load_cnn(lakes_path, boards, average_reflections, {"Lakes", "No lakes"})
    cnn_crossing = load_cnn(crossing_path, boards, average_reflections, {"Crossing", "No crossing"})
    cnn_type = load_cnn(type_path, boards, average_reflections, {"Road/track", "Rail"})
    QImageReader.setAllocationLimit(2048)
    results = {"lakes": [], "crossing": [], "crossing_and_type": []}
    details = []

    def record(row, task, actual, first, second, margin, water_deferred=False):
        results[task].append((actual, first, second))
        details.append({**row, "task": task, "actual": actual, "baseline": first, "cnn": second,
                        "cnn_margin": margin, "water_deferred": water_deferred})

    for board, board_rows in groupby(sorted(rows, key=lambda row: row["key"][0]), key=lambda row: row["key"][0]):
        image = QImage(str(Path("assets/maps") / barbarossa_grids[board]["filename"]))
        if image.isNull():
            raise ValueError(f"Cannot read artwork for {board}.")
        for row in board_rows:
            key, label = row["key"], row["label"]
            if row["kind"] == "terrain":
                crop, mask, _ = crop_hex(image, key)
                if crop is None or not mask.any():
                    raise ValueError(f"Reviewed terrain crop is unavailable: {key}")
                pixels = rgb_array(crop)
                pixels[~mask] = np.median(pixels[mask], axis=0)
                first, _ = predict(baseline["lakes"], lake_shape_features(crop, mask))
                second, margin = cnn_lakes(pixels)
                record(row, "lakes", label, first, second, margin)
            else:
                pixels = edge_sample(image, key, row["side"])
                if pixels is None:
                    raise ValueError(f"Reviewed edge crop is unavailable: {key}, side {row['side']}")
                vector = transport_features(pixels)
                first, _ = predict(baseline["crossing"], vector)
                second, margin = cnn_crossing(pixels)
                actual = "No crossing" if label == "No crossing" else "Crossing"
                water_deferred = water_dominated_edge(pixels) and first == second == "Crossing"
                record(row, "crossing", actual, first, second, margin, water_deferred)
                if label in {"No crossing", "Road/track", "Rail"}:
                    first_type = predict(baseline["transport_type"], vector)[0] if first == "Crossing" else first
                    second_type, type_margin = cnn_type(pixels) if second == "Crossing" else (second, margin)
                    record(row, "crossing_and_type", label, first_type, second_type, min(margin, type_margin),
                           water_deferred)
        del image
    by_task = {task: [row for row in details if row["task"] == task] for task in results}
    return {"boards": sorted(boards), "average_reflections": average_reflections,
            "labels": str(labels_path),
            "models": {"baseline": str(baseline_path), "lakes": str(lakes_path),
                       "crossing": str(crossing_path), "type": str(type_path)},
            "summary": {key: agreement_counts(value) for key, value in results.items()},
            "by_class": {key: agreement_by_class(value) for key, value in results.items()},
            "margin_review": {task: {str(threshold): margin_review_counts(group, threshold)
                                     for threshold in (0, .25, .5, 1)} for task, group in by_task.items()},
            "wrong_agreement_hexes": {task: len({tuple(row["key"]) for row in group
                                                   if row["baseline"] == row["cnn"] != row["actual"]})
                                      for task, group in by_task.items()},
            "details": details}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("labels", "baseline", "lakes", "crossing", "type", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--average-reflections", action="store_true")
    args = parser.parse_args()
    report = run(args.labels, args.baseline, args.lakes, args.crossing, args.type,
                 average_reflections=args.average_reflections)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2)
    print(json.dumps(report["summary"], indent=2))
