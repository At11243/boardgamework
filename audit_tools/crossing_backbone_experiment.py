"""Compare the retained crossing CNN with a frozen DINO vision encoder."""

import argparse
from collections import Counter, defaultdict
from hashlib import file_digest
import json
from pathlib import Path
from time import perf_counter

import numpy as np

from audit_tools.model_agreement import load_cnn
from audit_tools.review_training import EVALUATION, validate_training_rows
from audit_tools.train_context_crossing import REFERENCE, matched_workload, source_examples
from audit_tools.train_review_crossing import pixel_signature, scores, stable_order, threshold
from maps.campaign_grid_definitions import barbarossa_grids


CORPUS = Path("audits/map_vision_pilot/target14197")
LABELS = CORPUS / "merged-transport-labels.json"
CLASSES = ("No crossing", "Crossing")


def checksum(path):
    with path.open("rb") as source:
        return file_digest(source, "sha256").hexdigest()


def coarse_signature(pixels):
    """Screen similarly colored and arranged crops across split roles."""
    rows = np.linspace(0, pixels.shape[0], 9, dtype=int)
    columns = np.linspace(0, pixels.shape[1], 9, dtype=int)
    sums = np.add.reduceat(np.add.reduceat(pixels, rows[:-1], axis=0), columns[:-1], axis=1)
    cells = sums / (np.diff(rows)[:, None, None] * np.diff(columns)[None, :, None])
    quantized = np.rint(cells / 12).astype(np.uint8)
    return pixel_signature(quantized)


def freeze_examples(rows):
    examples, unreadable = source_examples(rows)
    roles = defaultdict(set)
    for example in examples:
        signatures = tuple(
            (view, screen.__name__, screen(example[view]))
            for view in ("narrow", "context")
            for screen in (pixel_signature, coarse_signature)
        )
        example["signatures"] = signatures
        for signature in signatures:
            roles[signature].add(example["row"]["role"])
    kept, quarantined = [], []
    for example in examples:
        conflicts = [signature[1] for signature in example["signatures"] if len(roles[signature]) > 1]
        if conflicts:
            quarantined.append({"row": example["row"], "screens": sorted(set(conflicts))})
        else:
            kept.append(example)
    return kept, unreadable, quarantined


def row_summary(row, prediction, margin):
    return {**{field: row[field] for field in ("key", "side", "role")},
            "actual": row["label"], "prediction": prediction, "margin": float(margin)}


def cnn_predictions(examples):
    classify = load_cnn(REFERENCE, evaluation_boards=tuple(sorted(EVALUATION)),
                        average_reflections=True, expected_classes=set(CLASSES))
    return [row_summary(e["row"], *classify(e["narrow"])) for e in examples if e["row"]["role"] != "training"]


