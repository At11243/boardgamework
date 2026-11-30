"""Prepare native artwork for labeling and score a read-only model pilot.

Usage from the project root:
    python -m audit_tools.map_vision_pilot prepare
    python -m audit_tools.map_vision_pilot score
    python -m audit_tools.map_vision_pilot fit --labels <file>
    python -m audit_tools.map_vision_pilot propose --targets <hex-keys.json>

Review the contact sheets and enter labels in review.json:
    terrain: Lakes, No lakes, or leave blank if uncertain
    transport: Road/track, Rail, Both, Crossing, No crossing, or leave blank
Use the marked edge for transport. A road contained entirely within either
adjacent hex does not count. Fold assignment is fixed before labeling.
Use Crossing when continuity is visible but the line type is uncertain.
"""

import argparse
from collections import Counter
from functools import lru_cache
from hashlib import sha256
from itertools import groupby
import json
from pathlib import Path
import random

import numpy as np
from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor, QFont, QFontDatabase, QImage, QImageReader, QPainter, QPen
from PySide6.QtWidgets import QApplication

from audit_tools.terrain import crop_hex, features, region_for, rgb_array
from audit_tools.terrain_rejection import gate_score
from audit_tools.terrain_symbols import classify, components, symbol_features
from maps.artwork_symbols import OPEN_WATER, blue_ink, compact_lake_dots
from maps.campaign_grid_definitions import barbarossa_grids
from maps.hex_model import hex_center, hex_vertices, is_playable_hex
from rapid_map_reviewer import detect_edge_crossings


DEFAULT_OUTPUT = Path("tmp/map_vision_pilot")
LABELS = {
    "terrain": ("Lakes", "No lakes"),
    "transport": ("Road/track", "Rail", "Both", "Crossing", "No crossing"),
}


def candidates(holdout_board=None, edge_seeds=None):
    rng = random.Random(20261125)
    terrain = json.loads(Path("map_terrain.json").read_text(encoding="utf-8"))["hexes"]
    connections = json.loads(Path("map_transport.json").read_text(encoding="utf-8"))["connections"]
    rows = []
    for board in ("Map 5", "Map 6"):
        for has_lakes in (True, False):
            pool = [
                row["key"] for row in terrain
                if row["key"][0] == board and row["properties"].get("surface") == "Land"
                and row["properties"].get("terrain")
                and ("Lakes" in row["properties"]["terrain"]) == has_lakes
            ]
            rows.extend({"kind": "terrain", "key": key, "label": ""}
                        for key in rng.sample(pool, min(12, len(pool))))

    # Use existing links only to retrieve candidate artwork. Mix in adjacent
    # sides to collect hard negatives and potentially omitted crossings.
    edges = set()
    for connection in connections:
        if connection["type"] == "Ferry":
            continue
        key = tuple(connection["source_key"])
        side = connection["source_side"]
        edges.add((key, side))
        edges.add((key, (side + rng.choice((-2, -1, 1, 2))) % 6))
    if edge_seeds is not None:
        keys = json.loads(edge_seeds.read_text(encoding="utf-8"))
        edges.update((tuple(key), side) for key in keys for side in range(6))
    rows.extend({"kind": "transport", "key": list(key), "side": side, "label": ""}
                for key, side in sorted(edges))
    if holdout_board:
        pool = [row["key"] for row in terrain if row["key"][0] == holdout_board
                and is_playable_hex(*row["key"])]
        rows.extend({"kind": "terrain", "key": key, "label": "", "holdout": True}
                    for key in rng.sample(pool, min(320, len(pool))))
    rows.sort(key=lambda row: (row["key"][0], row["kind"], row["key"], row.get("side", -1)))
    for row in rows:
        row["fold"] = row["key"][0]
    return rows


def target_keys(path):
    keys = sorted({tuple(key) for key in json.loads(path.read_text(encoding="utf-8"))})
    for key in keys:
        if not is_playable_hex(*key):
            raise ValueError(f"Outside the playable area: {key}")
    return keys


def unfinished_targets(output, board):
    records = json.loads(Path("map_terrain.json").read_text(encoding="utf-8"))["hexes"]
    keys = [row["key"] for row in records if row["key"][0] == board
            and any(row["properties"].get(field) != "Verified"
                    for field in ("review_status", "transport_review_status"))
            and is_playable_hex(*row["key"])]
    output.mkdir(parents=True, exist_ok=True)
    with (output / "targets.json").open("x", encoding="utf-8") as stream:
        json.dump(keys, stream)
    print(f"Wrote {len(keys)} unfinished saved hexes on {board}. The reviewer's scan also includes unmapped hexes.")


def lake_blue_mask(crop, mask):
    return mask & blue_ink(rgb_array(crop).astype(np.int16))


