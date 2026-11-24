import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from collections import defaultdict
import json
import math
from pathlib import Path
import numpy as np

from PySide6.QtGui import QImage, QImageReader
from PySide6.QtWidgets import QApplication

from maps.campaign_grid_definitions import barbarossa_grids
from maps.hex_model import hex_center, hex_vertices


def extract_hex_rgb_and_mask(image, grid, col, row):
    cx, cy = hex_center(grid, col, row)
    vertices = hex_vertices(grid, cx, cy)
    x0 = max(0, math.floor(min(x for x, y in vertices)))
    y0 = max(0, math.floor(min(y for x, y in vertices)))
    x1 = min(image.width(), math.ceil(max(x for x, y in vertices)))
    y1 = min(image.height(), math.ceil(max(y for x, y in vertices)))
    if x1 - x0 < 30 or y1 - y0 < 30:
        return None, None

    # Keep explicit reference to QImage before reading bits!
    sub = image.copy(x0, y0, x1 - x0, y1 - y0)
    rgb_img = sub.convertToFormat(QImage.Format.Format_RGB888)
    h, w = rgb_img.height(), rgb_img.width()
    ptr = rgb_img.constBits()
    arr = np.frombuffer(ptr, np.uint8).reshape(h, rgb_img.bytesPerLine())[:, :w * 3].reshape(h, w, 3).copy()

    yy, xx = np.mgrid[y0:y1, x0:x1]
    xx = xx + 0.5
    yy = yy + 0.5

    # 84% inset polygon to exclude hexside grid lines
    mask = np.ones((h, w), dtype=bool)
    for i, (vx, vy) in enumerate(vertices):
        ix = cx + (vx - cx) * 0.84
        iy = cy + (vy - cy) * 0.84
        nvx, nvy = vertices[(i + 1) % 6]
        nix = cx + (nvx - cx) * 0.84
        niy = cy + (nvy - cy) * 0.84
        mask &= ((nix - ix) * (yy - iy) - (niy - iy) * (xx - ix)) >= -1e-7

    # Exclude top printed hex number area (top 22% of hex height) and center dot (r=5px)
    hex_h = max(1.0, float(y1 - y0))
    mask &= (yy > (y0 + 0.22 * hex_h))
    mask &= (((xx - cx) ** 2 + (yy - cy) ** 2) > 25.0)
    return arr, mask


def analyze_hex(arr, mask):
    if arr is None or mask.sum() < 100:
        return None

    f_arr = arr.astype(np.float32)
    pix = f_arr[mask]
    r, g, b = pix[:, 0], pix[:, 1], pix[:, 2]
    gray = pix.mean(axis=1)

    # 1. Background color quantiles (excluding dark ink/symbols)
    bg_sel = gray > np.quantile(gray, 0.25)
    r_med = float(np.median(r[bg_sel]))
    g_med = float(np.median(g[bg_sel]))
    b_med = float(np.median(b[bg_sel]))

    # 2. Local background subtraction (box filter radius 4 -> 9x9 window) to isolate printed marks
    # Pad f_arr mean gray
    gray_2d = f_arr.mean(axis=2)
    pad = 4
    padded = np.pad(gray_2d, pad, mode="edge")
    # Fast 9x9 local mean via cumulative sum
    cs_y = np.cumsum(padded, axis=0)
    cs_y = cs_y[8:, :] - np.vstack([np.zeros((1, padded.shape[1])), cs_y[:-9, :]])
    cs_x = np.cumsum(cs_y, axis=1)
    local_bg = (cs_x[:, 8:] - np.hstack([np.zeros((cs_y.shape[0], 1)), cs_x[:, :-9]])) / 81.0

    # Ink contrast: how much darker a pixel is than its 9x9 neighborhood
    ink_diff = (local_bg - gray_2d) * mask
    # Medium contrast marks (tufts, reeds, tree outlines: 12..55 darker than local background)
    tuft_marks = (ink_diff > 10.0) & (ink_diff < 65.0) & (gray_2d > 65.0) & mask

    # Measure horizontal vs vertical run lengths of medium-contrast marks
    h_runs, v_runs = [], []
    for row_slice in tuft_marks:
        if not row_slice.any():
            continue
        edges = np.diff(np.r_[False, row_slice, False].astype(np.int8))
        h_runs.extend((np.where(edges == -1)[0] - np.where(edges == 1)[0]).tolist())
    for col_slice in tuft_marks.T:
        if not col_slice.any():
            continue
        edges = np.diff(np.r_[False, col_slice, False].astype(np.int8))
        v_runs.extend((np.where(edges == -1)[0] - np.where(edges == 1)[0]).tolist())

    n_pix = float(mask.sum())
    short_h_runs = sum(1 <= x <= 4 for x in h_runs) / n_pix * 1000.0
    med_h_runs = sum(5 <= x <= 14 for x in h_runs) / n_pix * 1000.0
    short_v_runs = sum(1 <= x <= 4 for x in v_runs) / n_pix * 1000.0

    # Quadrant distribution of marks (true terrain patterns appear in >= 3 of 4 quadrants;
    # a single text label or road only hits 1-2 quadrants)
    ys, xs = np.where(mask)
    mid_y, mid_x = np.median(ys), np.median(xs)
    q_densities = []
    for qm in [
        (ys < mid_y) & (xs < mid_x),
        (ys < mid_y) & (xs >= mid_x),
        (ys >= mid_y) & (xs < mid_x),
        (ys >= mid_y) & (xs >= mid_x),
    ]:
        if qm.sum() > 20:
            q_densities.append(float(tuft_marks[ys[qm], xs[qm]].mean()))
    q_min2 = float( sorted(q_densities)[1] ) if len(q_densities) == 4 else 0.0

    # Water / Woods / Relief pixel fractions
    water_frac = float(((b > r + 10) & (b > g - 10) & (b > 135)).sum() / n_pix)
    woods_frac = float(((g > r + 5) & (g > b + 10) & (gray < 205)).sum() / n_pix)
    teal_swamp_frac = float(((b > r + 4) & (g > r + 6) & (gray > 110) & (gray < 200)).sum() / n_pix)

    return {
        "r_med": round(r_med, 1),
        "g_med": round(g_med, 1),
        "b_med": round(b_med, 1),
        "rg_diff": round(r_med - g_med, 1),
        "gb_diff": round(g_med - b_med, 1),
        "water_frac": round(water_frac, 3),
        "woods_frac": round(woods_frac, 3),
        "teal_swamp_frac": round(teal_swamp_frac, 3),
        "short_h_runs": round(short_h_runs, 2),
        "med_h_runs": round(med_h_runs, 2),
        "short_v_runs": round(short_v_runs, 2),
        "quadrant_2nd_min_density": round(q_min2, 4),
    }