def encode_views(examples, model_dir, device, batch_size, view):
    import torch
    from PIL import Image
    from transformers import AutoModel

    if device == "cuda" and not torch.cuda.is_available():
        raise RuntimeError("CUDA is unavailable in this PyTorch environment. Use --device cpu for a smoke test.")
    if device == "cpu":
        torch.set_num_threads(min(4, torch.get_num_threads()))
    model = AutoModel.from_pretrained(model_dir, local_files_only=True, use_safetensors=True).eval().to(device)
    if model.config.model_type not in {"dinov2", "dinov2_with_registers", "dinov3_vit"}:
        raise ValueError(f"Unsupported vision encoder: {model.config.model_type}")
    size = 224
    patch_count = size // int(model.config.patch_size)
    mean = torch.tensor([0.485, 0.456, 0.406], device=device).view(1, 3, 1, 1)
    std = torch.tensor([0.229, 0.224, 0.225], device=device).view(1, 3, 1, 1)
    features = []
    with torch.inference_mode():
        for start in range(0, len(examples), batch_size):
            images = []
            for example in examples[start:start + batch_size]:
                strip = example[view]
                height, width = strip.shape[:2]
                extent = max(height, width)
                dy, dx = extent - height, extent - width
                square = np.pad(strip, ((dy // 2, dy - dy // 2),
                                        (dx // 2, dx - dx // 2), (0, 0)), mode="edge")
                # Reflection matches the reference CNN's treatment of edge direction.
                resized = np.asarray(Image.fromarray(square).resize((size, size), Image.Resampling.BILINEAR))
                images.extend((resized, resized[:, ::-1]))
            pixels = torch.from_numpy(np.stack(images)).permute(0, 3, 1, 2).to(device).float() / 255
            tokens = model(pixel_values=(pixels - mean) / std).last_hidden_state
            # Patches are last for both encoders, regardless of prefix register count.
            patches = tokens[:, -(patch_count ** 2):].reshape(len(pixels), patch_count, patch_count, -1)
            center = patch_count // 2
            corridor = patches[:, center - 1:center + 2].mean(dim=(1, 2))
            emb = torch.cat((tokens[:, 0], corridor), dim=1)
            features.append(emb.reshape(-1, 2, emb.shape[-1]).mean(dim=1).cpu().numpy())
            completed = min(start + batch_size, len(examples))
            if (start // batch_size + 1) % 100 == 0 or completed == len(examples):
                print(f"Encoded {completed:,} / {len(examples):,} edges", flush=True)
    return np.concatenate(features)


def fit_probe(examples, features):
    roles = np.array([e["row"]["role"] for e in examples])
    truth = np.array([CLASSES.index(e["row"]["label"]) for e in examples])
    training = roles == "training"
    counts = np.bincount(truth[training], minlength=2)
    if not np.all(counts):
        raise ValueError("The training split must include both crossing classes.")
    mean = features[training].mean(axis=0, dtype=np.float64)
    scale = np.maximum(features[training].std(axis=0, dtype=np.float64), 1e-6)
    design = np.column_stack((np.ones(len(features)), (features - mean) / scale))
    weights = np.sqrt(training.sum() / (2 * counts[truth[training]]))
    basis = design[training] * weights[:, None]
    regularizer = np.eye(design.shape[1])
    regularizer[0, 0] = 0
    coefficient = np.linalg.solve(basis.T @ basis + regularizer, basis.T @ (weights * (2 * truth[training] - 1)))
    margins = design @ coefficient
    if not np.isfinite(margins).all():
        raise ValueError("The frozen features or fitted probe generated nonfinite scores.")
    predictions = [row_summary(e["row"], CLASSES[int(margin >= 0)], abs(margin))
                   for e, margin in zip(examples, margins) if e["row"]["role"] != "training"]
    return predictions, {"mean": mean, "scale": scale, "coefficient": coefficient}


def summarize(predictions):
    calibration = [row for row in predictions if row["role"] == "calibration"]
    evaluation = [row for row in predictions if row["role"] == "evaluation"]
    cutoff = threshold(calibration)
    return {"cutoff": cutoff, "calibration": scores(calibration, cutoff),
            "evaluation": scores(evaluation, cutoff),
            "evaluation_by_board": {
                board: scores([r for r in evaluation if r["key"][0] == board], cutoff)
                for board in sorted(EVALUATION)
            }, "predictions": evaluation}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="New experiment directory")
    parser.add_argument("--model-dir", type=Path, help="Local DINOv2 or DINOv3 Transformers snapshot")
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
    parser.add_argument("--encoder-view", choices=("context", "narrow"), default="context")
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--smoke-per-class", type=int, help="Use at most this many edges per role and class")
    args = parser.parse_args()
    if args.batch_size < 1 or (args.smoke_per_class is not None and args.smoke_per_class < 1):
        parser.error("Batch and smoke sizes must be positive.")
    if args.model_dir and (not args.model_dir.is_dir() or not list(args.model_dir.glob("*.safetensors"))):
        parser.error("--model-dir needs a local snapshot with safetensors weights.")
    args.output.mkdir(parents=True, exist_ok=False)
    started = perf_counter()
    rows = json.loads(LABELS.read_bytes())["labels"]
    validate_training_rows(rows)
    source_hashes = {}
    expected_hashes = json.loads((CORPUS / "training-label-report.json").read_bytes())["source_artwork_hashes"]
    for board in sorted({row["key"][0] for row in rows}):
        image = Path("assets/maps") / barbarossa_grids[board]["filename"]
        digest = checksum(image)
        if digest != expected_hashes[str(image).replace("/", "\\")]:
            raise ValueError(f"Source artwork differs from the reviewed label corpus: {image}")
        source_hashes[image.as_posix()] = digest
    if args.smoke_per_class is not None:
        buckets = defaultdict(list)
        for row in rows:
            buckets[row["role"], row["label"]].append(row)
        rows = [row for bucket in buckets.values() for row in sorted(bucket, key=stable_order)[:args.smoke_per_class]]
    examples, unreadable, quarantined = freeze_examples(rows)
    role_counts = {role: dict(Counter(e["row"]["label"] for e in examples if e["row"]["role"] == role))
                   for role in ("training", "calibration", "evaluation")}
    if any(set(counts) != set(CLASSES) for counts in role_counts.values()):
        raise ValueError(f"Every split needs both classes after crop screening: {role_counts}")
    manifest = {
        "labels_sha256": checksum(LABELS), "source_artwork_sha256": source_hashes,
        "smoke_per_class": args.smoke_per_class, "counts": role_counts,
        "rows": [e["row"] for e in examples], "unreadable": unreadable, "quarantined": quarantined,
    }
    (args.output / "dataset.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Prepared paired edges: {role_counts}. Excluded {len(unreadable)} unreadable and "
          f"{len(quarantined)} cross-split crop matches.", flush=True)
    baseline_started = perf_counter()
    models = {"reference": summarize(cnn_predictions(examples))}
    timings = {"reference_seconds": perf_counter() - baseline_started}
    provenance = {"reference_checkpoint_sha256": checksum(REFERENCE)}
    if args.model_dir:
        encoder_started = perf_counter()
        embeddings = encode_views(examples, args.model_dir, args.device, args.batch_size, args.encoder_view)
        predictions, fitted = fit_probe(examples, embeddings)
        models["dino"] = summarize(predictions)
        timings["encoder_and_probe_seconds"] = perf_counter() - encoder_started
        provenance["vision_snapshot_sha256"] = {
            p.name: checksum(p) for p in sorted(args.model_dir.iterdir())
            if p.is_file() and p.suffix in {".json", ".safetensors"}
        }
        probe = args.output / "probe.npz"
        np.savez_compressed(probe, **fitted)
        provenance["probe_sha256"] = checksum(probe)
    report = {"scope": "Crossing presence only. Maps 8/11 are board-held-out development evaluation.",
              "diagnostic_smoke_only": args.smoke_per_class is not None,
              "encoder_view": args.encoder_view if args.model_dir else None,
              "provenance": provenance, "timings": timings, "total_seconds": perf_counter() - started,
              "models": models, "missed_crossings_at_equal_review_budgets": matched_workload(models)}
    (args.output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({name: model["evaluation"] for name, model in models.items()}, indent=2))


if __name__ == "__main__":
    main()