def lake_shape_features(crop, mask, *, water=None):
    """Measure blue components and their shape at native scale."""
    if water is None:
        water = lake_blue_mask(crop, mask)
    blobs = components(water)
    areas = [len(blob) for blob in blobs]
    small = [blob for blob in blobs if 3 <= len(blob) <= 160]
    histogram = np.histogram(areas, bins=[1, 3, 8, 20, 50, 161, 401, int(mask.size) + 1])[0]
    elongation = [min(np.ptp(blob, axis=0) + 1) / max(np.ptp(blob, axis=0) + 1) for blob in small]
    return np.r_[histogram, water.sum() / mask.sum(), np.mean(elongation) if elongation else 0]


def lake_features(crop, mask, shapes):
    texture, _ = features(crop, mask)
    symbols, _, _ = symbol_features(crop, mask)
    return np.r_[shapes, texture, symbols]


def edge_sample(image, key, side, *, depth=24, endpoint_margin=3):
    """Read a native, edge-aligned strip spanning both sides of a grid edge."""
    if (not isinstance(depth, int) or isinstance(depth, bool) or depth < 1
            or not isinstance(endpoint_margin, int) or isinstance(endpoint_margin, bool)):
        raise ValueError("Edge sampling depth/margin must be valid integers.")
    grid = region_for(key)["grid"]
    cx, cy = hex_center(grid, key[2], key[3])
    vertices = hex_vertices(grid, cx, cy)
    a, b = np.asarray(vertices[side]), np.asarray(vertices[(side + 1) % 6])
    center = (a + b) / 2
    tangent = (b - a) / np.linalg.norm(b - a)
    normal = np.array([-tangent[1], tangent[0]])
    half_length = int(np.linalg.norm(b - a) / 2) - endpoint_margin
    if half_length < 2:
        raise ValueError("Endpoint margin removes the edge artwork.")
    coords = np.rint(center + np.arange(-half_length, half_length + 1)[None, :, None] * tangent
                     + np.arange(-depth, depth + 1)[:, None, None] * normal).astype(int)
    x, y = np.moveaxis(coords, 2, 0)
    if x.min() < 0 or y.min() < 0 or x.max() >= image.width() or y.max() >= image.height():
        return None
    crop = image.copy(int(x.min()), int(y.min()), int(np.ptp(x)) + 1, int(np.ptp(y)) + 1)
    strip = rgb_array(crop)[y - y.min(), x - x.min()]
    return np.ascontiguousarray(strip)


WATER = OPEN_WATER


def water_dominated_edge(strip):
    """Flag a crossing suggestion for review when each approach is water-heavy."""
    water = np.all(strip == WATER, axis=2)
    return bool(water[:20].mean() > 1 / 3 and water[-20:].mean() > 1 / 3)


def possible_ferry(strip):
    """Find dashed dark ink following a plausible crossing over blue water."""
    water = np.all(strip == WATER, axis=2) | np.all(strip == (0, 76, 107), axis=2)
    if water.mean() < .35:
        return False
    # Ferry dots and rail ink can share a color. Look for short ink runs with
    # blue gaps between them and blue water along both sides of their path.
    ink = np.all(strip == (29, 31, 28), axis=2)
    x, y, valid, half = line_sample_indices(*water.shape)
    trace = (ink[y, x - 1] | ink[y, x] | ink[y, x + 1]) & valid
    flanks = water[y, x - 5] & water[y, x + 5] & valid
    before, after = trace[:, :half], trace[:, half:]
    gaps = water[y, x] & ~trace & valid
    water_trace = flanks.sum(axis=1)
    if np.any((before.sum(axis=1) >= half - 3) & (after.sum(axis=1) >= half - 3) & (water_trace >= 14)):
        return False
    return bool(np.any(
        (before.sum(axis=1) >= 3) & (after.sum(axis=1) >= 3)
        & (gaps[:, :half].sum(axis=1) >= 2) & (gaps[:, half:].sum(axis=1) >= 2)
        & (water_trace >= 14)
    ))


def transport_features(strip, continuity=None):
    """Measure warm and dark strokes and the alignment of both edge approaches."""
    rgb = strip.astype(float)
    luma = rgb.mean(axis=2)
    warmth = rgb[:, :, 0] - rgb[:, :, 2]
    dark = np.median(luma, axis=1, keepdims=True) - luma
    warm = warmth - np.median(warmth, axis=1, keepdims=True)
    output = []
    for ink in (dark, warm):
        for threshold in (14, 25, 45):
            hits = ink > threshold
            # Ignore the horizontal printed grid line at the actual boundary.
            above = hits[4:21].mean(axis=0)
            below = hits[28:45].mean(axis=0)
            output.extend((above.mean(), below.mean(), above.max(), below.max()))
            output.extend(np.mean(above * np.roll(below, shift)) for shift in (-8, -4, 0, 4, 8))
        output.extend(np.quantile(ink, (0.85, 0.95, 0.99)))
    return np.r_[output, line_continuity_features(rgb, luma) if continuity is None else continuity]


@lru_cache(maxsize=32)
def line_sample_indices(height, width):
    center = height // 2
    offsets = np.r_[np.arange(-18, -4), np.arange(5, 19)]
    columns = np.arange(width)[None, None, :]
    slopes = np.linspace(-1.6, 1.6, 17)
    positions = np.rint(columns + slopes[:, None, None] * offsets[None, :, None]).astype(int)
    valid = (positions >= 9) & (positions < width - 9)
    x = np.clip(positions, 9, width - 10)
    y = (center + offsets)[None, :, None]
    return x, y, valid, len(offsets) // 2


