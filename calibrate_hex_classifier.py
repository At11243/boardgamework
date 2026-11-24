import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from collections import Counter, defaultdict
import json
import math
from pathlib import Path
import numpy as np

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QImage, QImageReader, QPolygonF
from PySide6.QtWidgets import QApplication

from maps.campaign_grid_definitions import barbarossa_grids
from maps.campaign_layout import barbarossa_boards
from maps.hex_model import hex_center, hex_vertices, is_playable_hex, nearest_hex, printed_hex_number


def get_hex_crop_and_mask(image, grid, cx, cy):
    vertices = hex_vertices(grid, cx, cy)
    x0 = max(0, math.floor(min(x for x, y in vertices)))
    y0 = max(0, math.floor(min(y for x, y in vertices)))
    x1 = min(image.width(), math.ceil(max(x for x, y in vertices)))
    y1 = min(image.height(), math.ceil(max(y for x, y in vertices)))
    if x1 - x0 < 20 or y1 - y0 < 20:
        return None, None

    crop = image.copy(x0, y0, x1 - x0, y1 - y0).convertToFormat(QImage.Format.Format_RGB888)
    h, w = crop.height(), crop.width()
    arr = np.frombuffer(crop.bits(), np.uint8).reshape(h, crop.bytesPerLine())[:, :w * 3].reshape(h, w, 3)

    yy, xx = np.mgrid[y0:y1, x0:x1]
    xx = xx + 0.5
    yy = yy + 0.5

    # Use 82% inset polygon to avoid hex grid lines and top printed hex numbers
    mask = np.ones((h, w), dtype=bool)
    for i, (vx, vy) in enumerate(vertices):
        ix = cx + (vx - cx) * 0.82
        iy = cy + (vy - cy) * 0.82
        nvx, nvy = vertices[(i + 1) % 6]
        nix = cx + (nvx - cx) * 0.82
        niy = cy + (nvy - cy) * 0.82
        mask &= ((nix - ix) * (yy - iy) - (niy - iy) * (xx - ix)) >= -1e-7

    # Also mask out the top 22% of the hex where the printed hex number sits,
    # and a 4px radius around the center dot
    top_y = cy - (cy - y0) * 0.55
    mask &= (yy > top_y)
    mask &= ((xx - cx) ** 2 + (yy - cy) ** 2) > 25.0

    return arr, mask


def extract_hex_features(arr, mask):
    pix = arr[mask].astype(np.float32)
    if len(pix) < 50:
        return None

    r, g, b = pix[:, 0], pix[:, 1], pix[:, 2]
    gray = pix.mean(axis=1)

    # Filter out black/dark ink (text, roads, rivers, center dot) to get pure base terrain palette
    non_ink = gray > 95.0
    if non_ink.sum() > 30:
        r_bg, g_bg, b_bg = r[non_ink], g[non_ink], b[non_ink]
    else:
        r_bg, g_bg, b_bg = r, g, b

    # Pixel category ratios on non-ink pixels
    n_total = float(len(pix))
    # Water / Lake / Sea blue: high blue relative to red
    water_mask = (b > r + 12) & (b > g - 8) & (b > 130)
    water_ratio = float(water_mask.sum() / n_total)

    # Woods green: distinctly green canopy
    woods_mask = (g > r + 6) & (g > b + 12) & (gray > 85) & (gray < 210)
    woods_ratio = float(woods_mask.sum() / n_total)

    # Steppe olive-tan swatch (~179, 184, 150): g >= r - 8, b noticeably lower than g, mid-tone
    steppe_mask = (
        (r > 150) & (r < 205)
        & (g > 155) & (g < 205)
        & (b > 125) & (b < 175)
        & ((g - r) > -10) & ((g - b) > 18)
    )
    steppe_ratio = float(steppe_mask.sum() / n_total)

    # Swamp teal/grey-green bog (~145, 170, 171): b >= r + 8 and g >= r + 8, cooler tone
    swamp_mask = (
        (r > 115) & (r < 175)
        & (g > 145) & (g < 195)
        & (b > 145) & (b < 195)
        & (b > r + 8) & (g > r + 8)
    )
    swamp_ratio = float(swamp_mask.sum() / n_total)

    # Clear open beige (~225, 223, 206): bright warm cream
    clear_mask = (r > 205) & (g > 200) & (b > 180) & (np.abs(r - g) < 15) & ((r - b) > 10)
    clear_ratio = float(clear_mask.sum() / n_total)

    # Hills / Mountain brown-tan relief: r > g + 10 and g > b + 12
    relief_mask = (r > g + 10) & (g > b + 12) & (r > 120) & (r < 215)
    relief_ratio = float(relief_mask.sum() / n_total)

    # Texture gradients (horizontal vs vertical micro-strokes for Steppe tufts vs Swamp reeds)
    gray_2d = arr.mean(axis=2)
    m_h = mask[:, 2:] & mask[:, :-2]
    m_v = mask[2:, :] & mask[:-2, :]
    h_grad = float(np.abs(gray_2d[:, 2:] - gray_2d[:, :-2])[m_h].mean()) if m_h.any() else 0.0
    v_grad = float(np.abs(gray_2d[2:, :] - gray_2d[:-2, :])[m_v].mean()) if m_v.any() else 0.0

    return {
        "r_med": float(np.median(r_bg)),
        "g_med": float(np.median(g_bg)),
        "b_med": float(np.median(b_bg)),
        "rg_diff": float(np.median(r_bg - g_bg)),
        "gb_diff": float(np.median(g_bg - b_bg)),
        "rb_diff": float(np.median(r_bg - b_bg)),
        "water_ratio": round(water_ratio, 4),
        "woods_ratio": round(woods_ratio, 4),
        "steppe_ratio": round(steppe_ratio, 4),
        "swamp_ratio": round(swamp_ratio, 4),
        "clear_ratio": round(clear_ratio, 4),
        "relief_ratio": round(relief_ratio, 4),
        "h_grad": round(h_grad, 3),
        "v_grad": round(v_grad, 3),
    }


