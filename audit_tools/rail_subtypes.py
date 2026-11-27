"""Train and test rail gauge and capacity on visually identified rail edges."""
import argparse
from collections import Counter
from itertools import groupby
import json
from pathlib import Path

import numpy as np
from PySide6.QtGui import QImage, QImageReader

from audit_tools.map_vision_pilot import edge_sample, line_sample_indices
from audit_tools.transport_cnn import fit, forward, patch_grid, reflection_mean
from maps.campaign_grid_definitions import barbarossa_grids


TYPES = {
    (0, 0): "Low Capacity Railway",
    (0, 1): "High Capacity Railway",
    (1, 0): "Broad Gauge Low Cap RR",
    (1, 1): "Broad Gauge High Cap RR",
}


def palette_gauge(strip):
    """Compare the two native rail ink colors away from the hex grid stroke."""
    approach = np.concatenate((strip[4:20], strip[-20:-4]))
    votes = [int(np.all(approach == color, axis=2).sum())
             for color in ((29, 31, 28), (75, 75, 64))]
    if max(votes) < 12 or max(votes) < 1.5 * min(votes):
        return None
    return int(votes[1] > votes[0])


def rail_ink_traces(strip, gauge):
    color = ((29, 31, 28), (75, 75, 64))[gauge]
    ink = np.all(strip == color, axis=2)
    x, y, valid, half = line_sample_indices(*ink.shape)
    trace = ink[y, x] & valid
    return ink, x, y, valid, half, trace


def parallel_strength(strength):
    return float(max(np.minimum(strength[:, offset:], strength[:, :-offset]).max()
                     for offset in range(5, 11)))


def parallel_rail_score(strip, gauge):
    """Measure two offset strokes following the same direction across the edge."""
    if gauge is None:
        return None
    _, _, _, _, half, trace = rail_ink_traces(strip, gauge)
    return parallel_strength(np.minimum(trace[:, :half].mean(axis=1), trace[:, half:].mean(axis=1)))


def follow_rail_ink(ink, start, slope):
    """Follow a gently bending line from the shared edge into one hex."""
    width = ink.shape[1]
    columns = np.arange(width)
    scores = -np.abs(columns - start).astype(float)
    history = []
    for row in ink:
        # Small lateral jumps accommodate curves. Prefer the observed approach
        # angle when ink is interrupted by lettering or the boundary.
        scores = np.pad(scores, 2, constant_values=-np.inf)
        moves = np.stack([scores[i:i + width] - .35 * abs(2 - i - slope) for i in range(5)])
        best = moves.argmax(axis=0)
        history.append(best + columns - 2)
        scores = moves[best, columns] + row
    path = []
    column = int(scores.argmax())
    for previous in reversed(history):
        path.append(column)
        column = previous[column]
    return np.array(path[::-1])


def extended_rail_ties(strip, gauge):
    """Count short, transverse ink runs on the strongest crossing trace."""
    color = ((29, 31, 28), (75, 75, 64))[gauge]
    ink = np.all(strip == color, axis=2)
    center, width = strip.shape[0] // 2, strip.shape[1]
    if center < 24 or width < 19:
        return 0
    x, y, valid, half = line_sample_indices(49, width)
    narrow = ink[center - 24:center + 25]
    nearby = (narrow[y, x - 1] | narrow[y, x] | narrow[y, x + 1]) & valid
    strength = np.minimum(nearby[:, :half].mean(axis=1), nearby[:, half:].mean(axis=1))
    if strength.max() < .5:
        return 0
    slopes = np.linspace(-1.6, 1.6, strength.shape[0])
    # Several nearby traces may fit one stroke. Use the trace with the
    # strongest direct ink support to stabilize its measured width.
    exact = (narrow[y, x] & valid).mean(axis=1)
    slope_index, intercept = np.unravel_index((strength + .3 * exact).argmax(), strength.shape)
    # A tie is locally wider than the running stroke and has supporting rail
    # ink before and after it. The grid crossing itself is excluded.
    result = 0
    for side in (-1, 1):
        distances = np.arange(6, min(center, 72) + 1)
        approach = ink[center + side * distances]
        slope = side * slopes[slope_index]
        columns = follow_rail_ink(approach, intercept + slope * distances[0], slope)
        positions = columns[:, None] + np.arange(-9, 10)
        valid = (positions >= 0) & (positions < width)
        region = approach[np.arange(len(distances))[:, None], positions.clip(0, width - 1)] & valid
        counts = region.sum(axis=1)
        center_ink = region[:, 7:12].any(axis=1)
        for i in range(5, len(region) - 5):
            before = counts[i - 5:i - 2]
            after = counts[i + 3:i + 6]
            if (not center_ink[i] or min(np.count_nonzero(before), np.count_nonzero(after)) < 2
                    or counts[i] < max(7, np.median(np.r_[before, after]) + 4)):
                continue
            if region[i, :7].any() and region[i, 12:].any() and counts[i] >= max(counts[i-2:i]):
                result += 1
                break
    return result