def main():
    app = QApplication.instance() or QApplication([])
    QImageReader.setAllocationLimit(2048)

    # 1. Load the visually confirmed seed labels & audit proposals from audits/20261109/terrain
    audit_dir = Path("audits/20261109/terrain")
    seeds = []
    if (audit_dir / "seed_labels_pending_swamp.json").is_file():
        seeds.extend(json.loads((audit_dir / "seed_labels_pending_swamp.json").read_text(encoding="utf-8")))
    if (audit_dir / "audit_proposals.json").is_file():
        props = json.loads((audit_dir / "audit_proposals.json").read_text(encoding="utf-8"))
        for p in props.get("terrain_proposals", []):
            seeds.append({"key": p["key"], "label": p["proposed"][0]})
    if (audit_dir / "human_labels.json").is_file():
        for v in json.loads((audit_dir / "human_labels.json").read_text(encoding="utf-8")).values():
            if v.get("label") in ("Clear", "Steppe", "Swamp"):
                seeds.append({"key": v["key"], "label": v["label"]})

    # Also grab verified terrain from map_terrain.json
    terrain_data = json.loads(Path("map_terrain.json").read_text(encoding="utf-8"))["hexes"]
    by_class = defaultdict(list)
    for rec in terrain_data:
        p = rec["properties"]
        if p.get("review_status") == "Verified" and p.get("terrain"):
            label = " + ".join(p["terrain"])
            if len(by_class[label]) < 80:
                by_class[label].append(rec["key"])

    for s in seeds:
        by_class["AUDIT_" + s["label"]].append(s["key"])

    # Group by board so we load each map image only once
    board_requests = defaultdict(list)
    for label, keys in by_class.items():
        for k in keys:
            board_requests[k[0]].append((label, k))

    results = defaultdict(list)
    for board_id, items in board_requests.items():
        img = QImage("assets/maps/" + barbarossa_grids[board_id]["filename"])
        if img.isNull():
            continue
        regions = {r["name"]: r["grid"] for r in barbarossa_grids[board_id]["regions"]}
        for label, key in items:
            grid = regions.get(key[1])
            if not grid:
                continue
            arr, mask = extract_hex_rgb_and_mask(img, grid, key[2], key[3])
            feats = analyze_hex(arr, mask)
            if feats:
                results[label].append(feats)
        del img

    summary = {}
    for label, feat_list in sorted(results.items()):
        if not feat_list:
            continue
        k_names = list(feat_list[0].keys())
        summary[label] = {
            "count": len(feat_list),
            "median": {k: round(float(np.median([x[k] for x in feat_list])), 3) for k in k_names},
            "q25": {k: round(float(np.quantile([x[k] for x in feat_list], 0.25)), 3) for k in k_names},
            "q75": {k: round(float(np.quantile([x[k] for x in feat_list], 0.75)), 3) for k in k_names},
        }

    Path("symbol_calibration.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()