def main():
    app = QApplication.instance() or QApplication([])
    QImageReader.setAllocationLimit(2048)

    terrain_data = json.loads(Path("map_terrain.json").read_text(encoding="utf-8"))["hexes"]
    saved_by_key = {tuple(rec["key"]): rec["properties"] for rec in terrain_data}

    print(f"Loaded {len(saved_by_key)} records from map_terrain.json")

    board_stats = {}
    class_feature_samples = defaultdict(list)

    for board_id, filename, *_ in barbarossa_boards:
        img_path = Path("assets/maps") / filename
        if not img_path.is_file():
            print(f"Missing {img_path}")
            continue
        image = QImage(str(img_path))
        w, h = image.width(), image.height()

        playable_count = 0
        verified_count = 0
        in_progress_count = 0
        unmapped_count = 0

        for region in barbarossa_grids[board_id]["regions"]:
            rname = region["name"]
            grid = region["grid"]
            poly = QPolygonF([QPointF(x, y) for x, y in region["boundary"]])

            # Scan grid bounds for this region
            xs = [x for x, y in region["boundary"]]
            ys = [y for x, y in region["boundary"]]
            min_x, max_x = max(0, min(xs)), min(w, max(xs))
            min_y, max_y = max(0, min(ys)), min(h, max(ys))

            # Estimate col/row range
            for col in range(-5, 130):
                for row in range(-5, 130):
                    cx, cy = hex_center(grid, col, row)
                    if not (min_x <= cx <= max_x and min_y <= cy <= max_y):
                        continue
                    if not poly.containsPoint(QPointF(cx, cy), Qt.FillRule.OddEvenFill):
                        continue
                    if not is_playable_hex(board_id, rname, col, row):
                        continue

                    playable_count += 1
                    key = (board_id, rname, col, row)
                    props = saved_by_key.get(key)
                    status = props.get("review_status") if props else None

                    if status == "Verified":
                        verified_count += 1
                        terr = tuple(sorted(props.get("terrain") or []))
                        # Sample up to 150 hexes per terrain combination for calibration
                        if len(class_feature_samples[terr]) < 150:
                            arr, mask = get_hex_crop_and_mask(image, grid, cx, cy)
                            if arr is not None:
                                feats = extract_hex_features(arr, mask)
                                if feats is not None:
                                    class_feature_samples[terr].append(feats)
                    elif status in ("In progress", "Suggested"):
                        in_progress_count += 1
                    else:
                        unmapped_count += 1

        board_stats[board_id] = {
            "playable_hexes_in_regions": playable_count,
            "verified": verified_count,
            "in_progress": in_progress_count,
            "unmapped": unmapped_count,
        }
        print(f"  {board_id:6s}: {playable_count:5d} playable | {verified_count:5d} Verified | {in_progress_count:4d} In progress | {unmapped_count:5d} Unmapped")
        del image

    # Summarize median feature profiles for each verified terrain class
    profiles = {}
    for terr, samples in sorted(class_feature_samples.items(), key=lambda x: -len(x[1])):
        if not samples:
            continue
        label = " + ".join(terr) if terr else "None"
        keys = list(samples[0].keys())
        profiles[label] = {
            "sample_count": len(samples),
            "medians": {k: round(float(np.median([s[k] for s in samples])), 3) for k in keys},
            "q25": {k: round(float(np.quantile([s[k] for s in samples], 0.25)), 3) for k in keys},
            "q75": {k: round(float(np.quantile([s[k] for s in samples], 0.75)), 3) for k in keys},
        }

    out = {
        "board_coverage": board_stats,
        "terrain_profiles": profiles,
    }
    Path("terrain_calibration_summary.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print("\nSaved terrain_calibration_summary.json!")


if __name__ == "__main__":
    main()