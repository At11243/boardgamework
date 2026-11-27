"""Compare artwork-aware training on Map 8 with a separate Map 11 margin check."""
import argparse
from collections import Counter
from hashlib import sha256
from itertools import groupby
import json
from pathlib import Path

import numpy as np
from PySide6.QtGui import QImage, QImageReader

from audit_tools.map_vision_pilot import (
    edge_sample, fit_centroids, fit_crossing_neighbors, lake_shape_features, predict,
    transport_features, water_dominated_edge,
)
from audit_tools.terrain import crop_hex, rgb_array
from audit_tools.terrain_symbols import symbol_features
from audit_tools.transport_cnn import (
    aligned_crossing_patch_grids, crossing_patch_grids, fit, forward, forward_crossing, patch_grid,
    reflection_mean,
)
from maps.campaign_grid_definitions import barbarossa_grids


PILOT = Path("audits/map_vision_pilot")
EVALUATION = "Map 8"
CALIBRATION = "Map 11"
BASE_FILES = (
    "visual_labels", "map12_training_labels", "agreement_training_labels",
    "cnn_map5_challenge_labels", "lake_training_batch", "overlay_hard_negatives",
    "map11_visual_labels",
)
TEXTURE_FILES = (
    "20261109/terrain", "20261112/terrain_targeted", "20261112/terrain_fresh_map12",
    "20261112/terrain_pipeline_map8",
)
CLASSES = {
    "transport": ("No crossing", "Crossing"),
    "terrain": ("No lakes", "Lakes"),
    "texture": ("Clear", "Steppe"),
}


def read_rows():
    rows = [row for name in BASE_FILES for row in
            json.loads((PILOT / f"{name}.json").read_bytes())["labels"]]
    for folder in TEXTURE_FILES:
        answers = json.loads((Path("audits") / folder / "human_labels.json").read_bytes())
        rows.extend({"kind": "texture", "key": row["key"], "label": row["label"]}
                    for row in answers.values() if row.get("status") == "confirmed"
                    and row["label"] in CLASSES["texture"])
    added = [row for name in ("overlay_visual_batch", "texture_native_batch")
             for row in json.loads((PILOT / f"{name}.json").read_bytes())["labels"]]
    unique = {}
    for row in [*rows, *({**row, "overlay_batch": True} for row in added)]:
        key = (row["kind"], tuple(row["key"]), row.get("side"))
        previous = unique.get(key)
        if previous and previous["label"] != row["label"]:
            raise ValueError(f"Conflicting labels for {key}")
        unique.setdefault(key, row)
    return sorted(unique.values(), key=lambda row: row["key"])


def load_examples(rows, kernel_size, layout, average_opposite):
    def make_patches(pixels):
        if layout in ("aligned", "matched"):
            return aligned_crossing_patch_grids(pixels, contrast=True)
        if layout == "multiscale":
            return crossing_patch_grids(pixels, contrast=True)
        return patch_grid(pixels, contrast=True, kernel_size=kernel_size)

    QImageReader.setAllocationLimit(2048)
    for board, entries in groupby(rows, key=lambda row: row["key"][0]):
        image = QImage(str(Path("assets/maps") / barbarossa_grids[board]["filename"]))
        if image.isNull():
            raise ValueError(f"Cannot load {board}")
        for row in entries:
            kind, key, label = row["kind"], row["key"], row["label"]
            if kind == "transport":
                pixels = edge_sample(image, key, row["side"])
                if pixels is None:
                    raise ValueError(f"Missing edge crop for {row}")
                features = transport_features(pixels)
                target = "No crossing" if label == "No crossing" else "Crossing"
            else:
                if label not in CLASSES[kind]:
                    continue
                crop, mask, _ = crop_hex(image, key)
                if crop is None or not mask.any():
                    raise ValueError(f"Missing interior crop for {row}")
                pixels = rgb_array(crop)
                pixels[~mask] = np.median(pixels[mask], axis=0)
                features = (lake_shape_features(crop, mask)[3:5] if kind == "terrain"
                            else symbol_features(crop, mask)[0])
                target = label
            water = kind == "transport" and water_dominated_edge(pixels)
            orientations = (pixels, pixels[:, ::-1])
            if average_opposite and board in (EVALUATION, CALIBRATION):
                orientations += (pixels[::-1], pixels[::-1, ::-1])
            yield {**row, "target": target, "features": features, "water_edge": water}, tuple(
                make_patches(view) for view in orientations
            )


