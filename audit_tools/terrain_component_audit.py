"""Measure texture and lake symbols independently and together on held-out boards."""
import argparse
from collections import Counter
from itertools import groupby
import json
from pathlib import Path

import numpy as np
from PySide6.QtGui import QImage, QImageReader

from audit_tools.evaluate_overlay_training import read_rows
from audit_tools.map_vision_pilot import fit_centroids, fit_crossing_neighbors, lake_shape_features, predict
from audit_tools.terrain import crop_hex
from audit_tools.terrain_symbols import symbol_features
from maps.campaign_grid_definitions import barbarossa_grids


CLASSES = {"texture": ("Clear", "Steppe"), "terrain": ("No lakes", "Lakes")}
HOLDOUTS = ("Map 9", "Map 11")


def inset_texture_mask(mask):
    """Remove edge ink without changing the mask used to look for lakes."""
    padded = np.pad(mask, 6)
    h, w = mask.shape
    return (mask & padded[:h, 6:6+w] & padded[12:12+h, 6:6+w]
            & padded[6:6+h, :w] & padded[6:6+h, 12:12+w])


def features_by_hex(keys):
    QImageReader.setAllocationLimit(2048)
    for board, group in groupby(sorted(keys), key=lambda key: key[0]):
        image = QImage(str(Path("assets/maps") / barbarossa_grids[board]["filename"]))
        if image.isNull():
            raise ValueError(f"Unable to read {board}")
        for key in group:
            crop, mask, _ = crop_hex(image, key)
            if crop is None or not mask.any():
                continue
            yield key, {"texture": symbol_features(crop, mask)[0],
                        "inset_texture": symbol_features(crop, inset_texture_mask(mask))[0],
                        "terrain": lake_shape_features(crop, mask)[3:5]}
        del image


def evaluate(existing, new):
    labels = {}
    new_ids = set()
    for row in [*existing, *new]:
        kind, label = row["kind"], row["label"]
        if label not in CLASSES.get(kind, ()):
            continue
        identity = (tuple(row["key"]), kind)
        if identity in labels and labels[identity] != label:
            raise ValueError(f"Conflicting visual labels for {identity}")
        labels[identity] = label
    for row in new:
        new_ids.add((tuple(row["key"]), row["kind"]))
    by_key = dict(features_by_hex({key for key, _ in labels}))
    rows = [{"key": key, "kind": kind, "label": label, "features": by_key[key][kind]}
            for (key, kind), label in sorted(labels.items()) if key in by_key]
    records = []
    for board in HOLDOUTS:
        models = {}
        for kind, classes in CLASSES.items():
            train = [row for row in rows if row["kind"] == kind and row["key"][0] != board]
            before = [row for row in train if (row["key"], kind) not in new_ids]
            get_label = lambda row: row["label"]
            models[kind] = {
                "baseline": fit_centroids(before, classes, get_label),
                "augmented": fit_centroids(train, classes, get_label),
                "neighbors": fit_crossing_neighbors(train, classes, get_label, slice(None)),
            }
            if kind == "texture":
                inset_train = [{**row, "features": by_key[row["key"]]["inset_texture"]} for row in train]
                models[kind]["inset"] = fit_centroids(inset_train, classes, get_label)
            else:
                models[kind]["inset"] = models[kind]["augmented"]
        for row in rows:
            key, kind, label = row["key"], row["kind"], row["label"]
            if key[0] == board and (key, kind) in new_ids:
                records.append({"key": key, "kind": kind, "label": label, **{
                    name: predict(model, by_key[key]["inset_texture"]
                                  if name == "inset" and kind == "texture" else row["features"])[0]
                    for name, model in models[kind].items()
                }})
    return records


def summarize(records):
    per_board = {}
    for board in HOLDOUTS:
        rows = [row for row in records if row["key"][0] == board]
        summary = {}
        for kind, classes in CLASSES.items():
            summary[kind] = {name: {label: dict(Counter(row[name] for row in rows
                                                       if row["kind"] == kind and row["label"] == label))
                                    for label in classes}
                             for name in ("baseline", "augmented", "neighbors", "inset")}
        paired = {}
        for row in rows:
            paired.setdefault(row["key"], []).append(row)
        pairs = [pair for pair in paired.values() if len(pair) == len(CLASSES)]
        summary["paired_components"] = {
            "count": len(pairs),
            "steppe_with_lakes": sum({row["label"] for row in pair} == {"Steppe", "Lakes"} for pair in pairs),
            **{name: sum(all(row[name] == row["label"] for row in pair) for pair in pairs)
               for name in ("baseline", "augmented", "neighbors", "inset")},
        }
        per_board[board] = summary
    return per_board


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--labels", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    records = evaluate(read_rows(), json.loads(args.labels.read_bytes())["labels"])
    summary = summarize(records)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump({"summary": summary, "predictions": records}, stream, indent=2)
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