def line_continuity_features(rgb, luma):
    """Search for a narrow stroke along plausible angles through the edge."""
    x, y, valid, half = line_sample_indices(*luma.shape)
    # Require a locally dark center between lighter flanks. Water ink has a
    # strong blue component, which helps distinguish rivers from black tracks.
    water = (rgb[:, :, 2] - rgb[:, :, 0] > 24) & (rgb[:, :, 1] - rgb[:, :, 0] > 15)
    features = []
    for flank in (3, 6, 9):
        prominence = np.minimum(luma[y, x - flank], luma[y, x + flank]) - luma[y, x]
        prominence = np.where(valid & ~water[y, x], np.maximum(prominence, 0), 0)
        for threshold in (18, 30, 45):
            before = (prominence[:, :half] >= threshold).mean(axis=1)
            after = (prominence[:, half:] >= threshold).mean(axis=1)
            joint = np.minimum(before, after)
            features.extend((float(joint.max()), float(np.quantile(joint, 0.98))))
    return features


def crossing_stroke_review(strip, *, allow_bend=False):
    """Find continuous or dashed strokes through an edge for manual review."""
    rgb = strip.astype(np.int16)
    luma = rgb.mean(axis=2)
    x, y, valid, half = line_sample_indices(*luma.shape)
    blue = (rgb[:, :, 2] - rgb[:, :, 0] > 20) & (rgb[:, :, 1] - rgb[:, :, 0] > 12)
    contrast = np.minimum(luma[y, x - 5], luma[y, x + 5]) - luma[y, x]
    dry = valid & ~blue[y, x - 5] & ~blue[y, x + 5] & ~blue[y, x]
    wide_dry = dry & ~blue[y, x - 8] & ~blue[y, x + 8]
    continuous = (contrast >= 23) & wide_dry
    if np.any(np.minimum(continuous[:, :half].sum(axis=1), continuous[:, half:].sum(axis=1)) >= 11):
        return "Possible continuous crossing"

    # Dark track ink is also used for printed dots. A plausible track
    # follows a shared direction across the grid and has ink and gaps on
    # each approach.
    ink = np.all(rgb == (29, 31, 28), axis=2)
    hits = (ink[y, x] | ink[y, x - 1] | ink[y, x + 1]) & dry
    before, after = hits[:, :half], hits[:, half:]
    enough_ground = (dry[:, :half].sum(axis=1) >= 11) & (dry[:, half:].sum(axis=1) >= 11)
    before_ink, after_ink = before.sum(axis=1), after.sum(axis=1)
    dashed = enough_ground & (before_ink >= 4) & (after_ink >= 4) & (before_ink <= 11) & (after_ink <= 11)
    if np.any(dashed & before[:, -5:].any(axis=1) & after[:, :5].any(axis=1)):
        return "Possible dashed crossing"
    if allow_bend:
        # Competing model votes can leave a road uncertain where it changes
        # direction at the edge. Each approach may have a different slope,
        # but both still have to meet at the same edge position.
        approaches = (contrast >= 16) & dry
        before = approaches[:, :half].sum(axis=1).max(axis=0)
        after = approaches[:, half:].sum(axis=1).max(axis=0)
        if np.minimum(before, after).max() >= 7:
            return "Possible crossing with a bend"
    return None


def water_supported_stroke(strip):
    """Flag when a dark path has water on its flanks and little ground support."""
    water = np.all(strip == WATER, axis=2)
    # A river near the edge can flank the stroke briefly. Require a substantial
    # water approach before treating the local evidence as possible sea artwork.
    if max(water[:20].mean(), water[-20:].mean()) <= .5:
        return False
    luma = strip.mean(axis=2)
    x, y, valid, half = line_sample_indices(*water.shape)
    backdrop = np.maximum(
        np.minimum(luma[y, x - 4], luma[y, x + 4]),
        np.minimum(luma[y, x - 7], luma[y, x + 7]),
    )
    hits = (backdrop - luma[y, x] >= 18) & valid & ~water[y, x]
    left = np.mean([water[y, x + offset] for offset in range(-9, -4)], axis=0)
    right = np.mean([water[y, x + offset] for offset in range(5, 10)], axis=0)
    marine = hits * np.minimum(left, right)
    ground = hits & (left + right < .40)
    joined_hits = np.minimum(hits[:, :half].mean(axis=1), hits[:, half:].mean(axis=1))
    marine_support = np.maximum(marine[:, :half].mean(axis=1), marine[:, half:].mean(axis=1))
    ground_support = np.minimum(ground[:, :half].mean(axis=1), ground[:, half:].mean(axis=1))
    return bool(np.any((joined_hits >= .35) & (marine_support >= .15)) and ground_support.max() < .25)


