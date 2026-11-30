"""Train a small NumPy CNN and a centroid baseline on identical board folds."""
import argparse
from collections import Counter
from itertools import groupby
import json
from math import isqrt
from pathlib import Path

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
CLASSES = ("Road/track", "Rail")


def palette_crossing_grid(image):
    """Retain native color and vegetation evidence alongside stroke contrast."""
    color = normalized_pixels(image, False, False)
    contrast = normalized_pixels(image, True, False)
    pixels = image.astype(np.float32)
    families = (((128, 140, 105), (114, 125, 91), (166, 175, 139)),
                ((2, 79, 3), (27, 79, 22)), ((0, 111, 152), (0, 76, 107)))
    responses = [np.max(np.exp(-np.sum((pixels[:, :, None] - np.array(paints)) ** 2, axis=3) / 128), axis=2)
                 for paints in families]
    dark = (1 - pixels.max(axis=2) / 255) * (1 - np.ptp(pixels, axis=2) / 255)
    features = np.concatenate((color, contrast, np.stack((*responses, dark), axis=2)), axis=2).astype(np.float32)
    windows = sliding_window_view(features, (5, 5), axis=(0, 1))[::2, ::2]
    return [region.reshape(-1, 250) for band in np.array_split(windows, 2, axis=0)
            for region in np.array_split(band, 3, axis=1)]


def normalized_pixels(image, contrast, local_contrast):
    pixels = image.astype(np.float32) / 255
    if local_contrast:
        padded = np.pad(pixels, ((0, 0), (8, 8), (0, 0)), mode="edge")
        background = np.median(sliding_window_view(padded, 17, axis=1), axis=-1)
        pixels = (pixels - background) * 2
    elif contrast:
        # Remove the local background color and retain signed stroke contrast.
        pixels = (pixels - np.median(pixels, axis=1, keepdims=True)) * 2
    return pixels


def patch_grid(image, contrast=False, local_contrast=False, kernel_size=5, *, stride=2):
    pixels = normalized_pixels(image, contrast, local_contrast)
    # Native filters retain position
    # through a 2x3 grid of average-pooled regions.
    windows = sliding_window_view(pixels, (kernel_size, kernel_size), axis=(0, 1))[::stride, ::stride]
    return [region.reshape(-1, 3 * kernel_size**2) for band in np.array_split(windows, 2, axis=0)
            for region in np.array_split(band, 3, axis=1)]