def rail_detail_review(strip, baseline_type, experimental_type, capacity, cutoff):
    """Review road calls with rail evidence and defer conflicting capacity calls."""
    gauge = palette_gauge(strip)
    if experimental_type == "Road/track":
        if baseline_type == "Rail":
            return None, "Road and rail models disagree"
        if gauge is not None:
            ink, x, y, valid, half, trace = rail_ink_traces(strip, gauge)
            tolerant = (ink[y, x - 1] | ink[y, x] | ink[y, x + 1]) & valid
            continuity = np.minimum(tolerant[:, :half].mean(axis=1), tolerant[:, half:].mean(axis=1)).max()
            paired = [parallel_strength(approach.mean(axis=1))
                      for approach in (trace[:, :half], trace[:, half:])]
            if continuity >= .75 or (continuity >= .60 and min(paired) >= .28):
                return None, "Possible rail under road suggestion"
        return "Road/track", None
    if gauge is None:
        return None, "Rail gauge needs review"
    _, _, _, _, half, trace = rail_ink_traces(strip, gauge)
    above = trace[:, :half].mean(axis=1)
    below = trace[:, half:].mean(axis=1)
    geometry = int(parallel_strength(np.minimum(above, below)) >= cutoff)
    predicted = int(capacity(strip)[0] == "High")
    if geometry != predicted:
        return None, "Rail capacity models disagree"
    paired = sorted((parallel_strength(above), parallel_strength(below)))
    if predicted == 0 and paired[0] >= .43 and paired[1] >= .65:
        return None, "Possible double rail stroke"
    return TYPES[gauge, predicted], None


def capacity_cutoff(samples):
    """Fit on training boards only, with equal weight for low and high capacity."""
    low = [score for actual, score in samples if actual == 0 and score is not None]
    high = [score for actual, score in samples if actual == 1 and score is not None]
    if not low or not high:
        return None
    return min(np.arange(.15, .86, .05), key=lambda cutoff:
               np.mean(np.asarray(low) >= cutoff) + np.mean(np.asarray(high) < cutoff))


def rail_examples(paths):
    rows = [row for path in paths for row in json.loads(path.read_bytes())["labels"]]
    outcomes = {label: pair for pair, label in TYPES.items()}
    seen = {}
    QImageReader.setAllocationLimit(2048)
    for board, entries in groupby(sorted(rows, key=lambda row: row["key"][0]), key=lambda row: row["key"][0]):
        image = QImage(str(Path("assets/maps") / barbarossa_grids[board]["filename"]))
        if image.isNull():
            raise ValueError(f"Cannot read {board} artwork.")
        for row in entries:
            key, side = tuple(row["key"]), row["side"]
            label = outcomes[row["label"]]
            if (key, side) in seen:
                if seen[key, side] != label:
                    raise ValueError(f"Conflicting subtype labels at {key}, side {side}.")
                continue
            seen[key, side] = label
            strip = edge_sample(image, key, side)
            if strip is None:
                raise ValueError(f"Cannot read edge artwork at {key}, side {side}.")
            views = (strip, strip[:, ::-1], strip[::-1], strip[::-1, ::-1])
            gauge = palette_gauge(strip)
            yield (key, side, label, [patch_grid(view, kernel_size=9) for view in views],
                   gauge, parallel_rail_score(strip, gauge))
        del image


def train(examples):
    # Retain RGB levels to preserve gray vs. black rail ink.
    for task in (0, 1):
        samples = [(patches, label[task]) for _, _, label, views, _, _ in examples for patches in views[:2]]
        yield fit(samples, 35, balanced=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--labels", type=Path, required=True, action="append")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    examples = list(rail_examples(args.labels))
    boards = sorted({key[0] for key, *_ in examples})
    args.output.mkdir(parents=True, exist_ok=False)
    records = []
    for board in boards:
        training = [item for item in examples if item[0][0] != board]
        weights = tuple(train(training))
        cutoff = capacity_cutoff([(label[1], score) for _, _, label, _, _, score in training])
        for key, side, actual, views, palette, parallel in examples:
            if key[0] != board:
                continue
            score = [reflection_mean([forward(view, model)[0] for view in views]) for model in weights]
            guess = tuple(int(logits.argmax()) for logits in score)
            geometry = None if cutoff is None or parallel is None else int(parallel >= cutoff)
            records.append({"key": key, "side": side, "actual": TYPES[actual], "predicted": TYPES[guess],
                            "gauge_correct": guess[0] == actual[0], "capacity_correct": guess[1] == actual[1],
                            "palette_gauge": None if palette is None else ("Broad" if palette else "Standard"),
                            "palette_correct": None if palette is None else palette == actual[0],
                            "palette_and_capacity_correct": palette == actual[0] and guess[1] == actual[1],
                            "geometry_subtype": None if geometry is None else TYPES[palette, geometry],
                            "geometry_agrees_with_cnn": geometry == guess[1]})
    summary = {"samples": len(records), "gauge_correct": sum(r["gauge_correct"] for r in records),
               "capacity_correct": sum(r["capacity_correct"] for r in records),
               "exact_correct": sum(r["actual"] == r["predicted"] for r in records),
               "palette_gauge_correct": sum(r["palette_correct"] is True for r in records),
               "palette_gauge_deferred": sum(r["palette_correct"] is None for r in records),
               "palette_and_capacity_correct": sum(r["palette_and_capacity_correct"] for r in records),
               "palette_and_geometry_correct": sum(r["actual"] == r["geometry_subtype"] for r in records),
               "confusion": dict(Counter(f'{r["actual"]} -> {r["predicted"]}' for r in records))}
    (args.output / "metrics.json").write_text(json.dumps({"summary": summary, "predictions": records}, indent=2),
                                              encoding="utf-8")
    final_cutoff = capacity_cutoff([(label[1], score) for _, _, label, _, _, score in examples])
    if final_cutoff is None:
        raise ValueError("Rail palette examples are required for both capacities.")
    for task, model in zip(("gauge", "capacity"), train(examples)):
        np.savez_compressed(args.output / f"{task}.npz",
                            **dict(zip(("kernel", "bias", "head", "intercept"), model)),
                            contrast=False, layout="single", average_opposite=True, training_boards=boards,
                            classes=("Standard", "Broad") if task == "gauge" else ("Low", "High"),
                            parallel_cutoff=final_cutoff)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