def metrics(rows, column):
    return {label: dict(Counter(row[column] for row in rows if row["label"] == label))
            for label in sorted({row["label"] for row in rows})}


def margin_cutoffs(rows, classes):
    """Choose on development labels only. A class with no cutoff is deferred."""
    cutoffs = {}
    for label in classes:
        for cutoff in (0, .25, .5, 1., 2., 4.):
            passing = [row for row in rows if row["baseline"] == row["augmented"] == label
                       and row["margin"] >= cutoff]
            if len(passing) >= 3 and all(row["target"] == label for row in passing):
                cutoffs[label] = cutoff
                break
    return cutoffs


def compare(kind, examples, output, layout, filters, average_opposite):
    multiscale = layout != "single"
    matched = layout == "matched"
    classes = CLASSES[kind]
    training = [item for item in examples if item[0]["key"][0] not in (EVALUATION, CALIBRATION)]
    original = [item for item in training if not item[0].get("overlay_batch")]
    trainer = fit_crossing_neighbors if kind == "transport" else fit_centroids
    baseline = trainer([row for row, _ in original], classes, lambda row: row["target"],
                       slice(-18, None) if kind == "transport" else slice(None))
    if kind == "transport":
        (output / "crossing_baseline.json").write_text(json.dumps(baseline, indent=2) + "\n", encoding="utf-8")
    weights = {}
    for name, source in (("original", original), ("augmented", training)):
        samples = [(patches, classes.index(row["target"])) for row, pair in source for patches in pair]
        weights[name] = fit(samples, 35, balanced=True, negative_weight=1.5 if kind == "transport" else 1.,
                            peak_pooling=kind != "transport", multiscale=multiscale, filters=filters,
                            matched=matched)
    fields = ("kernel", "bias", "head", "intercept")
    if multiscale:
        fields = ("kernel", "bias", "context_kernel", "context_bias", "head", "intercept")
    np.savez_compressed(output / f"{kind}.npz",
                        **dict(zip(fields, weights["augmented"])),
                        classes=classes, contrast=True, local_contrast=False,
                        layout=layout, average_opposite=average_opposite,
                        training_boards=sorted({row["key"][0] for row, _ in training}))
    predictions = []
    def logits_for(patches, model):
        return (forward_crossing(patches, model, matched=matched) if multiscale else forward(patches, model))[0]

    for row, patches in examples:
        if row["key"][0] not in (EVALUATION, CALIBRATION):
            continue
        result = {k: v for k, v in row.items() if k != "features"}
        result["baseline"] = predict(baseline, row["features"])[0]
        for name, model in weights.items():
            logits = reflection_mean([logits_for(orientation, model) for orientation in patches])
            result[name] = classes[int(logits.argmax())]
            if name == "augmented":
                result["margin"] = float(abs(logits[1] - logits[0]))
        predictions.append(result)
    calibration = [row for row in predictions if row["key"][0] == CALIBRATION
                   and not row.get("coastal_holdout") and not row.get("challenge_holdout")]
    cutoffs = margin_cutoffs(calibration, classes)
    evaluation = [row for row in predictions if row["key"][0] == EVALUATION and not row.get("challenge_holdout")]
    coastal = [row for row in predictions if row.get("coastal_holdout")]
    challenge = [row for row in predictions if row.get("challenge_holdout")]
    for row in [*evaluation, *coastal, *challenge]:
        label = row["augmented"]
        row["gate"] = (label if row["baseline"] == label and label in cutoffs
                       and row["margin"] >= cutoffs[label] else "Deferred")
        row["water_gate"] = ("Deferred" if row["gate"] == "Crossing" and row["water_edge"] else row["gate"])
    columns = ("baseline", "original", "augmented", "gate", "water_gate")
    return {
        "parameters": sum(weight.size for weight in weights["augmented"]),
        "training_original": dict(Counter(row["target"] for row, _ in original)),
        "training_augmented": dict(Counter(row["target"] for row, _ in training)),
        "calibration_count": len(calibration),
        "agreement_margin_cutoffs": cutoffs,
        "holdout": {model: metrics(evaluation, model) for model in columns},
        "new_holdout": {model: metrics([row for row in evaluation if row.get("overlay_batch")], model)
                        for model in columns},
        "coastal_holdout": {model: metrics(coastal, model) for model in columns},
        "challenge_holdout": {model: metrics(challenge, model) for model in columns},
        "predictions": predictions,
    }