def kernel_width(weights):
    return isqrt(weights[0].shape[0] // 3)


def context_patch_grid(image, contrast=True):
    """Keep native corner/approach strokes in a finer 3-by-5 spatial grid."""
    pixels = normalized_pixels(image, contrast, False)
    windows = sliding_window_view(pixels, (5, 5), axis=(0, 1))[::2, ::2]
    if windows.shape[0] < 3 or windows.shape[1] < 5:
        raise ValueError("Context strip is too small for its spatial grid.")
    return [region.reshape(-1, 75) for band in np.array_split(windows, 3, axis=0)
            for region in np.array_split(band, 5, axis=1)]


def reflection_mean(scores):
    primary = (scores[0] + scores[1]) / 2
    if len(scores) == 2:
        return primary
    opposite = (scores[2] + scores[3]) / 2
    return (primary + opposite) / 2


def crossing_patch_grids(image, contrast=False, local_contrast=False):
    """Sample the edge at full density and both approaches at a wider scale."""
    center = image.shape[0] // 2
    return (
        patch_grid(image[center - 12:center + 13], contrast, local_contrast, stride=1),
        patch_grid(image, contrast, local_contrast, kernel_size=9),
    )


def aligned_crossing_patch_grids(image, contrast=False, local_contrast=False):
    """Join patches whose approach centers extrapolate to the same edge position."""
    pixels = normalized_pixels(image, contrast, local_contrast)
    center = pixels.shape[0] // 2
    patches = sliding_window_view(pixels, (5, 5), axis=(0, 1))
    half_width = 2
    max_shift = 5
    columns = np.arange(half_width + max_shift, pixels.shape[1] - half_width - max_shift, 2)
    paired = []
    for slope in (-1, 0, 1):
        approach_pairs = []
        for distance in (6, 10, 15):
            shift = slope * ((distance + 2) // 3)
            upper = patches[center - distance - half_width, columns - shift - half_width]
            lower = patches[center + distance - half_width, columns + shift - half_width]
            approach_pairs.append(np.concatenate((upper.reshape(-1, 75), lower.reshape(-1, 75)), axis=1))
        for region in np.array_split(np.stack(approach_pairs), 3, axis=1):
            paired.append(region.reshape(-1, 150))
    return patch_grid(image, contrast, local_contrast, kernel_size=9), paired


def pool_branch(patches, kernel, bias, peak_pooling):
    activations = [region @ kernel + bias for region in patches]
    positive = [np.maximum(a, 0) for a in activations]
    pooled = [a.mean(axis=0) for a in positive]
    if peak_pooling:
        pooled.extend(a.max(axis=0) for a in positive)
    return np.concatenate(pooled), activations


def forward(patches, weights):
    kernel, bias, head, intercept = weights
    peak_pooling = head.shape[0] == 2 * len(patches) * kernel.shape[1]
    pooled, activations = pool_branch(patches, kernel, bias, peak_pooling)
    return pooled @ head + intercept, pooled, activations


def forward_crossing(patches, weights, *, matched=False):
    primary, secondary = patches
    kernel, bias, context_kernel, context_bias, head, intercept = weights
    local, local_activations = pool_branch(primary, kernel, bias, False)
    if matched:
        width = context_kernel.shape[0]
        left = [region[:, :width] @ context_kernel + context_bias for region in secondary]
        right = [region[:, width:] @ context_kernel + context_bias for region in secondary]
        context_activations = [(np.minimum(a, b), a <= b) for a, b in zip(left, right)]
        context = np.concatenate([np.maximum(active, 0).mean(axis=0) for active, _ in context_activations])
    else:
        context, context_activations = pool_branch(secondary, context_kernel, context_bias, False)
    pooled = np.concatenate((local, context))
    return pooled @ head + intercept, pooled, (local_activations, context_activations)


def branch_gradient(patches, activations, upstream, kernel, bias, peak_pooling):
    upstream = upstream.reshape(-1, kernel.shape[1])
    grad_kernel = np.zeros_like(kernel)
    grad_bias = np.zeros_like(bias)
    for index, (region, active) in enumerate(zip(patches, activations)):
        local = (active > 0) * upstream[index] / len(region)
        if peak_pooling:
            features = np.arange(active.shape[1])
            peaks = active.argmax(axis=0)
            local[peaks, features] += (active[peaks, features] > 0) * upstream[len(patches) + index]
        grad_kernel += region.T @ local
        grad_bias += local.sum(axis=0)
    return grad_kernel, grad_bias


def matched_branch_gradient(patches, activations, upstream, kernel, bias):
    width, filters = kernel.shape
    grad_kernel = np.zeros_like(kernel)
    grad_bias = np.zeros_like(bias)
    for region, (active, left), gradient in zip(patches, activations, upstream.reshape(-1, filters)):
        local = (active > 0) * gradient / len(region)
        grad_kernel += region[:, :width].T @ (local * left)
        grad_kernel += region[:, width:].T @ (local * ~left)
        grad_bias += local.sum(axis=0)
    return grad_kernel, grad_bias


def fit(examples, epochs, balanced=False, negative_weight=1.0, peak_pooling=False, *, multiscale=False,
        filters=8, matched=False, class_count=2, learning_rate=.05, gradient_clip=None):
    if multiscale and peak_pooling:
        raise ValueError("The two-branch model uses mean pooling.")
    rng = np.random.default_rng(9)
    first_patches = examples[0][0]
    branches = first_patches if multiscale else (first_patches,)
    weights = []
    for branch, grid in enumerate(branches):
        input_size = grid[0].shape[1]
        if branch == 1 and matched:
            input_size //= 2
        weights.extend((rng.normal(0, .08 * (75 / input_size)**.5, (input_size, filters)), np.zeros(filters)))
    head_size = sum(len(grid) * filters for grid in branches) * (2 if peak_pooling else 1)
    weights.extend((rng.normal(0, .08, (head_size, class_count)), np.zeros(class_count)))
    if multiscale or filters != 8:
        # Match the patch dtype for the larger experiments.
        weights = [weight.astype(np.float32) for weight in weights]
    counts = Counter(label for _, label in examples)
    for epoch in range(epochs):
        rate = learning_rate / (1 + epoch / 20)
        for index in rng.permutation(len(examples)):
            patches, label = examples[index]
            logits, pooled, activations = (forward_crossing(patches, weights, matched=matched)
                                           if multiscale else forward(patches, weights))
            probability = np.exp(logits - logits.max())
            probability /= probability.sum()
            probability[label] -= 1
            if balanced:
                probability *= len(examples) / (len(counts) * counts[label])
            if label == 0:
                probability *= negative_weight
            upstream = weights[-2] @ probability
            if multiscale:
                split = len(patches[0]) * filters
                left = branch_gradient(patches[0], activations[0], upstream[:split], *weights[:2], False)
                if matched:
                    right = matched_branch_gradient(patches[1], activations[1], upstream[split:], *weights[2:4])
                else:
                    right = branch_gradient(patches[1], activations[1], upstream[split:], *weights[2:4], False)
                gradients = (*left, *right)
            else:
                gradients = branch_gradient(patches, activations, upstream, *weights[:2], peak_pooling)
            for weight, gradient in zip(weights, (*gradients, np.outer(pooled, probability), probability)):
                if gradient_clip is not None:
                    gradient = np.clip(gradient, -gradient_clip, gradient_clip)
                weight -= rate * gradient
    return weights


def run(labels_path, output, epochs, contrast=False, task="transport", evaluation_path=None, evaluation_board=None,
        training_paths=(), negative_weight=1.0, peak_pooling=False, reflect=False, local_contrast=False,
        kernel_size=5):
    from PySide6.QtGui import QImage, QImageReader

    from audit_tools.map_vision_pilot import (
        crop_hex, edge_sample, fit_centroids, lake_shape_features, predict, rgb_array, transport_features,
    )
    from maps.campaign_grid_definitions import barbarossa_grids

    classes = {"transport": CLASSES, "crossing": ("No crossing", "Crossing"),
               "terrain": ("No lakes", "Lakes")}[task]
    kind = "transport" if task == "crossing" else task
    source_rows = json.loads(labels_path.read_text(encoding="utf-8"))["labels"]
    for path in training_paths:
        source_rows.extend(json.loads(path.read_text(encoding="utf-8"))["labels"])
    if evaluation_path is not None:
        source_rows.extend(row for row in json.loads(evaluation_path.read_text(encoding="utf-8"))["labels"]
                           if row["key"][0] == evaluation_board)
    rows = [row for row in source_rows if row["kind"] == kind]
    if task == "crossing":
        rows = [{**row, "label": "Crossing" if row["label"] in ("Rail", "Road/track", "Crossing") else row["label"]}
                for row in rows]
    rows = [row for row in rows if row["label"] in classes]
    identities = {(tuple(row["key"]), row.get("side")) for row in rows}
    if len(identities) != len(rows):
        raise ValueError("Duplicate labels for the same map sample.")
    rows.sort(key=lambda row: row["key"])
    QImageReader.setAllocationLimit(2048)
    examples = []
    for board, candidates in groupby(rows, key=lambda row: row["key"][0]):
        image = QImage(str(Path("assets/maps") / barbarossa_grids[board]["filename"]))
        if image.isNull():
            raise ValueError(f"Cannot read artwork for {board}.")
        for row in candidates:
            if task != "terrain":
                pixels = edge_sample(image, row["key"], row["side"])
                if pixels is None:
                    continue
                vector = transport_features(pixels)
                row["features"] = (vector[-18:] if task == "crossing" else vector).tolist()
            else:
                crop, mask, _ = crop_hex(image, row["key"])
                if crop is None or not mask.any():
                    continue
                pixels = rgb_array(crop)
                pixels[~mask] = np.median(pixels[mask], axis=0)
                row["features"] = lake_shape_features(crop, mask)[3:5].tolist()
            examples.append((row, patch_grid(pixels, contrast, local_contrast, kernel_size), classes.index(row["label"])))
            if reflect:
                row["reflected_patches"] = patch_grid(pixels[:, ::-1], contrast, local_contrast, kernel_size)
        del image

    def train_cnn(train):
        samples = [(patches, label) for _, patches, label in train]
        if reflect:
            samples.extend((row["reflected_patches"], label) for row, _, label in train)
        return fit(samples, epochs, balanced=contrast or local_contrast,
                   negative_weight=negative_weight, peak_pooling=peak_pooling)

    results = {}
    boards = ([evaluation_board] if evaluation_board else
              sorted({row["key"][0] for row, _, _ in examples}) if task != "terrain" else ["Map 8"])
    for board in boards:
        train = [entry for entry in examples if entry[0]["key"][0] != board
                 and (task != "terrain" or entry[0]["key"][0] != "Map 8")]
        if len({label for _, _, label in train}) < 2:
            continue
        weights = train_cnn(train)
        baseline = fit_centroids([row for row, _, _ in train], classes, lambda row: row["label"])
        cnn_scores, baseline_scores = Counter(), Counter()
        for row, patches, label in examples:
            if row["key"][0] == board:
                cnn_scores[f"{classes[label]} -> {classes[int(forward(patches, weights)[0].argmax())]}"] += 1
                baseline_scores[f"{classes[label]} -> {predict(baseline, row['features'])[0]}"] += 1
        results[board] = {"cnn": cnn_scores, "centroid": baseline_scores}
    final_train = [example for example in examples if example[0]["key"][0] != evaluation_board
                   and (task != "terrain" or example[0]["key"][0] != "Map 8")]
    weights = train_cnn(final_train)
    training_boards = sorted({row["key"][0] for row, _, _ in final_train})
    output.mkdir(parents=True, exist_ok=False)
    np.savez_compressed(output / "cnn.npz", kernel=weights[0], bias=weights[1], head=weights[2],
                        intercept=weights[3], classes=classes, contrast=contrast,
                        local_contrast=local_contrast, training_boards=training_boards)
    report = {"parameters": sum(array.size for array in weights), "epochs": epochs, "kernel_size": kernel_size,
              "task": task, "labeled_examples": len(examples),
              "label_sources": [str(path) for path in (labels_path, *training_paths)],
              "evaluation_labels": str(evaluation_path) if evaluation_path else None,
              "contrast": contrast, "class_balanced": contrast or local_contrast,
              "negative_weight": negative_weight,
              "peak_pooling": peak_pooling, "reflect": reflect, "local_contrast": local_contrast,
              "training_boards": training_boards,
              "board_holdouts": results}
    (output / "metrics.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--labels", type=Path, default=Path("audits/map_vision_pilot/visual_labels.json"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--epochs", type=int, default=35)
    parser.add_argument("--kernel-size", type=int, choices=(5, 9), default=5)
    parser.add_argument("--contrast", action="store_true", help="Use row-local contrast and class-balanced loss.")
    parser.add_argument("--local-contrast", action="store_true",
                        help="Subtract a sliding horizontal median and use class-balanced loss.")
    parser.add_argument("--task", choices=("transport", "crossing", "terrain"), default="transport")
    parser.add_argument("--evaluation-labels", type=Path)
    parser.add_argument("--evaluation-board")
    parser.add_argument("--training-labels", type=Path, action="append", default=[])
    parser.add_argument("--negative-weight", type=float, default=1.0,
                        help="Relative loss weight for no-crossing or no-lakes labels.")
    parser.add_argument("--peak-pooling", action="store_true", help="Retain peak activations alongside mean activations.")
    parser.add_argument("--reflect", action="store_true", help="Add reflected training examples within each fold.")
    args = parser.parse_args()
    if args.epochs < 1:
        parser.error("--epochs must be positive")
    if bool(args.evaluation_labels) != bool(args.evaluation_board):
        parser.error("--evaluation-labels and --evaluation-board must be supplied together")
    if not np.isfinite(args.negative_weight) or args.negative_weight < 1:
        parser.error("--negative-weight must be finite and at least 1")
    if args.task == "transport" and args.negative_weight != 1:
        parser.error("--negative-weight applies to the crossing and terrain tasks")
    if args.contrast and args.local_contrast:
        parser.error("Choose one contrast normalization")
    run(args.labels, args.output, args.epochs, args.contrast, args.task,
        args.evaluation_labels, args.evaluation_board, args.training_labels, args.negative_weight,
        args.peak_pooling, args.reflect, args.local_contrast, args.kernel_size)