@lru_cache(maxsize=16)
def vertex_approach_indices(height, width):
    """Sample independent approach angles close to each endpoint of the edge."""
    flank = 4
    endpoints = np.r_[np.arange(flank, 13), np.arange(width - 13, width - flank)]
    depth = np.arange(5, 18)
    slopes = np.linspace(-1.6, 1.6, 17)
    offsets = slopes[:, None, None] * depth[None, :, None]
    views = []
    for side in (-1, 1):
        x = np.rint(endpoints[None, None, :] + side * offsets).astype(int)
        y = (height // 2 + side * depth)[None, :, None]
        valid = (x >= flank) & (x < width - flank)
        views.append((x.clip(flank, width - flank - 1), y, valid))
    return flank, views


def vertex_crossing_score(strip):
    """Return shared narrow-stroke evidence at a possible near-vertex crossing."""
    rgb = strip.astype(float)
    luma = rgb.mean(axis=2)
    blue = (rgb[:, :, 2] - rgb[:, :, 0] > 24) & (rgb[:, :, 1] - rgb[:, :, 0] > 15)
    flank, views = vertex_approach_indices(*luma.shape)
    strengths = []
    for x, y, valid in views:
        contrast = np.minimum(luma[y, x - flank], luma[y, x + flank]) - luma[y, x]
        hits = (contrast >= 20) & valid & ~blue[y, x]
        strengths.append(hits.mean(axis=1).max(axis=0))
    return float(np.minimum(*strengths).max())


def prepare(output, holdout_board=None, edge_seeds=None, targets=None):
    if (output / "review.json").exists():
        raise SystemExit("Review already exists. Choose a new --output directory to prepare another batch.")
    app = QApplication.instance() or QApplication([])
    QFontDatabase.addApplicationFont("C:/Windows/Fonts/arial.ttf")
    QImageReader.setAllocationLimit(2048)
    output.mkdir(parents=True, exist_ok=True)
    samples = {kind: [] for kind in LABELS}
    if targets is None:
        review_candidates = candidates(holdout_board, edge_seeds)
    else:
        review_candidates = []
        for key in target_keys(targets):
            review_candidates.append({"kind": "terrain", "key": key, "label": "", "fold": key[0]})
            review_candidates.extend({"kind": "transport", "key": key, "label": "", "fold": key[0], "side": side}
                                     for side in range(6))
    for board, rows in groupby(review_candidates, key=lambda row: row["key"][0]):
        board_path = Path("assets/maps") / barbarossa_grids[board]["filename"]
        image = QImage(str(board_path))
        if image.isNull():
            raise SystemExit(f"Unable to read {board_path}.")
        rows = list(rows)
        if board == holdout_board:
            # Finding rare lake symbols and estimating prevalence are separate.
            # Include an unselected group and a fixed enrichment group.
            rng = random.Random(821)
            holdout_rows = [row for row in rows if row.get("holdout")]
            rows = [row for row in rows if not row.get("holdout")]
            rng.shuffle(holdout_rows)
            random_rows = holdout_rows[:12]
            enriched = []
            for row in holdout_rows[12:]:
                crop, mask, _ = crop_hex(image, row["key"])
                if crop is not None and mask.any():
                    shapes = lake_shape_features(crop, mask)
                    enriched.append((float(shapes[3] + shapes[4]), row))
            ranked = sorted(enriched, key=lambda item: item[0], reverse=True)
            review_rows = random_rows + [row for _, row in ranked[:12]]
            for row in review_rows:
                row["sampling"] = "random" if row in random_rows else "enriched"
            rows.extend(review_rows)
        baseline_edges = {}
        for row in rows:
            kind = row["kind"]
            if kind == "terrain":
                crop, mask, _ = crop_hex(image, row["key"])
                if crop is None or not mask.any():
                    continue
                pixels = rgb_array(crop)
                pixels[~mask] = 255
                row_features = lake_features(crop, mask, lake_shape_features(crop, mask))
            else:
                pixels = edge_sample(image, row["key"], row["side"])
                if pixels is None:
                    continue
                row_features = transport_features(pixels)
                key = tuple(row["key"])
                if key not in baseline_edges:
                    crop, _, geo = crop_hex(image, key, padding=14)
                    if crop is not None:
                        cx, cy = geo["center"]
                        x, y, _, _ = geo["bbox"]
                        _, baseline_edges[key], _ = detect_edge_crossings(
                            rgb_array(crop).astype(float), x, y, cx, cy, geo["vertices"],
                        )
                    else:
                        baseline_edges[key] = None
                if baseline_edges[key] is not None:
                    row["rapid_reviewer_candidate"] = baseline_edges[key].get(str(row["side"]))
            prefix = "L" if kind == "terrain" else "E"
            row["id"] = f"{prefix}{len(samples[kind]) + 1:03}"
            row["features"] = row_features.tolist()
            samples[kind].append((row, pixels))
        del image

    for kind, items in samples.items():
        for start in range(0, len(items), 12):
            render_sheet(items[start:start + 12], output / f"{kind}-{start // 12 + 1:02}.png")
    review = [row for items in samples.values() for row, _ in items]
    (output / "review.json").write_text(json.dumps(review, indent=2) + "\n", encoding="utf-8")
    print({kind: len(items) for kind, items in samples.items()})


def render_sheet(items, path):
    sheet = QImage(1008, 924, QImage.Format.Format_RGB32)
    sheet.fill(QColor("white"))
    painter = QPainter(sheet)
    painter.setFont(QFont("Arial", 13))
    for index, (row, rgb) in enumerate(items):
        x, y = index % 3 * 336, index // 3 * 231
        height, width = rgb.shape[:2]
        crop = QImage(rgb.data, width, height, rgb.strides[0], QImage.Format.Format_RGB888)
        transport = row["kind"] == "transport"
        scale = 2 if transport else 1
        painted_x, painted_y = x + 12, y + 32
        painter.setPen(QPen(QColor("black")))
        painter.drawText(QPointF(x + 10, y + 23), f"{row['id']}   {row['key'][0]}")
        painter.drawImage(painted_x, painted_y, crop.scaled(width * scale, height * scale))
        if transport:
            # Ticks outside the crop mark the crossing line without hiding ink.
            painter.setPen(QPen(QColor("magenta"), 2))
            edge_y = painted_y + (height // 2) * scale
            painter.drawLine(painted_x - 10, edge_y, painted_x - 2, edge_y)
            painter.drawLine(painted_x + width * scale + 2, edge_y, painted_x + width * scale + 10, edge_y)
    painter.end()
    if not sheet.save(str(path)):
        raise OSError(f"Could not save {path}")


def fit_centroids(rows, classes, label_for, feature_slice=slice(None)):
    if not rows:
        return None
    full = np.asarray([row["features"] for row in rows])
    indices = np.arange(full.shape[1])[feature_slice]
    x = full[:, indices]
    spread = x.std(axis=0)
    # Ignore constant dimensions so a tiny unseen deviation cannot dominate.
    varying = spread > 1e-6
    labels = np.asarray([label_for(row) for row in rows])
    represented = [label for label in classes if label in labels]
    if len(represented) < 2 or not varying.any():
        return None
    x = x[:, varying]
    return {
        "indices": indices[varying].tolist(),
        "scale": spread[varying].tolist(),
        "classes": represented,
        "centroids": [x[labels == label].mean(axis=0).tolist() for label in represented],
        "training_rows": len(rows),
        "training_boards": sorted({row["key"][0] for row in rows}),
    }


def predict(model, features):
    selected = np.asarray(features)[model["indices"]]
    if model.get("method") == "weighted_neighbors":
        distances = np.mean(((np.asarray(model["examples"]) - selected) / model["scale"]) ** 2, axis=1)
        nearest = np.argsort(distances, kind="stable")[:model["neighbors"]]
        labels = np.asarray(model["example_labels"])[nearest]
        weights = 1 / (distances[nearest] + 0.05)
        votes = np.asarray([weights[labels == label].sum() for label in model["classes"]])
        best, runner_up = np.argsort(-votes, kind="stable")[:2]
        return model["classes"][best], float((votes[best] - votes[runner_up]) / votes.sum())
    distance = (np.asarray(model["centroids"]) - selected) / model["scale"]
    scores = np.mean(distance ** 2, axis=1)
    best, runner_up = np.argsort(scores)[:2]
    return model["classes"][best], float(scores[runner_up] - scores[best])


def presence_label(row):
    return "No crossing" if row["label"] == "No crossing" else "Crossing"


def fit_crossing_neighbors(rows, classes, label_for, feature_slice):
    model = fit_centroids(rows, classes, label_for, feature_slice)
    if model is None:
        return None
    model.pop("centroids")
    model.update(
        method="weighted_neighbors", neighbors=5,
        examples=np.asarray([row["features"] for row in rows])[:, model["indices"]].tolist(),
        example_labels=[label_for(row) for row in rows],
    )
    model["scale"] = np.maximum(model["scale"], 0.02).tolist()
    return model


def board_confusions(labeled, classes, label_for, feature_slice=slice(None), *, trainer=fit_centroids):
    per_board = {}
    for board in sorted({row["fold"] for row in labeled}):
        train = [row for row in labeled if row["fold"] != board and not row.get("holdout")]
        test = [row for row in labeled if row["fold"] == board]
        model = trainer(train, classes, label_for, feature_slice)
        if model is None:
            continue
        confusion = Counter()
        for row in test:
            prediction, _ = predict(model, row["features"])
            confusion[f"{label_for(row)} → {prediction}"] += 1
        per_board[board] = {"training_classes": model["classes"], "confusion": dict(confusion)}
    return per_board


def reviewed_rows(output, labels_path):
    rows = json.loads((output / "review.json").read_text(encoding="utf-8"))
    if labels_path is not None:
        visual_labels = json.loads(labels_path.read_text(encoding="utf-8"))["labels"]
        labels_by_key = {(row["kind"], tuple(row["key"]), row.get("side")): row["label"]
                         for row in visual_labels}
        for row in rows:
            saved_label = labels_by_key.get((row["kind"], tuple(row["key"]), row.get("side")))
            if not row["label"] and saved_label:
                row["label"] = saved_label
    for row in rows:
        if row["label"] and row["label"] not in LABELS[row["kind"]]:
            raise ValueError(f"Invalid label for {row['id']}: {row['label']}")
    return rows


def score(output, labels_path=None):
    rows = reviewed_rows(output, labels_path)
    for kind in LABELS:
        labeled = [row for row in rows if row["kind"] == kind and row["label"]]
        if kind == "terrain":
            per_board = board_confusions(labeled, LABELS[kind], lambda row: row["label"])
            shape_only = board_confusions(labeled, LABELS[kind], lambda row: row["label"], slice(3, 5))
            print(json.dumps({"kind": "terrain, medium blue component counts only",
                              "held_out_boards": shape_only}, ensure_ascii=True))
        else:
            per_board = board_confusions(
                labeled, ("Crossing", "No crossing"), presence_label, slice(-18, None),
                trainer=fit_crossing_neighbors,
            )
            print(json.dumps({"kind": "transport, line continuity only",
                              "held_out_boards": board_confusions(
                                  labeled, ("Crossing", "No crossing"), presence_label, slice(-18, None),
                              )}, ensure_ascii=True))
            baseline = Counter()
            for row in labeled:
                if "rapid_reviewer_candidate" in row:
                    actual = "No crossing" if row["label"] == "No crossing" else "Crossing"
                    predicted = "Crossing" if row["rapid_reviewer_candidate"] else "No crossing"
                    baseline[f"{actual} → {predicted}"] += 1
            print(json.dumps({"kind": "transport, rapid reviewer baseline",
                              "confusion": dict(baseline)}, ensure_ascii=True))
            typed = [row for row in labeled if row["label"] in ("Road/track", "Rail")]
            print(json.dumps({"kind": "transport, type given a confirmed crossing",
                              "held_out_boards": board_confusions(
                                  typed, ("Road/track", "Rail"), lambda row: row["label"],
                              )}, ensure_ascii=True))
        print(json.dumps({"kind": kind, "labels": dict(Counter(row["label"] for row in labeled)),
                          "held_out_boards": per_board}, ensure_ascii=True))


def fit(output, labels_path):
    labeled = [row for row in reviewed_rows(output, labels_path) if row["label"] and not row.get("holdout")]
    terrain = [row for row in labeled if row["kind"] == "terrain"]
    transport = [row for row in labeled if row["kind"] == "transport"]
    typed = [row for row in transport if row["label"] in ("Road/track", "Rail")]
    models = {
        "version": 1,
        "review_sha256": sha256((output / "review.json").read_bytes()).hexdigest(),
        "visual_labels_sha256": sha256(labels_path.read_bytes()).hexdigest() if labels_path else None,
        "lakes": fit_centroids(terrain, LABELS["terrain"], lambda row: row["label"], slice(3, 5)),
        "crossing": fit_crossing_neighbors(transport, ("Crossing", "No crossing"), presence_label, slice(-18, None)),
        "transport_type": fit_centroids(typed, ("Road/track", "Rail"), lambda row: row["label"]),
    }
    if any(models[name] is None for name in ("lakes", "crossing", "transport_type")):
        raise SystemExit("A model needs visually labeled examples of both classes and varying features.")
    with (output / "models.json").open("x", encoding="utf-8") as stream:
        json.dump(models, stream, indent=2)
    print("Wrote", output / "models.json")


def propose(output, targets, texture_files=None, crossing_cnn=None, vertex_review=False, coastal_review=False,
            *, lettering_cnn=None, ferry_review=False, rail_detail=None, rail_tie_review=False, stroke_review=False):
    models = json.loads((output / "models.json").read_text(encoding="utf-8"))
    if models.get("version") != 1:
        raise ValueError("Unsupported model version.")
    keys = target_keys(targets)
    classify_crossing = None
    cutoffs = None
    crossing_digest = None
    if lettering_cnn is not None and crossing_cnn is None:
        raise ValueError("Lettering review requires the primary crossing CNN.")
    if rail_tie_review and rail_detail is None:
        raise ValueError("Rail tie review requires the rail detail models.")
    classify_lettering = None
    if rail_detail is not None:
        from audit_tools.model_agreement import load_cnn
        from audit_tools.rail_subtypes import extended_rail_ties, palette_gauge, rail_detail_review

        broad_path, capacity_path = rail_detail
        classify_transport = load_cnn(broad_path, average_reflections=True, expected_classes={"Road/track", "Rail"})
        classify_capacity = load_cnn(capacity_path, expected_classes={"Low", "High"})
        with np.load(capacity_path, allow_pickle=False) as model:
            if "parallel_cutoff" not in model:
                raise ValueError("Rail capacity model is missing its parallel-stroke cutoff.")
            rail_cutoff = float(model["parallel_cutoff"])
    if crossing_cnn is not None:
        from audit_tools.model_agreement import load_cnn

        crossing_digest = sha256(crossing_cnn.read_bytes()).hexdigest()
        settings = models.get("crossing_cnn")
        if settings is not None:
            if crossing_digest != settings["sha256"]:
                raise ValueError("Use the CNN stored with this review bundle.")
            cutoffs = settings["cutoffs"]
        classify_crossing = load_cnn(crossing_cnn, average_reflections=True,
                                     expected_classes={"Crossing", "No crossing"})
        if lettering_cnn is not None:
            classify_lettering = load_cnn(lettering_cnn, average_reflections=True,
                                          expected_classes={"Crossing", "No crossing"})
    texture_models = []
    for path in texture_files or ():
        with np.load(path) as artifact:
            model = dict(artifact)
        model["kind"] = str(model["kind"])
        texture_models.append(model)
    # Imported here because the native verification helpers also use this module's edge sampling.
    from audit_tools.terrain_water_evidence import lake_review_hint

    QImageReader.setAllocationLimit(2048)
    suggestions = []
    for board, board_keys in groupby(keys, key=lambda key: key[0]):
        image = QImage(str(Path("assets/maps") / barbarossa_grids[board]["filename"]))
        if image.isNull():
            raise SystemExit(f"Unable to read artwork for {board}.")
        for key in board_keys:
            row = {"key": key, "lake_symbol": None, "edges": []}
            crop, mask, _ = crop_hex(image, key)
            if crop is not None and mask.any():
                water = lake_blue_mask(crop, mask)
                shapes = lake_shape_features(crop, mask, water=water)
                label, margin = predict(models["lakes"], shapes)
                padded, _, geometry = crop_hex(image, key, padding=6)
                pixels = rgb_array(padded) if padded is not None else None
                row["lake_symbol"] = lake_review_hint(label, margin, pixels, geometry)
                if texture_models:
                    symbol_model, texture_gate = texture_models
                    broad, _ = features(crop, mask)
                    symbols, _, _ = symbol_features(crop, mask)
                    gate_input = np.asarray(broad) if str(texture_gate["feature_family"]) == "broad" else np.r_[broad, symbols]
                    score = float(gate_score(gate_input[None, :], texture_gate)[0])
                    texture = str(classify(symbols[None, :], symbol_model)[0]) if score > 0 else None
                    row["texture"] = {"suggestion": texture, "gate_score": score}
            for side in range(6):
                strip = edge_sample(image, key, side)
                if strip is None:
                    continue
                rgb = strip.astype(float)
                continuity = line_continuity_features(rgb, rgb.mean(axis=2))
                # Only the positive edges need the broad features for typing.
                crossing_vector = np.r_[np.zeros(60), continuity]
                label, margin = predict(models["crossing"], crossing_vector)
                margin_field = "vote_margin" if models["crossing"].get("method") == "weighted_neighbors" else "distance_margin"
                edge = {"side": side, "suggestion": label, margin_field: margin}
                if classify_crossing is not None:
                    cnn_label, cnn_margin = classify_crossing(strip)
                    edge.update(baseline_crossing=label, cnn_crossing=cnn_label, cnn_margin=cnn_margin)
                    if cnn_label != label:
                        edge.update(suggestion="Deferred", review_reason="Crossing models disagree")
                    elif cutoffs is not None and (label not in cutoffs or cnn_margin < cutoffs[label]):
                        edge.update(suggestion="Deferred", review_reason="Low crossing model margin")
                if ferry_review and possible_ferry(strip):
                    edge.update(suggestion="Deferred", review_reason="Possible ferry")
                elif edge["suggestion"] == "Crossing" and water_dominated_edge(strip):
                    edge.update(suggestion="Deferred", review_reason="Water on both sides")
                elif coastal_review and edge["suggestion"] == "Crossing" and water_supported_stroke(strip):
                    edge.update(suggestion="Deferred", review_reason="Possible water artwork")
                elif (classify_lettering is not None and edge["suggestion"] == "Crossing"
                      and classify_lettering(strip)[0] == "No crossing"):
                    edge.update(suggestion="Deferred", review_reason="Lettering model disagrees")
                elif edge["suggestion"] == "Crossing":
                    vector = transport_features(strip, continuity)
                    edge["type_suggestion"], edge["type_distance_margin"] = predict(models["transport_type"], vector)
                    if rail_detail is not None:
                        baseline_type = edge["type_suggestion"]
                        broad, broad_margin = classify_transport(strip)
                        subtype, reason = rail_detail_review(strip, baseline_type, broad,
                                                             classify_capacity, rail_cutoff)
                        if (rail_tie_review and baseline_type == "Road/track"
                                and subtype in ("Low Capacity Railway", "Broad Gauge Low Cap RR")):
                            extended = edge_sample(image, key, side, depth=78)
                            gauge = palette_gauge(strip)
                            if extended is None or gauge is None or not extended_rail_ties(extended, gauge):
                                subtype, reason = None, "Low-capacity rail or road needs review"
                        edge.pop("type_distance_margin")
                        edge.update(type_suggestion=subtype, broad_cnn_type=broad, broad_cnn_margin=broad_margin)
                        if reason is not None:
                            edge["review_reason"] = reason
                elif vertex_review and edge["suggestion"] == "No crossing" and vertex_crossing_score(strip) >= .65:
                    edge.update(suggestion="Deferred", review_reason="Possible crossing near vertex")
                reason = edge.get("review_reason")
                if (stroke_review and edge["suggestion"] in ("No crossing", "Deferred")
                        and reason in (None, "Crossing models disagree", "Low crossing model margin")):
                    note = crossing_stroke_review(strip, allow_bend=reason == "Crossing models disagree")
                    if note and (reason is not None or note == "Possible dashed crossing"):
                        edge.update(suggestion="Deferred", review_reason=note)
                elif stroke_review and edge["suggestion"] == "Crossing" and edge.get("type_suggestion") == "Rail":
                    if crossing_stroke_review(strip) == "Possible dashed crossing":
                        edge.pop("type_suggestion")
                        edge.pop("type_distance_margin", None)
                        edge.update(suggestion="Deferred", review_reason="Dashed ink conflicts with railway suggestion")
                row["edges"].append(edge)
            suggestions.append(row)
        del image
    report = {"status": "review_required", "hexes": suggestions}
    if crossing_cnn is not None:
        report["crossing_cnn"] = str(crossing_cnn)
        report["crossing_cnn_sha256"] = crossing_digest
    if vertex_review:
        report["vertex_review"] = True
    if coastal_review:
        report["coastal_review"] = True
    if stroke_review:
        report["stroke_review"] = True
    if ferry_review:
        report["ferry_review"] = True
    if lettering_cnn is not None:
        report["lettering_cnn"] = str(lettering_cnn)
        report["lettering_cnn_sha256"] = sha256(lettering_cnn.read_bytes()).hexdigest()
    if rail_detail is not None:
        report["rail_detail"] = [{"path": str(path), "sha256": sha256(path.read_bytes()).hexdigest()}
                                 for path in rail_detail]
    if rail_tie_review:
        report["rail_tie_review"] = True
    with (output / "proposals.json").open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2)
    print(f"Wrote review suggestions for {len(suggestions)} hexes.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("prepare", "score", "fit", "propose", "unfinished"))
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--labels", type=Path, help="Optional external visual labels for scoring.")
    parser.add_argument("--lake-holdout-board", choices=("Map 8", "Map 9", "Map 12"),
                        help="Include a separate board for a visually labeled lake check.")
    parser.add_argument("--edge-seeds", type=Path, help="Additional hex keys whose six edges should be reviewed.")
    parser.add_argument("--targets", type=Path, help="JSON list of hex keys to propose labels for.")
    parser.add_argument("--board", choices=sorted(barbarossa_grids), help="Board to export with unfinished.")
    parser.add_argument("--texture-files", type=Path, nargs=2, metavar=("SYMBOL_MODEL", "REJECTION_GATE"),
                        help="Optionally include the existing Clear, Steppe, and Swamp pilot.")
    parser.add_argument("--crossing-cnn", type=Path, help="Require CNN agreement for crossing suggestions.")
    parser.add_argument("--vertex-review", action="store_true",
                        help="Experimentally flag possible missed crossings near a hex vertex.")
    parser.add_argument("--coastal-review", action="store_true",
                        help="Experimentally flag crossing suggestions that resemble water artwork.")
    parser.add_argument("--stroke-review", action="store_true",
                        help="Flag otherwise missed continuous, dashed or bent strokes for manual review.")
    parser.add_argument("--lettering-cnn", type=Path,
                        help="Defer positive suggestions that disagree with the lettering-trained CNN.")
    parser.add_argument("--ferry-review", action="store_true",
                        help="Flag possible dotted ferry crossings for manual review.")
    parser.add_argument("--rail-detail", nargs=2, type=Path, metavar=("ROAD_RAIL_CNN", "CAPACITY_CNN"),
                        help="Experimentally suggest exact rail subtypes, with disagreement sent to review.")
    parser.add_argument("--rail-tie-review", action="store_true",
                        help="Review disputed low-capacity rail suggestions without visible ties.")
    args = parser.parse_args()
    if args.command == "prepare":
        if args.targets and (args.lake_holdout_board or args.edge_seeds):
            parser.error("Use --targets by itself or prepare the pilot with --lake-holdout-board and --edge-seeds.")
        prepare(args.output, args.lake_holdout_board, args.edge_seeds, args.targets)
    elif args.command == "score":
        score(args.output, args.labels)
    elif args.command == "fit":
        fit(args.output, args.labels)
    elif args.command == "unfinished":
        if args.board is None:
            parser.error("unfinished needs --board")
        unfinished_targets(args.output, args.board)
    elif args.targets is None:
        parser.error("propose needs --targets")
    else:
        propose(args.output, args.targets, args.texture_files, args.crossing_cnn,
                args.vertex_review, args.coastal_review, lettering_cnn=args.lettering_cnn,
                ferry_review=args.ferry_review, rail_detail=args.rail_detail,
                rail_tie_review=args.rail_tie_review, stroke_review=args.stroke_review)


if __name__ == "__main__":
    main()
