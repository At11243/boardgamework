"""Compare frozen crossing CNNs with/without the resumed visual-review labels.

Map 9 selects exploratory margins. Maps 8 and 11 are used only for the final
board-held-out development comparison. This experiment never writes mapping.
"""
from collections import Counter, defaultdict
import argparse
from hashlib import sha256
import json
from pathlib import Path
import time

import numpy as np
from PySide6.QtGui import QImage, QImageReader

from audit_tools.map_vision_pilot import edge_sample
from audit_tools.review_training import edge_id, validate_training_rows
from audit_tools.transport_cnn import fit, forward, patch_grid
from maps.campaign_grid_definitions import barbarossa_grids

ROOT = Path("audits/map_vision_pilot/cnn-resumed-20261127")


def stable_order(row):
    return sha256(json.dumps([row["key"], row["side"]]).encode()).hexdigest()


def select_training(rows):
    old, additions = [], defaultdict(list)
    for row in rows:
        if row["role"] != "training":
            continue
        reviewed_source = (row.get("provenance") or {}).get("plan_version") in (
            "native_artwork_visual_20261127", "cnn_screened_visual_20261127", "native_completion_visual_20261127",
            "native_context_visual_20261127")
        if row.get("sources") == ["review_20261127"] or reviewed_source:
            additions[row["key"][0], row.get("context", "Unknown"), row.get("terrain_context", "")].append(row)
        else:
            old.append(row)
    return old + [r for group in additions.values() for r in sorted(group, key=stable_order)[:64]]


def pixel_signature(pixels):
    return min(sha256(view.tobytes()).hexdigest() for view in
               (pixels, pixels[::-1], pixels[:, ::-1], pixels[::-1, ::-1]))


def threshold(rows):
    calls = [r for r in rows if r["prediction"] == "No crossing"]
    last_error = max((r["margin"] for r in calls if r["actual"] != "No crossing"), default=0.)
    cutoff = max(.5, last_error + 1e-5)
    accepted = [r for r in calls if r["margin"] >= cutoff]
    return cutoff if len(accepted) >= 20 else None


def scores(rows, cutoff):
    confusion = Counter(f'{r["actual"]} -> {r["prediction"]}' for r in rows)
    accepted = [r for r in rows if cutoff is not None and
                r["prediction"] == "No crossing" and r["margin"] >= cutoff]
    return {"n": len(rows), "confusion": dict(confusion), "accepted_empty_correct":
            sum(r["actual"] == "No crossing" for r in accepted),
            "accepted_empty_wrong": sum(r["actual"] != "No crossing" for r in accepted),
            "deferred": len(rows) - len(accepted)}