def add_transport_labels(rows, path, boards, flag):
    extra = json.loads(path.read_bytes())["labels"]
    keys = {(tuple(row["key"]), row.get("side")) for row in extra}
    existing = {(tuple(row["key"]), row.get("side")) for row in rows}
    if len(keys) != len(extra) or keys & existing or any(
        row["kind"] != "transport" or row["key"][0] not in boards
        or row.get("side") not in range(6)
        or row["label"] not in ("No crossing", "Crossing", "Road/track", "Rail") for row in extra
    ):
        raise ValueError(f"{path} must contain new, unique transport edges on {', '.join(boards)}.")
    rows.extend({**row, flag: True} for row in extra)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--task", choices=CLASSES)
    architecture = parser.add_mutually_exclusive_group()
    architecture.add_argument("--kernel-size", type=int, choices=(5, 9), default=5)
    architecture.add_argument("--multiscale", action="store_true")
    architecture.add_argument("--aligned", action="store_true")
    architecture.add_argument("--matched", action="store_true")
    parser.add_argument("--filters", type=int, choices=(8, 16), default=8)
    parser.add_argument("--coastal-labels", type=Path)
    parser.add_argument("--challenge-labels", type=Path)
    parser.add_argument("--training-labels", type=Path, action="append", default=[])
    parser.add_argument("--average-opposite", action="store_true",
                        help="Average both approaches at inference on transport edges.")
    parser.add_argument("--pilot-models", type=Path,
                        help="Copy the lake and type models into a review bundle with the fitted crossing baseline.")
    args = parser.parse_args()
    layout = next((name for name in ("multiscale", "aligned", "matched") if getattr(args, name)), "single")
    if layout != "single" and args.task != "transport":
        parser.error(f"--{layout} needs --task transport")
    if args.average_opposite and args.task != "transport":
        parser.error("--average-opposite needs --task transport")
    if args.pilot_models is not None and args.task != "transport":
        parser.error("--pilot-models needs --task transport")
    pilot = json.loads(args.pilot_models.read_bytes()) if args.pilot_models is not None else None
    if pilot is not None and pilot.get("version") != 1:
        parser.error("--pilot-models needs a version 1 models.json")
    args.output.mkdir(parents=True, exist_ok=False)
    examples = {kind: [] for kind in ([args.task] if args.task else CLASSES)}
    rows = read_rows()
    training_boards = sorted(set(barbarossa_grids) - {EVALUATION, CALIBRATION})
    for path in args.training_labels:
        add_transport_labels(rows, path, training_boards, "overlay_batch")
    if args.coastal_labels is not None:
        add_transport_labels(rows, args.coastal_labels, (CALIBRATION,), "coastal_holdout")
    if args.challenge_labels is not None:
        add_transport_labels(rows, args.challenge_labels, (EVALUATION, CALIBRATION), "challenge_holdout")
    rows.sort(key=lambda row: row["key"])
    for row, patches in load_examples([row for row in rows if row["kind"] in examples],
                                      args.kernel_size, layout, args.average_opposite):
        examples[row["kind"]].append((row, patches))
    report = {}
    for kind, entries in examples.items():
        result = compare(kind, entries, args.output, layout, args.filters, args.average_opposite)
        result["layout"] = layout
        result["kernel_sizes"] = [5, 9] if layout != "single" else [args.kernel_size]
        result["filters_per_branch"] = args.filters
        result["average_opposite"] = args.average_opposite
        report[kind] = result
        (args.output / f"{kind}_metrics.json").write_text(
            json.dumps(result, indent=2) + "\n", encoding="utf-8",
        )
    if pilot is not None:
        pilot["crossing"] = json.loads((args.output / "crossing_baseline.json").read_bytes())
        pilot["crossing_cnn"] = {
            "sha256": sha256((args.output / "transport.npz").read_bytes()).hexdigest(),
            "cutoffs": report["transport"]["agreement_margin_cutoffs"],
        }
        (args.output / "models.json").write_text(json.dumps(pilot, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({kind: {k: v for k, v in result.items() if k != "predictions"}
                      for kind, result in report.items()}, indent=2))


if __name__ == "__main__":
    main()