def main():
    global ROOT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT, help="Fresh experiment directory containing exported label files.")
    parser.add_argument("--skip-wide", action="store_true", help="Compare only the original native 5x5 architecture.")
    args = parser.parse_args()
    ROOT = args.root
    if any((ROOT / (name + ".npz")).exists() for name in ("baseline", "expanded", "expanded-wide")):
        raise ValueError("Frozen checkpoints already exist; use a fresh experiment directory.")
    started = time.monotonic()
    baseline = json.loads((ROOT / "baseline_labels.json").read_bytes())["labels"]
    expanded = json.loads((ROOT / "expanded_labels.json").read_bytes())["labels"]
    validate_training_rows(baseline)
    validate_training_rows(expanded)
    baseline_ids = {edge_id(r["key"], r["side"]) for r in baseline if r["role"] == "training"}
    selected = select_training(expanded)
    selected_ids = {edge_id(r["key"], r["side"]) for r in selected}
    rows = [r for r in expanded if r["role"] != "training" or edge_id(r["key"], r["side"]) in selected_ids]
    by_board = defaultdict(list)
    for row in rows:
        by_board[row["key"][0]].append(row)
    examples, unreadable = [], []
    QImageReader.setAllocationLimit(2048)
    for board, board_rows in sorted(by_board.items()):
        image = QImage(str(Path("assets/maps") / barbarossa_grids[board]["filename"]))
        if image.isNull():
            raise ValueError(f"Missing source artwork: {board}")
        for row in board_rows:
            pixels = edge_sample(image, row["key"], row["side"])
            if pixels is None:
                unreadable.append(row)
            else:
                examples.append({"row": row, "pixels": pixels, "pixel_hash": pixel_signature(pixels)})
        del image
    # Quarantine exact/reflect-equivalent crops across split roles. Shared edges
    # were already deduplicated geometrically before this additional guard.
    roles = defaultdict(set)
    for e in examples:
        roles[e["pixel_hash"]].add(e["row"]["role"])
    duplicate_hashes = {h for h, split in roles.items() if len(split) > 1}
    removed = [e["row"] for e in examples if e["pixel_hash"] in duplicate_hashes]
    examples = [e for e in examples if e["pixel_hash"] not in duplicate_hashes]
    reports = {}
    variants = [("baseline", 5, False), ("expanded", 5, True)]
    if not args.skip_wide:
        variants.append(("expanded-wide", 9, True))
    for name, kernel, use_new in variants:
        training, holdout = [], []
        for e in examples:
            row, pixels = e["row"], e["pixels"]
            if row["role"] == "training":
                if not use_new and edge_id(row["key"], row["side"]) not in baseline_ids:
                    continue
                label = int(row["label"] == "Crossing")
                training.extend((patch_grid(p, contrast=True, kernel_size=kernel), label)
                                for p in (pixels, pixels[:, ::-1]))
            else:
                holdout.append((row, [patch_grid(p, contrast=True, kernel_size=kernel)
                                      for p in (pixels, pixels[:, ::-1])]))
        print(name, "training views", len(training), "holdout", len(holdout), flush=True)
        weights = fit(training, 25, balanced=True, negative_weight=1., peak_pooling=True,
                      learning_rate=.006, gradient_clip=.5)
        predictions = []
        for row, views in holdout:
            logits = np.mean([forward(v, weights)[0] for v in views], axis=0)
            prediction = int(logits.argmax())
            predictions.append({"key": row["key"], "side": row["side"], "role": row["role"],
                                "actual": row["label"], "prediction": ("No crossing", "Crossing")[prediction],
                                "margin": float(abs(logits[1] - logits[0]))})
        cal = [r for r in predictions if r["role"] == "calibration"]
        cutoff = threshold(cal)
        np.savez_compressed(ROOT / (name + ".npz"), kernel=weights[0], bias=weights[1], head=weights[2],
                            intercept=weights[3], classes=("No crossing", "Crossing"), contrast=True,
                            training_boards=sorted({e["row"]["key"][0] for e in examples if e["row"]["role"] == "training"}),
                            average_opposite=False)
        reports[name] = {"kernel_size": kernel, "parameters": sum(w.size for w in weights),
                         "training_views": len(training), "epochs": 25, "empty_margin_cutoff": cutoff,
                         "calibration": scores(cal, cutoff), "predictions": predictions}
        print(name, "calibration", reports[name]["calibration"], flush=True)
    # Selection uses calibration only. Evaluation cannot select a variant/cutoff.
    chosen = max(reports, key=lambda n: (reports[n]["calibration"]["accepted_empty_correct"],
                                        -reports[n]["calibration"]["accepted_empty_wrong"], n == "baseline"))
    for name, report in reports.items():
        report["evaluation"] = scores([r for r in report["predictions"] if r["role"] == "evaluation"],
                                      report["empty_margin_cutoff"])
        report["evaluation_by_board"] = {b: scores([r for r in report["predictions"] if r["key"][0] == b],
                                                   report["empty_margin_cutoff"]) for b in ("Map 8", "Map 11")}
    output = {"selected_using_calibration_only": chosen, "models": reports,
              "quarantined_cross_split_pixel_duplicates": removed, "unreadable_edges": unreadable,
              "seconds": round(time.monotonic() - started, 1),
              "scope": "Crossing presence only; curated board-held-out development set. No subtype, details, or whole-hex automatic verification claim.",
              "training_files": {p.name: sha256(p.read_bytes()).hexdigest() for p in
                                 (ROOT / "baseline_labels.json", ROOT / "expanded_labels.json")}}
    (ROOT / "crossing_comparison.json").write_text(json.dumps(output, indent=2))
    print(json.dumps({"selected": chosen, "models": {n: {k: v for k, v in r.items() if k != "predictions"}
                                                      for n, r in reports.items()}}, indent=2), flush=True)


if __name__ == "__main__":
    main()
