from datetime import datetime
from hashlib import sha256
import json
import math
from pathlib import Path
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile
import numpy as np

from PySide6.QtCore import QIODevice, QLockFile, QPointF, QSaveFile, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QImage,
    QImageReader,
    QKeySequence,
    QPainter,
    QPen,
    QPixmap,
    QPolygonF,
    QShortcut,
)
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from maps.campaign_grid_definitions import barbarossa_grids
from maps.campaign_layout import barbarossa_boards
from maps.artwork_symbols import (
    DARK_WATER, OPEN_WATER, WOODS_PAINT, blue_ink, coastal_land_mask, compact_lake_dots,
    hexside_river_candidate, port_symbol, settlement_symbol,
)
from maps.label_reader import read_map_names
from maps.mapping_fields import invalidate_terrain_component, terrain_component_verified
from maps.hex_model import (
    hex_center,
    hex_vertices,
    is_playable_hex,
    nearest_hex,
    nearest_hexside,
    printed_hex_number,
    shared_campaign_seam_key,
)
from maps.terrain_editor import port_types, presence_types, settlement_types, terrain_types

project_dir = Path(__file__).resolve().parent
UNFINISHED_REVIEW = 7

BOARD_ORIGINS = {bid: (ox, oy, w, h) for bid, _, ox, oy, w, h in barbarossa_boards}


def hex_campaign_geometry(key):
    bid, rname, col, row = key
    ox, oy, _, _ = BOARD_ORIGINS[bid]
    region = next(r for r in barbarossa_grids[bid]["regions"] if r["name"] == rname)
    lx, ly = hex_center(region["grid"], col, row)
    return region["grid"], ox + lx, oy + ly


def find_hex_at_campaign(cx, cy):
    for bid, _, ox, oy, w, h in barbarossa_boards:
        ix, iy = cx - ox, cy - oy
        if not (0 <= ix < w and 0 <= iy < h):
            continue
        for region in barbarossa_grids[bid]["regions"]:
            poly = QPolygonF([QPointF(x, y) for x, y in region["boundary"]])
            if not poly.containsPoint(QPointF(ix, iy), Qt.FillRule.OddEvenFill):
                continue
            col, row, _, _ = nearest_hex(region["grid"], ix, iy)
            if is_playable_hex(bid, region["name"], col, row):
                return (bid, region["name"], col, row)
    return None


def canonical_hex_key(key):
    grid, cx, cy = hex_campaign_geometry(key)
    key = tuple(key)
    shared = shared_campaign_seam_key(key)
    if shared is not None:
        return shared
    candidates = [key]
    for bid, _, ox, oy, w, h in barbarossa_boards:
        ix, iy = cx - ox, cy - oy
        if not (0 <= ix < w and 0 <= iy < h):
            continue
        for region in barbarossa_grids[bid]["regions"]:
            col, row, lx, ly = nearest_hex(region["grid"], ix, iy)
            tol = min(grid["dx"], grid["dy"], region["grid"]["dx"], region["grid"]["dy"]) * 0.05
            if ((lx - ix) ** 2 + (ly - iy) ** 2) ** 0.5 > tol:
                continue
            if not is_playable_hex(bid, region["name"], col, row):
                continue
            poly = QPolygonF([QPointF(x, y) for x, y in region["boundary"]])
            if poly.containsPoint(QPointF(lx, ly), Qt.FillRule.OddEvenFill):
                candidates.append((bid, region["name"], col, row))
    return min(candidates)

TRANSPORT_CHOICES = [
    "None",
    "Track",
    "Gravel Road",
    "Tarmac Road",
    "Low Capacity Railway",
    "High Capacity Railway",
    "Broad Gauge Low Cap RR",
    "Broad Gauge High Cap RR",
    "Ferry",
    "High Capacity Ferry",
]


def default_hexside_dict():
    return {
        "waterway": "None",
        "navigation": "Unknown",
        "border": "None",
        "escarpment": "Absent",
        "coastal_cliff": "Absent",
        "fortification": "None",
        "high_mountain": "Absent",
        "relief": "None",
        "higher_ground": "Unknown",
        "navigable_straight": "Unknown",
    }


def padded_crop(image, cx, cy, radius):
    """Extract a (2*radius x 2*radius) crop centered on (cx, cy), never cutting off board edges."""
    size = radius * 2
    canvas = QImage(size, size, QImage.Format.Format_RGB32)
    canvas.fill(QColor(235, 235, 235))

    src_x0 = round(cx - radius)
    src_y0 = round(cy - radius)

    dst_x0 = max(0, -src_x0)
    dst_y0 = max(0, -src_y0)
    copy_x0 = max(0, src_x0)
    copy_y0 = max(0, src_y0)

    copy_w = min(image.width() - copy_x0, size - dst_x0)
    copy_h = min(image.height() - copy_y0, size - dst_y0)

    if copy_w > 0 and copy_h > 0:
        sub = image.copy(copy_x0, copy_y0, copy_w, copy_h)
        painter = QPainter(canvas)
        painter.drawImage(dst_x0, dst_y0, sub)
        painter.end()

    return canvas, src_x0, src_y0


def board_cells(board, width, height):
    """Yield playable cells in the same geometry used by the rapid reviewer."""
    seen = set()
    for region in barbarossa_grids[board]["regions"]:
        name, grid = region["name"], region["grid"]
        polygon = QPolygonF([QPointF(*point) for point in region["boundary"]])
        bounds = polygon.boundingRect()
        for col in range(-2, 125):
            for row in range(-2, 125):
                x, y = hex_center(grid, col, row)
                if not (0 <= x <= width and 0 <= y <= height and bounds.contains(QPointF(x, y))):
                    continue
                if not polygon.containsPoint(QPointF(x, y), Qt.FillRule.OddEvenFill):
                    continue
                if not is_playable_hex(board, name, col, row):
                    continue
                key = canonical_hex_key((board, name, col, row))
                if key in seen:
                    continue
                seen.add(key)
                yield key, region, col, row, (x, y)


def detect_edge_crossings(f_arr, x0, y0, cx, cy, vertices):
    """Collect candidate rivers, transport links, and escarpments along six sides."""
    h, w, _ = f_arr.shape
    river_candidates = {}
    transport_sides = {}
    escarpment_sides = []

    for side in range(6):
        v1 = vertices[side]
        v2 = vertices[(side + 1) % 6]

        # Sample 35 points along the middle 66% of the hexside (avoiding vertex corners)
        ts = np.linspace(0.17, 0.83, 35)
        edge_x = v1[0] + ts * (v2[0] - v1[0])
        edge_y = v1[1] + ts * (v2[1] - v1[1])

        # Check straddling band: 95% (just inside) and 105% (just outside in neighbor hex)
        # A real road/railway crosses BOTH 95% and 105% at roughly the same position along the edge,
        # whereas a printed hex number only exists inside (<90%)!
        ix95 = np.clip((cx + (edge_x - cx) * 0.94 - x0).astype(int), 0, w - 1)
        iy95 = np.clip((cy + (edge_y - cy) * 0.94 - y0).astype(int), 0, h - 1)
        ix105 = np.clip((cx + (edge_x - cx) * 1.06 - x0).astype(int), 0, w - 1)
        iy105 = np.clip((cy + (edge_y - cy) * 1.06 - y0).astype(int), 0, h - 1)

        p95 = f_arr[iy95, ix95]
        p105 = f_arr[iy105, ix105]

        # Local background along this specific edge (median RGB of this edge)
        bg95 = np.median(p95, axis=0)
        bg105 = np.median(p105, axis=0)

        # 1. Railway check: sharp dark ink spike (at least 45 darker than the edge's own background)
        # present on BOTH the inside (94%) and outside (106%) of the hexside!
        dark95 = (bg95.mean() - p95.mean(axis=1)) > 48.0
        dark105 = (bg105.mean() - p105.mean(axis=1)) > 48.0
        # Narrow linear feature (1 to 6 sample points wide, not a wide dark mountain mass)
        if 1 <= dark95.sum() <= 6 and 1 <= dark105.sum() <= 6:
            # Check if aligned within 4 sample steps
            idx95 = np.where(dark95)[0]
            idx105 = np.where(dark105)[0]
            if np.min(np.abs(idx95[:, None] - idx105[None, :])) <= 4:
                transport_sides[str(side)] = "Low Capacity Railway"

        # 2. Road / Track check: sharp warm/red/brown/black narrow stroke that stands out
        # from the edge's own background (delta R-B or delta darkness) on BOTH 94% and 106%
        if str(side) not in transport_sides:
            rb95 = (p95[:, 0] - p95[:, 2]) - (bg95[0] - bg95[2])
            rb105 = (p105[:, 0] - p105[:, 2]) - (bg105[0] - bg105[2])
            road95 = (rb95 > 22.0) & (p95[:, 0] > 110)
            road105 = (rb105 > 22.0) & (p105[:, 0] > 110)
            if 1 <= road95.sum() <= 6 and 1 <= road105.sum() <= 6:
                idx95 = np.where(road95)[0]
                idx105 = np.where(road105)[0]
                if np.min(np.abs(idx95[:, None] - idx105[None, :])) <= 4:
                    transport_sides[str(side)] = "Gravel Road"

        # 3. Escarpment / High Mountain check: repeating dark tick bars along the edge (4+ separate ticks)
        if dark95.sum() >= 5:
            edges = np.diff(np.r_[False, dark95, False].astype(np.int8))
            num_ticks = (edges == 1).sum()
            if num_ticks >= 3:
                escarpment_sides.append(side)

        # Sample across the side normal. The grid itself can score black
        # even when a river is visible beside it on both banks.
        tx, ty = v2[0] - v1[0], v2[1] - v1[1]
        depth = np.arange(-20, 21)[:, None] / math.hypot(tx, ty)
        ex = np.rint(edge_x - x0 - depth * ty).astype(int)
        ey = np.rint(edge_y - y0 + depth * tx).astype(int)
        if ex.min() >= 0 and ey.min() >= 0 and ex.max() < w and ey.max() < h:
            width = hexside_river_candidate(f_arr[ey, ex], center=20)
            if width:
                river_candidates[str(side)] = width

    return river_candidates, transport_sides, escarpment_sides


def native_land_texture(pixels, rows, cols, *, coastal=False):
    """Recognize native ground colors and small texture marks."""
    clear = np.all(pixels == (197, 197, 162), axis=1)
    if clear.mean() >= .995 and not np.any(pixels[:, 2] > pixels[:, 0]):
        return "Clear"
    desert = np.all(pixels == (219, 205, 148), axis=1)
    if desert.mean() >= .72 and np.all(pixels == (150, 133, 116), axis=1).mean() >= .035:
        return "Stony Desert"
    if desert.mean() >= .90:
        return "Desert"
    sandy = np.all(pixels == (253, 242, 196), axis=1)
    if sandy.mean() >= .80:
        marsh_ink = (np.all(pixels == (242, 238, 190), axis=1)
                     | np.all(pixels == (217, 215, 174), axis=1))
        if marsh_ink.mean() >= .02:
            return "Salt Marsh"
        if not marsh_ink.any() or (coastal and marsh_ink.mean() < .002):
            return "Sandy Desert"
        return None
    steppe = np.all(pixels == (206, 204, 164), axis=1)
    plain = np.all(pixels == (197, 197, 162), axis=1)
    if (steppe | plain).mean() < .45:
        return None
    # Native grass colors differ from the gray ink and antialiasing on hex
    # numbers, roads and the heavy grid. Require marks in separate quadrants.
    grass = (np.all(pixels == (128, 140, 105), axis=1)
             | np.all(pixels == (114, 125, 91), axis=1)
             | np.all(pixels == (166, 175, 139), axis=1))
    quadrants = 2 * (rows[grass] >= np.median(rows)) + (cols[grass] >= np.median(cols))
    if np.count_nonzero(np.bincount(quadrants, minlength=4) >= 4) >= 2:
        return "Steppe"
    # Shore outlines can occupy much of a narrow patch of clear ground.
    if coastal and clear.mean() >= .84 and grass.sum() < 5 and (pixels[:, 2] > pixels[:, 0]).mean() < .025:
        return "Clear"
    return None


def analyze_hex_complete(image, grid, col, row):
    """Analyze whole-hex terrain, off-center settlements, rivers, roads, and escarpments."""
    cx, cy = hex_center(grid, col, row)
    vertices = hex_vertices(grid, cx, cy)
    pad_px = 23
    x0 = max(0, math.floor(min(x for x, y in vertices)) - pad_px)
    y0 = max(0, math.floor(min(y for x, y in vertices)) - pad_px)
    x1 = min(image.width(), math.ceil(max(x for x, y in vertices)) + pad_px)
    y1 = min(image.height(), math.ceil(max(y for x, y in vertices)) + pad_px)
    if x1 - x0 < 40 or y1 - y0 < 40:
        return None

    sub = image.copy(x0, y0, x1 - x0, y1 - y0)
    rgb_img = sub.convertToFormat(QImage.Format.Format_RGB888)
    h, w = rgb_img.height(), rgb_img.width()
    arr = (
        np.frombuffer(rgb_img.constBits(), np.uint8)
        .reshape(h, rgb_img.bytesPerLine())[:, : w * 3]
        .reshape(h, w, 3)
        .copy()
    )
    f_arr = arr.astype(np.float32)

    yy, xx = np.mgrid[y0:y1, x0:x1]
    xx = xx + 0.5
    yy = yy + 0.5

    poly_90 = np.ones((h, w), dtype=bool)
    poly_82 = np.ones((h, w), dtype=bool)
    poly_95 = np.ones((h, w), dtype=bool)
    for i, (vx, vy) in enumerate(vertices):
        nvx, nvy = vertices[(i + 1) % 6]
        for inset, m in ((0.90, poly_90), (0.82, poly_82), (0.95, poly_95)):
            ix, iy = cx + (vx - cx) * inset, cy + (vy - cy) * inset
            nix, niy = cx + (nvx - cx) * inset, cy + (nvy - cy) * inset
            m &= ((nix - ix) * (yy - iy) - (niy - iy) * (xx - ix)) >= -1e-7

    hex_top = min(y for x, y in vertices)
    hex_bot = max(y for x, y in vertices)
    hex_h = max(1.0, float(hex_bot - hex_top))
    not_hex_num = yy > (hex_top + 0.23 * hex_h)
    not_center_dot = ((xx - cx) ** 2 + (yy - cy) ** 2) > 25.0

    # 1. Check for printed ink that may need settlement review.
    scan_mask = poly_90 & not_hex_num & not_center_dot
    if scan_mask.sum() < 100:
        return None

    spix = f_arr[scan_mask]
    sr, sg, sb = spix[:, 0], spix[:, 1], spix[:, 2]
    sgray = spix.mean(axis=1)

    very_dark_count = int(((sgray < 65.0) & (np.ptp(spix, axis=1) < 40)).sum())
    urban_red_count = int(((sr > sb + 50) & (sr > sg + 25) & (sr > 165)).sum())
    bright_white_count = int(((sr > 238) & (sg > 238) & (sb > 235)).sum())

    has_settlement = (
        urban_red_count > 35
        or (bright_white_count > 25 and very_dark_count > 60)
        or very_dark_count > 190
    )

    # 2. Native terrain paint, excluding regular numbering and the center mark.
    t_mask = poly_82 & not_hex_num & not_center_dot
    tpix = f_arr[t_mask]
    if not len(tpix):
        return None

    open_water = np.all(tpix == OPEN_WATER, axis=1) | np.all(tpix == DARK_WATER, axis=1)
    water_frac = float(open_water.mean())
    port_candidate, port_location = port_symbol(arr, poly_95)
    port_marker = {"port_candidate": port_candidate,
                   "port_location": (port_location[0] + x0, port_location[1] + y0) if port_location else None}

    # 3. Classify Surface & Terrain
    coastal = water_frac >= .18
    ground_mask = coastal_land_mask(arr, poly_95) if coastal else t_mask
    if water_frac >= .75 and not ground_mask.any():
        return {
            "surface": "Water",
            "terrain": ["Lake/Sea"],
            "confidence": 0.99,
            "has_settlement": False,
            **port_marker,
            "river_candidates": {},
            "transport_sides": {},
            "escarpment_sides": [],
        }

    river_candidates, transport_sides, escarpment_sides = detect_edge_crossings(
        f_arr, x0, y0, cx, cy, vertices
    )
    settlement_candidate, settlement_location = settlement_symbol(arr, scan_mask)
    has_settlement = has_settlement or bool(settlement_candidate)
    surface = "Mixed land/water" if coastal else "Land"
    terrain = []
    ground = arr[ground_mask]
    if len(ground) >= 230:
        glacial_paint = (ground.min(axis=1) > 232) & (np.ptp(ground, axis=1) < 12)
        if glacial_paint.mean() >= .55:
            terrain.append("Glacier")
        else:
            for color, label, minimum in (
                ((119, 123, 79), "Mountain", .25),
                ((183, 173, 129), "Desert Hills", .30),
                ((153, 157, 111), "Hills", .25),
            ):
                if np.all(ground == color, axis=1).mean() >= minimum:
                    terrain.append(label)
                    break

        woods = np.all(ground == WOODS_PAINT[0], axis=1) | np.all(ground == WOODS_PAINT[1], axis=1)
        if woods.mean() >= .055:
            terrain.append("Woods")
        if np.all(ground == (113, 119, 51), axis=1).mean() >= .012:
            terrain.append("Swamp")
        if not terrain:
            ys, xs = np.where(ground_mask)
            texture = native_land_texture(ground, ys, xs, coastal=coastal)
            if texture:
                terrain.append(texture)

    lake_ink = t_mask & blue_ink(f_arr)
    if lake_ink.sum() >= 40:
        # Weather-zone blue can form compact shapes too. Require actual
        # water ink, or its printed color under the weather-zone tint.
        known_lake_ink = (np.all(arr == OPEN_WATER, axis=2)
                          | np.all(arr == (63, 137, 181), axis=2))
        if compact_lake_dots(lake_ink, known_ink=known_lake_ink) >= 2:
            terrain = [label for label in terrain if label != "Clear"]
            terrain.append("Lakes")

    is_clean_interior = (
        surface == "Land"
        and water_frac < 0.04
        and len(terrain) == 1
        and not has_settlement
        and not river_candidates
        and not escarpment_sides
        and not transport_sides
    )
    conf = 0.96 if is_clean_interior else 0.88 if terrain else 0.0

    return {
        "surface": surface,
        "terrain": terrain,
        "confidence": conf,
        "has_settlement": has_settlement,
        "settlement_candidate": settlement_candidate,
        "settlement_location": ((settlement_location[0] + x0, settlement_location[1] + y0)
                                if settlement_location else None),
        **port_marker,
        "river_candidates": river_candidates,
        "transport_sides": transport_sides,
        "escarpment_sides": escarpment_sides,
    }


def model_port_class(prediction):
    candidate = prediction.get("port_candidate")
    return candidate if candidate in port_types[2:] else None


class ClickableHexLabel(QLabel):
    """Allows clicking near any of the 6 hex edges to toggle the selected feature on that side."""
    side_clicked = Signal(int)

    def __init__(self):
        super().__init__()
        self.current_item = None
        self.current_radius = 220

    def mousePressEvent(self, event):
        if self.current_item is None or self.pixmap() is None:
            return
        pix = self.pixmap()
        ox = (self.width() - pix.width()) / 2
        oy = (self.height() - pix.height()) / 2
        px = event.position().x() - ox
        py = event.position().y() - oy
        if not (0 <= px < pix.width() and 0 <= py < pix.height()):
            return

        scale = (self.current_radius * 2) / pix.width()
        cx, cy = self.current_item["center"]
        img_x = cx - self.current_radius + px * scale
        img_y = cy - self.current_radius + py * scale
        side, _, _ = nearest_hexside(self.current_item["grid"], cx, cy, img_x, img_y)
        self.side_clicked.emit(side)


class HexGridCard(QWidget):
    clicked = Signal(int)

    def __init__(self, slot_idx, parent=None):
        super().__init__(parent)
        self.slot_idx = slot_idx
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        self.title = QLabel()
        self.title.setFont(QFont("Arial", 9, QFont.Weight.Bold))
        self.img_lbl = QLabel()
        self.img_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.terr_btn = QPushButton()
        self.terr_btn.clicked.connect(lambda: self.clicked.emit(self.slot_idx))
        layout.addWidget(self.title)
        layout.addWidget(self.img_lbl)
        layout.addWidget(self.terr_btn)

    def set_data(self, item, pixmap):
        self.title.setText(f"{item['ref']} ({item['pred']['surface']})")
        self.img_lbl.setPixmap(pixmap)
        t_str = " + ".join(item["pred"]["terrain"])
        self.terr_btn.setText(f"{t_str or 'Needs terrain review'} (Click to change)")
        color = "#1b5e20" if item["pred"]["confidence"] >= 0.95 else "#e65100"
        self.terr_btn.setStyleSheet(f"background-color: {color}; color: white; font-weight: bold;")


def priority_findings(data):
    """One stop per finding, with playable endpoints in saved order."""
    if data.get("status") != "review_required" or not isinstance(data.get("groups"), list):
        raise ValueError("Choose a grouped review action queue.")
    findings = []
    for group in sorted(data["groups"], key=lambda g: int(g["priority"])):
        for row in group["items"]:
            ends, refs = [], []
            for board, sector, col, line in (row["keys"] if "keys" in row else [row["key"]]):
                key = board, sector, col, line
                region = next((r for r in barbarossa_grids[board]["regions"] if r["name"] == sector), None)
                if region is None or type(col) is not int or type(line) is not int:
                    raise ValueError(f"Invalid queue location {key}")
                reference = f"{sector}:{printed_hex_number(region, col, line)}"
                refs.append(f"{board} {reference}")
                if is_playable_hex(*key):
                    grid = region["grid"]
                    ends.append(dict(key=key, ref=reference, grid=grid, center=hex_center(grid, col, line)))
            if not ends:
                raise ValueError(f"No playable endpoint for {refs}")
            notes = [f"Priority {group['priority']} · {group['category'].replace('_', ' ')}", " ↔ ".join(refs)]
            notes.extend(flag.replace("_", " ") for flag in row.get("flags", []))
            if row.get("types"):
                notes.append("Saved " + ", ".join(row["types"]))
            if "missing" in row:
                notes.append("Missing " + ", ".join(row["missing"]))
            if "visual" in row:
                notes.append(f"Saved {', '.join(row['saved'])} · visual {row['visual']} · graph {row['graph']}")
            for bank in row.get("sides", []):
                notes.append(f"Side {bank['side']} waterway {(bank.get('evidence') or {}).get('waterway', 'unrecorded')}")
            findings.append(dict(ends=ends, priority=int(group["priority"]), note=" | ".join(notes),
                                 refs=refs, prediction=row if group["category"] == "model_disagreement" else None))
    if not findings:
        raise ValueError("This queue contains no findings.")
    return findings


def record_model_review(path, finding, observed, queue_name):
    """Upsert an explicit artwork verdict for this crossing and prediction pair."""
    row = finding["prediction"]
    record = dict(locations=finding["refs"], **row, observed=observed, queue=queue_name,
                  reviewed_at=datetime.now().astimezone().isoformat(timespec="seconds"),
                  wrong_models=[m for m in ("visual", "graph") if row[m] != observed])
    def identity(entry):
        return sorted(map(tuple, entry["keys"])), entry["visual"], entry["graph"]
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = QLockFile(str(path) + ".lock")
    if not lock.tryLock(1000):
        raise OSError("Another reviewer is saving the model-error report. Try again.")
    try:
        doc = json.loads(path.read_bytes()) if path.exists() else {"format": "reviewed-transport-model-errors",
                                                                   "version": 1, "reviews": []}
        if doc.get("format") != "reviewed-transport-model-errors" or doc.get("version") != 1:
            raise ValueError("Unexpected model-error report format")
        doc["reviews"] = [e for e in doc["reviews"] if identity(e) != identity(record)] + [record]
        output = QSaveFile(str(path))
        payload = json.dumps(doc, indent=2, ensure_ascii=False).encode("utf-8")
        if not output.open(QIODevice.OpenModeFlag.WriteOnly) or output.write(payload) != len(payload) or not output.commit():
            raise OSError(output.errorString())
    finally:
        lock.unlock()
    return record


class RapidMapReviewer(QMainWindow):
    def __init__(self, *, assisted_review=False, blind_review=False):
        super().__init__()
        self.setWindowTitle("Campaign Wargame — Rapid Hex, Settlement, Road & Escarpment Classifier")
        self.resize(1380, 860)
        QImageReader.setAllocationLimit(2048)

        self.terrain_path = project_dir / "map_terrain.json"
        self.transport_path = project_dir / "map_transport.json"
        self.load_saved_terrain()
        self.load_saved_transport()

        self.action_findings = []
        self.current_board_id = None
        self.current_board_image = None
        self.queue = []
        self.model_proposals = {}
        self.campaign_review_loaded = False
        self.index = 0
        self.crop_radius = 220

        central = QWidget()
        self.setCentralWidget(central)
        root_layout = QVBoxLayout(central)

        # Top Toolbar
        top_bar = QHBoxLayout()
        root_layout.addLayout(top_bar)

        self.board_combo = QComboBox()
        for bid, *_ in barbarossa_boards:
            self.board_combo.addItem(bid)
        self.board_combo.setCurrentText("Map 5")
        top_bar.addWidget(QLabel("Board:"))
        top_bar.addWidget(self.board_combo)

        self.filter_combo = QComboBox()
        self.filter_combo.addItems([
            "Settlement and Port Candidates",
            "Road / Railway Candidates",
            "Escarpment / Cliff / Relief Candidates",
            "Remaining Ambiguous / Coastal / Multi-Terrain Hexes",
            "Steppe & Swamp Candidates",
            "All Unverified Land/Coastal Hexes",
            "All Hexes on Board (Including Verified - Search/Edit)",
            "Unfinished Terrain or Transport (Includes Water)",
        ])
        self.filter_combo.setCurrentIndex(UNFINISHED_REVIEW)
        self.filter_combo.currentIndexChanged.connect(self.rebuild_queue_from_cache)
        top_bar.addWidget(QLabel("Queue:"))
        top_bar.addWidget(self.filter_combo)

        self.jump_input = QLineEdit()
        self.jump_input.setPlaceholderText("Jump to hex (e.g. 0916)...")
        self.jump_input.setMaximumWidth(145)
        self.jump_input.returnPressed.connect(self.jump_to_hex_ref)
        top_bar.addWidget(self.jump_input)

        self.zoom_combo = QComboBox()
        self.zoom_combo.addItems(["Wide Context (220px)", "Medium (165px)", "Tight Hex (120px)"])
        self.zoom_combo.currentIndexChanged.connect(self.change_zoom)
        top_bar.addWidget(QLabel("Zoom:"))
        top_bar.addWidget(self.zoom_combo)

        self.scan_btn = QPushButton("1. Scan Board")
        self.scan_btn.setStyleSheet("font-weight: bold; padding: 5px;")
        self.scan_btn.clicked.connect(self.scan_selected_board)
        top_bar.addWidget(self.scan_btn)
        self.proposal_btn = QPushButton("Load Model Suggestions")
        self.proposal_btn.clicked.connect(self.load_model_proposals)

        self.bulk_btn = QPushButton("2. Save Terrain Suggestions")
        self.bulk_btn.setStyleSheet("background-color: #1565c0; color: white; font-weight: bold; padding: 5px;")
        self.bulk_btn.clicked.connect(self.bulk_save_board)
        top_bar.addWidget(self.bulk_btn)

        self.mode_btn = QPushButton("Switch to 20-Hex Grid Mode")
        self.mode_btn.setCheckable(True)
        self.mode_btn.toggled.connect(self.toggle_view_mode)
        top_bar.addWidget(self.mode_btn)
        self.mode_btn.setEnabled(False)
        self.bulk_btn.setEnabled(False)

        self.status_label = QLabel("Step 1: Select a Board and click '1. Scan Board' (or type a hex like 0916 to jump).")
        self.status_label.setFont(QFont("Arial", 11, QFont.Weight.Bold))
        self.status_label.setWordWrap(True)
        review_bar = QHBoxLayout()
        review_bar.addWidget(self.status_label, 1)
        review_bar.addWidget(self.proposal_btn)
        action_button = QPushButton("Load Priority Queue…")
        action_button.clicked.connect(self.choose_action_queue)
        review_bar.addWidget(action_button)
        self.priority_combo = QComboBox()
        self.priority_combo.activated.connect(lambda i: self.select_finding(self.priority_combo.itemData(i)))
        self.priority_combo.hide()
        review_bar.addWidget(self.priority_combo)
        self.endpoint_btn = QPushButton("Other endpoint")
        self.endpoint_btn.clicked.connect(lambda: self.select_finding(self.index, 1 - self.endpoint_index))
        self.endpoint_btn.hide()
        review_bar.addWidget(self.endpoint_btn)
        self.verdict_btn = QPushButton("Record model result…")
        self.verdict_btn.clicked.connect(self.review_model_result)
        self.verdict_btn.hide()
        review_bar.addWidget(self.verdict_btn)
        self.blind_review = blind_review
        self.proposal_btn.setVisible(not blind_review)
        self.assisted_review = assisted_review and not blind_review
        self.evidence_cache = None
        if self.assisted_review:
            evidence_button = QPushButton("Shared-edge evidence")
            evidence_button.clicked.connect(self.show_shared_edge_evidence)
            review_bar.addWidget(evidence_button)
        root_layout.addLayout(review_bar)

        self.stack = QStackedWidget()
        root_layout.addWidget(self.stack, 1)

        # --- PAGE 0: Single Hex Detailed View ---
        page0 = QWidget()
        p0_layout = QHBoxLayout(page0)
        left_col = QVBoxLayout()
        p0_layout.addLayout(left_col, 3)

        self.image_label = ClickableHexLabel()
        self.image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image_label.setMinimumSize(560, 560)
        self.image_label.side_clicked.connect(self.on_image_side_clicked)
        left_col.addWidget(self.image_label, 1)

        click_mode_bar = QHBoxLayout()
        left_col.addLayout(click_mode_bar)
        click_mode_bar.addWidget(QLabel("When clicking an edge (0..5) on the image, toggle:"))
        self.edge_click_action = QComboBox()
        self.edge_click_action.addItems([
            "Track",
            "Gravel Road",
            "Tarmac Road",
            "Low Capacity Railway",
            "High Capacity Railway",
            "Escarpment",
            "Coastal Cliff",
            "High Mountain",
            "Minor River",
            "Major River",
        ])
        click_mode_bar.addWidget(self.edge_click_action, 1)

        nav_bar = QHBoxLayout()
        left_col.addLayout(nav_bar)
        self.prev_btn = QPushButton("← Previous (PgUp)")
        self.next_btn = QPushButton("Skip / Next → (PgDown)")
        self.accept_btn = QPushButton("✓ Verify & Save Hex + Roads (Enter / F6)")
        self.accept_btn.setStyleSheet("background-color: #2e7d32; color: white; font-weight: bold; padding: 8px;")
        self.prev_btn.clicked.connect(lambda: self.move_queue(-1))
        self.next_btn.clicked.connect(lambda: self.move_queue(1))
        self.accept_btn.clicked.connect(self.accept_current_hex)
        nav_bar.addWidget(self.prev_btn)
        nav_bar.addWidget(self.next_btn)
        nav_bar.addWidget(self.accept_btn)
        component_bar = QHBoxLayout()
        left_col.addLayout(component_bar)
        self.accept_terrain_btn = QPushButton("Verify Terrain Only")
        self.accept_transport_btn = QPushButton("Verify Transport Only")
        self.accept_terrain_btn.clicked.connect(self.accept_terrain_component)
        self.accept_transport_btn.clicked.connect(self.accept_transport_component)
        self.accept_terrain_btn.setEnabled(False)
        self.accept_transport_btn.setEnabled(False)
        component_bar.addWidget(self.accept_terrain_btn)
        component_bar.addWidget(self.accept_transport_btn)

        # Right Column inside a ScrollArea
        right_scroll = QScrollArea()
        right_scroll.setWidgetResizable(True)
        right_widget = QWidget()
        right_col = QVBoxLayout(right_widget)
        right_scroll.setWidget(right_widget)
        p0_layout.addWidget(right_scroll, 2)

        form_group = QGroupBox("Hex Classification & Settlement")
        form = QFormLayout(form_group)
        right_col.addWidget(form_group)

        self.surface_combo = QComboBox()
        self.surface_combo.addItems(["Land", "Water", "Mixed land/water"])
        form.addRow("Surface:", self.surface_combo)

        self.settlement_type = QComboBox()
        self.settlement_type.addItems(settlement_types)
        form.addRow("Settlement Type:", self.settlement_type)

        self.settlement_name = QLineEdit()
        self.settlement_name.setPlaceholderText("Type town/city/POI name (or leave None)...")
        settlement_name_row = QHBoxLayout()
        settlement_name_row.addWidget(self.settlement_name)
        self.read_settlement_name_btn = QPushButton("Read Printed Name")
        self.read_settlement_name_btn.clicked.connect(lambda: self.read_current_name("settlement"))
        settlement_name_row.addWidget(self.read_settlement_name_btn)
        form.addRow("Settlement Name:", settlement_name_row)

        self.port_type = QComboBox()
        self.port_type.addItems(port_types)
        form.addRow("Port Class:", self.port_type)
        self.apply_port_btn = QPushButton("Use Port Suggestion")
        self.apply_port_btn.clicked.connect(self.apply_port_suggestion)
        self.apply_port_btn.setEnabled(False)
        form.addRow(self.apply_port_btn)

        port_name_row = QHBoxLayout()
        self.port_name = QLineEdit()
        port_name_row.addWidget(self.port_name)
        self.read_port_name_btn = QPushButton("Read Printed Name")
        self.read_port_name_btn.clicked.connect(lambda: self.read_current_name("port"))
        port_name_row.addWidget(self.read_port_name_btn)
        form.addRow("Port Name:", port_name_row)
        self.port_facilities, self.port_anchorage = QComboBox(), QComboBox()
        self.port_facilities.addItems(presence_types)
        self.port_anchorage.addItems(presence_types)
        self.port_naval_base_type, self.port_shipbuilding_capacity = QLineEdit(), QLineEdit()
        form.addRow("Port Facilities:", self.port_facilities)
        form.addRow("Anchorage:", self.port_anchorage)
        form.addRow("Naval Base Type:", self.port_naval_base_type)
        form.addRow("Shipbuilding Capacity:", self.port_shipbuilding_capacity)

        self.detected_info = QLabel()
        self.detected_info.setWordWrap(True)
        form.addRow("Auto-Detected:", self.detected_info)

        terrain_group = QGroupBox("Terrain Types (Clear is mutually exclusive)")
        t_grid = QGridLayout(terrain_group)
        self.terrain_checks = {}
        for idx, t_name in enumerate(terrain_types):
            cb = QCheckBox(t_name)
            self.terrain_checks[t_name] = cb
            t_grid.addWidget(cb, idx // 2, idx % 2)
        right_col.addWidget(terrain_group)
        self.apply_lakes_btn = QPushButton("Use Lakes Suggestion")
        self.apply_lakes_btn.clicked.connect(self.apply_lakes_suggestion)
        self.apply_lakes_btn.setEnabled(False)
        right_col.addWidget(self.apply_lakes_btn)

        # Hexsides (0..5) Editor including Transport (Road / Rail / Ferry)
        hexside_group = QGroupBox("Hexsides (0..5) — Roads/Rail, Rivers, Escarpments & Cliffs")
        hs_grid = QGridLayout(hexside_group)
        hs_grid.addWidget(QLabel("Side"), 0, 0)
        hs_grid.addWidget(QLabel("Road / Rail / Ferry"), 0, 1)
        hs_grid.addWidget(QLabel("Waterway"), 0, 2)
        hs_grid.addWidget(QLabel("Escarp"), 0, 3)
        hs_grid.addWidget(QLabel("Higher Side"), 0, 4)
        hs_grid.addWidget(QLabel("Cliff"), 0, 5)
        hs_grid.addWidget(QLabel("HighMtn"), 0, 6)

        self.side_controls = {}
        directions = ["0 (UR)", "1 (R)", "2 (LR)", "3 (LL)", "4 (L)", "5 (UL)"]
        for s in range(6):
            row_i = s + 1
            hs_grid.addWidget(QLabel(directions[s]), row_i, 0)

            tr_cb = QComboBox()
            tr_cb.addItems(TRANSPORT_CHOICES)
            hs_grid.addWidget(tr_cb, row_i, 1)

            w_cb = QComboBox()
            w_cb.addItems(["None", "Minor River", "Major River", "Canal", "Wadi"])
            hs_grid.addWidget(w_cb, row_i, 2)

            esc_cb = QCheckBox()
            hs_grid.addWidget(esc_cb, row_i, 3)

            hg_cb = QComboBox()
            hg_cb.addItems(["Unknown", "This hex", "Neighbor hex", "Level"])
            hs_grid.addWidget(hg_cb, row_i, 4)

            cliff_cb = QCheckBox()
            hs_grid.addWidget(cliff_cb, row_i, 5)

            hm_cb = QCheckBox()
            hs_grid.addWidget(hm_cb, row_i, 6)

            self.side_controls[str(s)] = {
                "transport": tr_cb,
                "waterway": w_cb,
                "escarpment": esc_cb,
                "higher_ground": hg_cb,
                "coastal_cliff": cliff_cb,
                "high_mountain": hm_cb,
            }

        clear_roads_btn = QPushButton("Clear All Roads/Rail on This Hex")
        clear_roads_btn.clicked.connect(self.clear_current_hex_roads)
        right_col.addWidget(hexside_group)
        right_col.addWidget(clear_roads_btn)
        right_col.addStretch()
        self.stack.addWidget(page0)

        # --- PAGE 1: 20-Hex Rapid Grid Mode ---
        page1 = QWidget()
        p1_layout = QVBoxLayout(page1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        grid_container = QWidget()
        self.grid_layout = QGridLayout(grid_container)
        self.grid_cards = []
        for i in range(20):
            card = HexGridCard(i)
            card.clicked.connect(self.cycle_card_terrain)
            self.grid_cards.append(card)
            self.grid_layout.addWidget(card, i // 5, i % 5)
        scroll.setWidget(grid_container)
        p1_layout.addWidget(scroll, 1)

        grid_nav = QHBoxLayout()
        p1_layout.addLayout(grid_nav)
        prev_page_btn = QPushButton("← Previous 20 Hexes")
        next_page_btn = QPushButton("Skip to Next 20 Hexes →")
        verify_page_btn = QPushButton("Save Terrain Review (F6)")
        verify_page_btn.setStyleSheet("background-color: #2e7d32; color: white; font-weight: bold; padding: 10px;")
        prev_page_btn.clicked.connect(lambda: self.move_queue(-20))
        next_page_btn.clicked.connect(lambda: self.move_queue(20))
        verify_page_btn.clicked.connect(self.accept_grid_page)
        grid_nav.addWidget(prev_page_btn)
        grid_nav.addWidget(next_page_btn)
        grid_nav.addWidget(verify_page_btn)
        self.stack.addWidget(page1)

        QShortcut(QKeySequence("Return"), self).activated.connect(self.on_enter_pressed)
        QShortcut(QKeySequence("F6"), self).activated.connect(self.on_f6_pressed)
        QShortcut(QKeySequence("PgUp"), self).activated.connect(
            lambda: self.move_queue(-20 if self.mode_btn.isChecked() else -1)
        )
        QShortcut(QKeySequence("PgDown"), self).activated.connect(
            lambda: self.move_queue(20 if self.mode_btn.isChecked() else 1)
        )

    def clear_current_hex_roads(self):
        for s in range(6):
            control = self.side_controls[str(s)]["transport"]
            if control.isEnabled():
                control.setCurrentText("None")

    def on_image_side_clicked(self, side):
        ctrl = self.side_controls[str(side)]
        action = self.edge_click_action.currentText()
        if not ctrl["transport" if action in TRANSPORT_CHOICES else "waterway"].isEnabled():
            return
        if action in TRANSPORT_CHOICES:
            curr = ctrl["transport"].currentText()
            new_val = "None" if curr == action else action
            ctrl["transport"].setCurrentText(new_val)
            self.status_label.setText(f"Side {side}: Set Transport -> {new_val}")
        elif action == "Escarpment":
            now_checked = not ctrl["escarpment"].isChecked()
            ctrl["escarpment"].setChecked(now_checked)
            if now_checked and ctrl["higher_ground"].currentText() == "Unknown":
                ctrl["higher_ground"].setCurrentText("This hex")
            self.status_label.setText(f"Side {side}: Toggled Escarpment -> {'Present' if now_checked else 'Absent'}")
        elif action == "Coastal Cliff":
            now_checked = not ctrl["coastal_cliff"].isChecked()
            ctrl["coastal_cliff"].setChecked(now_checked)
            self.status_label.setText(f"Side {side}: Toggled Coastal Cliff -> {'Present' if now_checked else 'Absent'}")
        elif action == "High Mountain":
            now_checked = not ctrl["high_mountain"].isChecked()
            ctrl["high_mountain"].setChecked(now_checked)
            self.status_label.setText(f"Side {side}: Toggled High Mountain -> {'Present' if now_checked else 'Absent'}")
        elif action in ("Minor River", "Major River"):
            curr = ctrl["waterway"].currentText()
            new_val = "None" if curr == action else action
            ctrl["waterway"].setCurrentText(new_val)
            self.status_label.setText(f"Side {side}: Set Waterway -> {new_val}")

    def jump_to_hex_ref(self):
        query = self.jump_input.text().strip().upper()
        if not query:
            return
        if not getattr(self, "all_board_predictions", None):
            self.scan_selected_board()

        for idx, item in enumerate(self.queue):
            if query in item["ref"].upper():
                self.index = idx
                self.refresh_view()
                return

        self.filter_combo.setCurrentIndex(6)  # All Hexes on Board
        for idx, item in enumerate(self.queue):
            if query in item["ref"].upper():
                self.index = idx
                self.refresh_view()
                return
        QMessageBox.information(self, "Hex Not Found", f"Could not find hex matching '{query}' on {self.current_board_id}.")

    def change_zoom(self, idx):
        self.crop_radius = [220, 165, 120][idx]
        self.refresh_view()

    def toggle_view_mode(self, grid_mode):
        self.stack.setCurrentIndex(1 if grid_mode else 0)
        self.mode_btn.setText("Switch to Single-Hex View" if grid_mode else "Switch to 20-Hex Grid Mode")
        self.refresh_view()

    def on_enter_pressed(self):
        if not self.mode_btn.isChecked() and not self.jump_input.hasFocus():
            self.accept_current_hex()

    def on_f6_pressed(self):
        if self.mode_btn.isChecked():
            self.accept_grid_page()
        else:
            self.accept_current_hex()

    def load_saved_terrain(self):
        self.terrain_metadata = {}
        self.terrain_record_extras = {}
        self.saved_records = {}
        if self.terrain_path.is_file():
            raw = json.loads(self.terrain_path.read_text(encoding="utf-8"))
            self.terrain_metadata = {key: value for key, value in raw.items() if key != "hexes"}
            for r in raw.get("hexes", []):
                k = tuple(r["key"])
                self.saved_records[k] = r["properties"]
                self.terrain_record_extras[k] = {key: value for key, value in r.items()
                                                 if key not in ("key", "properties")}

    def load_saved_transport(self):
        self.transport_metadata = {}
        self.transport_connections = []
        if self.transport_path.is_file():
            raw = json.loads(self.transport_path.read_text(encoding="utf-8"))
            self.transport_metadata = {key: value for key, value in raw.items() if key != "connections"}
            self.transport_connections = list(raw.get("connections", []))

    def get_saved_transport_for_hex(self, key):
        """Return dict of {side_str: transport_type} for this hex from map_transport.json."""
        k_list = list(key)
        result = {}
        for conn in self.transport_connections:
            if conn.get("source_key") == k_list:
                result[str(conn["source_side"])] = conn["type"]
            elif conn.get("target_key") == k_list:
                result[str(conn["target_side"])] = conn["type"]
        return result

    def update_saved_transport_for_hex(self, item):
        key = item["key"]
        k_list = list(key)
        ox, oy, _, _ = BOARD_ORIGINS[key[0]]
        cx, cy = ox + item["center"][0], oy + item["center"][1]
        verts = hex_vertices(item["grid"], cx, cy)

        existing = self.get_saved_transport_for_hex(key)
        changed = {s for s in range(6)
                   if self.side_controls[str(s)]["transport"].currentText() != existing.get(str(s), "None")}
        if not changed:
            return
        new_conns = [
            c for c in self.transport_connections
            if not ((c.get("source_key") == k_list and c.get("source_side") in changed)
                    or (c.get("target_key") == k_list and c.get("target_side") in changed))
        ]

        for s in sorted(changed):
            t_type = self.side_controls[str(s)]["transport"].currentText()
            if t_type == "None":
                continue
            v1, v2 = verts[s], verts[(s + 1) % 6]
            tx, ty = v1[0] + v2[0] - cx, v1[1] + v2[1] - cy
            found = find_hex_at_campaign(tx, ty)
            if found is None:
                raise ValueError(f"Transport side {s} has no calibrated neighboring hex.")
            nkey = canonical_hex_key(found)
            if nkey == key:
                raise ValueError(f"Transport side {s} resolves to the selected hex.")
            ngrid, ncx, ncy = hex_campaign_geometry(nkey)
            opp_side, _, _ = nearest_hexside(ngrid, ncx, ncy, cx, cy)
            new_conns.append({
                "source_key": k_list,
                "source_side": s,
                "target_key": list(nkey),
                "target_side": opp_side,
                "type": t_type,
            })

        self.transport_connections = new_conns

    def choose_action_queue(self):
        default = project_dir / "audits/edge_transport_net/rapid_review_queue.json"
        filename, _ = QFileDialog.getOpenFileName(self, "Load priority review queue", str(default), "JSON (*.json)")
        if filename:
            self.load_action_queue(filename)

    def set_queue_controls(self, active):
        self.verdict_btn.hide()
        for control in (self.filter_combo, self.jump_input, self.proposal_btn):
            control.setEnabled(not active)
        self.endpoint_btn.hide()
        if active:
            self.mode_btn.setEnabled(False)
            self.bulk_btn.setEnabled(False)
        self.priority_combo.setVisible(active)

    def load_action_queue(self, filename):
        try:
            findings = priority_findings(json.loads(Path(filename).read_text(encoding="utf-8-sig")))
        except (AttributeError, KeyError, TypeError, ValueError, OSError) as error:
            QMessageBox.warning(self, "Priority queue", str(error))
            return
        self.mode_btn.setChecked(False)
        self.filter_combo.setCurrentIndex(6)
        self.all_board_predictions = []
        self.action_findings = findings
        self.action_queue_name = Path(filename).name
        self.queue = [f["ends"][0] for f in findings]
        self.priority_combo.clear()
        for i, finding in enumerate(findings):
            if i == 0 or finding["priority"] != findings[i-1]["priority"]:
                self.priority_combo.addItem(f"Priority {finding['priority']}", i)
        self.set_queue_controls(True)
        self.select_finding(0)

    def select_finding(self, index, endpoint=0):
        finding = self.action_findings[index]
        item = finding["ends"][endpoint]
        board, _, col, row = item["key"]
        if self.current_board_id != board or self.current_board_image is None:
            path = project_dir / "assets/maps" / barbarossa_grids[board]["filename"]
            image = QImage(str(path))
            if image.isNull():
                self.queue = []
                self.action_findings = []
                self.set_queue_controls(False)
                self.refresh_view()
                QMessageBox.warning(self, "Priority queue", f"Cannot open {path}")
                return
            self.current_board_id, self.current_board_image = board, image
        self.board_combo.setCurrentText(board)
        if "pred" not in item:
            item["pred"] = analyze_hex_complete(self.current_board_image, item["grid"], col, row) or dict(
                terrain=[], surface="Land", has_settlement=False, escarpment_sides={}, transport_sides={})
        self.index, self.endpoint_index = index, endpoint
        self.priority_combo.setCurrentText(f"Priority {finding['priority']}")
        self.queue[index] = item
        self.endpoint_btn.setVisible(len(finding["ends"]) == 2)
        self.verdict_btn.setVisible(finding["prediction"] is not None)
        self.refresh_view()

    def review_model_result(self):
        finding = self.action_findings[self.index]
        row = finding["prediction"]
        choices = list(dict.fromkeys([row["visual"], row["graph"], *TRANSPORT_CHOICES, "Metalled Road"]))
        observed, ok = QInputDialog.getItem(self, "Record artwork review",
            "Which transport type is printed on this crossing? Choose None for no crossing.",
            ["Select observed type", *choices], 0, False)
        if not ok or observed not in choices:
            return
        try:
            record = record_model_review(project_dir / "audits/edge_transport_net/neon_model_errors.json",
                                        finding, observed, self.action_queue_name)
        except (KeyError, TypeError, ValueError, OSError) as error:
            QMessageBox.warning(self, "Model review", str(error))
            return
        self.status_label.setText("Recorded for Neon: " + ", ".join(record["wrong_models"])
                                  + " model error at " + " ↔ ".join(finding["refs"]))

    def load_model_proposals(self):
        if self.blind_review:
            return
        campaign_batches = project_dir / "map_batches"
        start_dir = campaign_batches if campaign_batches.is_dir() else project_dir / "tmp"
        filename, _ = QFileDialog.getOpenFileName(self, "Load model suggestions", str(start_dir), "JSON (*.json)")
        if not filename:
            return
        try:
            data = json.loads(Path(filename).read_text(encoding="utf-8"))
            if data.get("status") != "review_required":
                raise ValueError("Select a campaign review queue or map vision proposals file.")
            if data.get("dino_crossing_review") == 1:
                for field, path in (("terrain_sha256", self.terrain_path), ("transport_sha256", self.transport_path)):
                    if sha256(path.read_bytes()).hexdigest() != data[field]:
                        raise ValueError("DINO suggestions refer to an older map save. Load a new review queue.")
            proposals = {tuple(row["key"]): row for row in data["hexes"]}
        except (OSError, TypeError, KeyError, ValueError) as error:
            QMessageBox.warning(self, "Model suggestions", str(error))
            return
        self.model_proposals = proposals
        self.campaign_review_loaded = data.get("campaign_review") == 1
        if self.campaign_review_loaded and self.filter_combo.currentIndex() == UNFINISHED_REVIEW:
            self.rebuild_queue_from_cache()
        else:
            self.refresh_view()

    def apply_lakes_suggestion(self):
        if self.apply_lakes_btn.isEnabled() and self.queue:
            self.terrain_checks["Lakes"].setChecked(True)
            self.terrain_checks["Clear"].setChecked(False)

    def create_backup_if_needed(self):
        if getattr(self, "_backed_up_session", False):
            return
        bdir = project_dir / "mapping_backups"
        bdir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        zpath = bdir / f"before-rapid-classifier-{stamp}.zip"
        with ZipFile(zpath, "w", compression=ZIP_DEFLATED) as zf:
            if self.terrain_path.is_file():
                zf.writestr("map_terrain.json", self.terrain_path.read_bytes())
            if self.transport_path.is_file():
                zf.writestr("map_transport.json", self.transport_path.read_bytes())
        self._backed_up_session = True

    def write_all_records(self):
        self.create_backup_if_needed()
        tmp = self.terrain_path.with_name("map_terrain.json.tmp")
        data = {
            "format": "tsww-barbarossa-map-terrain",
            "version": 1,
            **self.terrain_metadata,
            "hexes": [
                {**self.terrain_record_extras.get(k, {}), "key": list(k), "properties": v}
                for k, v in self.saved_records.items()
            ],
        }
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.terrain_path)

        tmp_tr = self.transport_path.with_name("map_transport.json.tmp")
        tr_data = {
            "format": "tsww-barbarossa-transport",
            "version": 1,
            **self.transport_metadata,
            "connections": self.transport_connections,
        }
        tmp_tr.write_text(json.dumps(tr_data, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp_tr.replace(self.transport_path)

    def scan_selected_board(self):
        bid = self.board_combo.currentText()
        fname = barbarossa_grids[bid]["filename"]
        img_path = project_dir / "assets" / "maps" / fname
        if not img_path.is_file():
            QMessageBox.warning(self, "Missing Map", f"Cannot find {img_path}")
            return

        self.status_label.setText(f"Scanning {bid} ({fname})... please wait ~3 seconds...")
        QApplication.processEvents()

        self.current_board_id = bid
        self.current_board_image = QImage(str(img_path))
        self.action_findings = []
        self.set_queue_controls(False)
        w, h = self.current_board_image.width(), self.current_board_image.height()

        self.all_board_predictions = []
        for key, region, col, row, center in board_cells(bid, w, h):
            grid = region["grid"]
            pred = analyze_hex_complete(self.current_board_image, grid, col, row)
            if pred:
                self.all_board_predictions.append({
                    "key": key,
                    "ref": f"{region['name']}:{printed_hex_number(region, col, row)}",
                    "grid": grid,
                    "center": center,
                    "pred": pred,
                })

        self.rebuild_queue_from_cache()

    def rebuild_queue_from_cache(self):
        mode = self.filter_combo.currentIndex()
        self.mode_btn.setEnabled(mode != UNFINISHED_REVIEW)
        self.bulk_btn.setEnabled(mode != UNFINISHED_REVIEW)
        if mode == UNFINISHED_REVIEW and self.mode_btn.isChecked():
            self.mode_btn.setChecked(False)
        if not getattr(self, "all_board_predictions", None):
            return
        self.queue = []
        for item in self.all_board_predictions:
            saved = self.saved_records.get(item["key"], {})
            is_ver = saved.get("review_status") == "Verified"
            if mode == UNFINISHED_REVIEW and is_ver and saved.get("transport_review_status") == "Verified":
                continue
            if mode not in (6, UNFINISHED_REVIEW) and is_ver:
                continue
            pred = item["pred"]
            if mode == 0 and not (pred["has_settlement"] or pred.get("port_candidate")):
                continue
            if mode == 1 and not pred["transport_sides"]:
                continue
            if mode == 2 and not pred["escarpment_sides"]:
                continue
            if mode == 3 and (pred["confidence"] >= 0.95 or pred["surface"] == "Water"):
                continue
            if mode == 4 and not any(x in pred["terrain"] for x in ("Steppe", "Swamp")):
                continue
            if mode == 5 and pred["surface"] == "Water":
                continue
            self.queue.append(item)

        if mode == UNFINISHED_REVIEW and self.campaign_review_loaded:
            self.queue.sort(key=lambda item: self.model_proposals.get(item["key"], {}).get("review_priority", 0),
                            reverse=True)
        self.index = 0
        self.refresh_view()

    def render_hex_pixmap(self, item, radius, target_px):
        cx, cy = item["center"]
        crop, rx0, ry0 = padded_crop(self.current_board_image, cx, cy, radius)
        painter = QPainter(crop)
        painter.setPen(QPen(QColor(255, 0, 255), 2))
        verts = hex_vertices(item["grid"], cx, cy)
        qpoly = QPolygonF([QPointF(vx - rx0, vy - ry0) for vx, vy in verts])
        painter.drawPolygon(qpoly)

        painter.setFont(QFont("Arial", 9, QFont.Weight.Bold))
        painter.setPen(QColor(0, 0, 200))
        for s in range(6):
            v1, v2 = verts[s], verts[(s + 1) % 6]
            mx, my = (v1[0] + v2[0]) / 2 - rx0, (v1[1] + v2[1]) / 2 - ry0
            painter.drawText(round(mx - 4), round(my + 4), str(s))
        painter.end()

        return QPixmap.fromImage(crop).scaled(
            target_px, target_px, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
        )

    def show_shared_edge_evidence(self):
        if not self.assisted_review or not self.queue or self.mode_btn.isChecked():
            return
        from audit_tools.completed_transport_reviews import load_review_evidence
        from audit_tools.transport_evidence import lookup
        key = self.queue[self.index]["key"]
        try:
            receipts = (project_dir / "map_batches").glob("campaign-review-*-blind-15197-*.json")
            version = (key[0], tuple(sorted((p.name, p.stat().st_mtime_ns) for p in receipts)))
            if self.evidence_cache is None or self.evidence_cache[0] != version:
                self.evidence_cache = (version, load_review_evidence(project_dir, key[0]))
            sides = lookup(self.evidence_cache[1], key)
        except (OSError, ValueError, KeyError, TypeError, IndexError, StopIteration, BadZipFile) as error:
            QMessageBox.warning(self, "Shared-edge evidence unavailable", str(error))
            return
        dialog = QMessageBox(self)
        dialog.setWindowTitle("Read-only transport artwork evidence")
        dialog.setText(f"{key} — historical binary observations")
        lines = []
        for row in sides:
            label = row.get("binary_label", row["state"])
            lines.append(f"Side {row['side']}    {label}")
        dialog.setInformativeText("\n".join(lines))
        dialog.setDetailedText(json.dumps(sides, indent=2))
        dialog.exec()

    def refresh_view(self):
        if self.mode_btn.isChecked():
            self.show_grid_page()
        else:
            self.show_current_hex()

    def show_current_hex(self):
        if not self.queue:
            self.apply_lakes_btn.setEnabled(False)
            self.apply_port_btn.setEnabled(False)
            self.read_settlement_name_btn.setEnabled(False)
            self.read_port_name_btn.setEnabled(False)
            self.accept_terrain_btn.setEnabled(False)
            self.accept_transport_btn.setEnabled(False)
            self.status_label.setText("No hexes in this filter! Choose another filter or board.")
            self.image_label.clear()
            self.image_label.current_item = None
            return

        item = self.queue[self.index]
        pred = item["pred"]
        key = item["key"]
        existing = self.saved_records.get(key, {})
        unfinished = self.filter_combo.currentIndex() == UNFINISHED_REVIEW
        review_terrain = not unfinished or existing.get("review_status") != "Verified"
        review_transport = not unfinished or existing.get("transport_review_status") != "Verified"
        review_ground = not unfinished or not terrain_component_verified(existing)
        self.accept_terrain_btn.setEnabled(bool(self.action_findings) or not terrain_component_verified(existing))
        self.accept_transport_btn.setEnabled(bool(self.action_findings) or existing.get("transport_review_status") != "Verified")
        model = self.model_proposals.get(key, {})
        lake_model = model.get("lake_symbol") or {}
        lake = lake_model.get("suggestion")
        lake_hint = lake or lake_model.get("review_reason") or "-"
        hints = {}
        if review_transport:
            for edge in model.get("edges", []):
                crossing = None
                if edge.get("suggestion") == "Crossing":
                    crossing = edge.get("type_suggestion") or "Crossing"
                label = " / ".join(filter(None, (crossing, edge.get("review_reason"))))
                if label:
                    hints[str(edge["side"])] = label
        self.apply_lakes_btn.setEnabled(review_ground and lake == "Lakes")
        self.apply_port_btn.setEnabled(review_terrain and model_port_class(pred) is not None)
        for widget in (self.surface_combo, *self.terrain_checks.values()):
            widget.setEnabled(review_ground)
        for widget in (self.settlement_type, self.settlement_name,
                       self.port_type, self.port_name, self.port_facilities, self.port_anchorage,
                       self.port_naval_base_type, self.port_shipbuilding_capacity,
                       self.read_settlement_name_btn, self.read_port_name_btn):
            widget.setEnabled(review_terrain)

        self.status_label.setText(
            f"[{self.index + 1} / {len(self.queue)}] {key[0]} | {item['ref']} | Grid ({key[2]}, {key[3]}) "
            f"| Status: {existing.get('review_status', 'Unreviewed')} "
            + ("| Terrain confirmed, details pending " if review_terrain and not review_ground else "")
            + f"| Auto: {', '.join(pred['terrain']) or 'Needs terrain review'}"
        )

        if self.action_findings:
            self.status_label.setText(self.status_label.text() + "\n" + self.action_findings[self.index]["note"])
        self.image_label.current_item = item
        self.image_label.current_radius = self.crop_radius
        self.image_label.setPixmap(self.render_hex_pixmap(item, self.crop_radius, 540))

        self.surface_combo.setCurrentText(existing.get("surface") or pred["surface"])
        terr_list = existing.get("terrain") or pred["terrain"]
        for name, cb in self.terrain_checks.items():
            cb.setChecked(name in terr_list)

        sett = existing.get("settlement")
        if sett and sett.get("type") not in (None, "Unknown"):
            self.settlement_type.setCurrentText(sett["type"])
            self.settlement_name.setText(sett.get("name", ""))
        else:
            self.settlement_type.setCurrentText(pred.get("settlement_candidate") or "None")
            self.settlement_name.clear()

        port = existing.get("port") or {}
        self.port_type.setCurrentText(port.get("type", "None"))
        self.port_name.setText(port.get("name") or "")
        self.port_facilities.setCurrentText(port.get("facilities") or "Unknown")
        self.port_anchorage.setCurrentText(port.get("anchorage") or "Unknown")
        self.port_naval_base_type.setText(str(port.get("naval_base_type") or ""))
        self.port_shipbuilding_capacity.setText(str(port.get("shipbuilding_capacity") or ""))

        # Populate Hexsides (0..5) + Transport (from map_transport.json or auto-detected)
        saved_sides = existing.get("hexsides") or {}
        saved_tr = self.get_saved_transport_for_hex(key)
        for s in range(6):
            s_str = str(s)
            s_data = saved_sides.get(s_str, {})
            ctrl = self.side_controls[s_str]

            tr_val = saved_tr.get(s_str) or ("None" if unfinished or self.action_findings else pred["transport_sides"].get(s_str, "None"))
            ctrl["transport"].setCurrentText(tr_val)
            ctrl["transport"].setToolTip(hints.get(s_str, ""))
            for field, widget in ctrl.items():
                widget.setEnabled(review_transport if field == "transport" else review_terrain)

            w_val = s_data.get("waterway", "None")
            ctrl["waterway"].setCurrentText("None" if w_val == "Unknown" else w_val)
            width = pred.get("river_candidates", {}).get(s_str)
            ctrl["waterway"].setToolTip(
                f"Continuous blue stroke along side {s_str} ({width} native pixels). Check the river type."
                if width else ""
            )

            ctrl["escarpment"].setChecked(s_data.get("escarpment") == "Present")
            ctrl["higher_ground"].setCurrentText(s_data.get("higher_ground", "Unknown"))
            ctrl["coastal_cliff"].setChecked(s_data.get("coastal_cliff") == "Present")
            ctrl["high_mountain"].setChecked(s_data.get("high_mountain") == "Present")

        settlement_hint = pred.get("settlement_candidate") or ("Inspect ink/text" if pred["has_settlement"] else "None")
        self.detected_info.setText(
            f"Settlement candidate: {settlement_hint} | "
            f"Port candidate: {pred.get('port_candidate') or 'None'} | "
            f"River candidates: {', '.join(pred.get('river_candidates', {})) or 'None'} | "
            f"Escarpment Candidates: {pred['escarpment_sides'] or 'None'} | "
            f"Road/Rail Candidates: {pred['transport_sides'] or 'None'}"
            + (f"\nModel | Lakes: {lake_hint} | Texture: {(model.get('texture') or {}).get('suggestion') or '-'}"
               f" | Inspect sides: {', '.join(f'{s} {label}' for s, label in hints.items()) or '—'}" if model else "")
        )

    def apply_port_suggestion(self):
        if self.queue and self.apply_port_btn.isEnabled():
            self.port_type.setCurrentText(model_port_class(self.queue[self.index]["pred"]))

    def read_current_name(self, feature):
        if not self.queue or self.current_board_image is None:
            return
        item = self.queue[self.index]
        x, y = item["pred"].get(f"{feature}_location") or item["center"]
        crop, x0, y0 = padded_crop(self.current_board_image, x, y, 135)
        try:
            names = read_map_names(crop, (x - x0, y - y0))
        except (RuntimeError, OSError, ValueError) as error:
            QMessageBox.warning(self, "Printed Name", str(error))
            return
        if not names:
            QMessageBox.information(self, "Printed Name", "No nearby names were recognized in this crop.")
            return
        name, accepted = QInputDialog.getItem(
            self, "Printed Name", "Choose the label that belongs to this marker.", names, 0, False,
        )
        if accepted:
            field = self.port_name if feature == "port" else self.settlement_name
            field.setText(name)

    def show_grid_page(self):
        if not self.queue:
            self.status_label.setText("No unverified hexes remaining in this filter!")
            for c in self.grid_cards:
                c.setVisible(False)
            return

        end_idx = min(len(self.queue), self.index + 20)
        self.status_label.setText(
            f"Showing Hexes {self.index + 1} – {end_idx} of {len(self.queue)} "
            "| F6 records terrain review. Use single-hex mode for settlements, ports, hexsides, and transport."
        )
        for i, card in enumerate(self.grid_cards):
            q_idx = self.index + i
            if q_idx < len(self.queue):
                item = self.queue[q_idx]
                pix = self.render_hex_pixmap(item, 155, 190)
                card.set_data(item, pix)
                card.setVisible(True)
            else:
                card.setVisible(False)

    def cycle_card_terrain(self, slot_idx):
        q_idx = self.index + slot_idx
        if q_idx >= len(self.queue):
            return
        item = self.queue[q_idx]
        cycle = [
            ["Clear"],
            ["Steppe"],
            ["Woods"],
            ["Swamp"],
            ["Hills"],
            ["Hills", "Woods"],
            ["Woods", "Lakes"],
            ["Steppe", "Lakes"],
            ["Swamp", "Lakes"],
            ["Lakes"],
            ["Mountain"],
            ["Desert"],
            ["Lake/Sea"],
        ]
        curr = item["pred"]["terrain"]
        next_idx = (cycle.index(curr) + 1) % len(cycle) if curr in cycle else 0
        item["pred"]["terrain"] = cycle[next_idx]
        if cycle[next_idx] == ["Lake/Sea"]:
            item["pred"]["surface"] = "Water"
        self.show_grid_page()

    def mirror_hexside_to_neighbor(self, key, grid, center, side_int, side_dict):
        ox, oy, _, _ = BOARD_ORIGINS[key[0]]
        cx, cy = ox + center[0], oy + center[1]
        verts = hex_vertices(grid, cx, cy)
        v1, v2 = verts[side_int], verts[(side_int + 1) % 6]
        tx, ty = v1[0] + v2[0] - cx, v1[1] + v2[1] - cy

        found = find_hex_at_campaign(tx, ty)
        if found is None:
            return
        nkey = canonical_hex_key(found)
        if nkey == key:
            return
        ngrid, ncx, ncy = hex_campaign_geometry(nkey)
        opp_side, _, _ = nearest_hexside(ngrid, ncx, ncy, cx, cy)

        nprops = self.saved_records.setdefault(nkey, {})
        if (self.filter_combo.currentIndex() == UNFINISHED_REVIEW
                and nprops.get("review_status") == "Verified"):
            return
        nhexsides = nprops.setdefault("hexsides", {})
        nside_dict = default_hexside_dict()
        nside_dict.update(nhexsides.get(str(opp_side), {}))

        for field in ("waterway", "navigation", "border", "escarpment", "coastal_cliff", "high_mountain", "relief"):
            nside_dict[field] = side_dict[field]

        hg = side_dict.get("higher_ground", "Unknown")
        nside_dict["higher_ground"] = (
            "Neighbor hex" if hg == "This hex" else "This hex" if hg == "Neighbor hex" else hg
        )
        nhexsides[str(opp_side)] = nside_dict

    def build_props_from_pred(self, item, stype="None", sname="", ptype="None", use_ui_sides=False):
        key = item["key"]
        pred = item["pred"]
        previous = self.saved_records.get(key, {})
        props = previous.copy()
        props["surface"] = pred["surface"]
        props["terrain"] = pred["terrain"]
        invalidate_terrain_component(previous, props)
        if not use_ui_sides:
            props["terrain_review_status"] = "Verified"
            return props
        if use_ui_sides:
            props["settlement"] = {**(props.get("settlement") or {}), "type": stype,
                                   "name": sname if stype != "None" else ""}
            props["port"] = {
                **(props.get("port") or {}),
                "type": ptype,
                "name": self.port_name.text().strip(),
                "facilities": self.port_facilities.currentText(),
                "anchorage": self.port_anchorage.currentText(),
                "naval_base_type": self.port_naval_base_type.text().strip() or None,
                "shipbuilding_capacity": self.port_shipbuilding_capacity.text().strip() or None,
            }

        hexsides = props.get("hexsides", {}).copy()
        has_any_road = False
        for s in range(6):
            s_str = str(s)
            s_dict = default_hexside_dict()
            if s_str in hexsides:
                s_dict.update(hexsides[s_str])

            if use_ui_sides:
                ctrl = self.side_controls[s_str]
                s_dict["waterway"] = ctrl["waterway"].currentText()
                s_dict["escarpment"] = "Present" if ctrl["escarpment"].isChecked() else "Absent"
                s_dict["higher_ground"] = ctrl["higher_ground"].currentText()
                s_dict["coastal_cliff"] = "Present" if ctrl["coastal_cliff"].isChecked() else "Absent"
                s_dict["high_mountain"] = "Present" if ctrl["high_mountain"].isChecked() else "Absent"
                if ctrl["transport"].currentText() != "None":
                    has_any_road = True
            else:
                if s_str in pred.get("transport_sides", {}):
                    has_any_road = True

            hexsides[s_str] = s_dict
            if (
                s_dict["escarpment"] == "Present"
                or s_dict["coastal_cliff"] == "Present"
                or s_dict["high_mountain"] == "Present"
                or s_dict["waterway"] != "None"
            ):
                self.mirror_hexside_to_neighbor(key, item["grid"], item["center"], s, s_dict)

        props["hexsides"] = hexsides
        props["review_status"] = "Verified"
        if use_ui_sides or not has_any_road:
            props["transport_review_status"] = "Verified"
        return props

    def selected_terrain(self):
        labels = [name for name, checkbox in self.terrain_checks.items() if checkbox.isChecked()]
        if "Clear" in labels and len(labels) > 1:
            labels.remove("Clear")
        return labels

    def accept_terrain_component(self):
        if not self.queue or not self.accept_terrain_btn.isEnabled():
            return
        terrain = self.selected_terrain()
        if not terrain:
            QMessageBox.warning(self, "Select Terrain", "Select the terrain shown in the hex before verifying it.")
            return
        item = self.queue[self.index]
        prediction = {**item["pred"], "terrain": terrain, "surface": self.surface_combo.currentText()}
        key = item["key"]
        self.saved_records[key] = self.build_props_from_pred({**item, "pred": prediction})
        self.write_all_records()
        self.accept_terrain_btn.setEnabled(False)
        self.status_label.setText("Terrain verified. Settlement, port, hexside, and transport review use separate controls.")
        if self.filter_combo.currentIndex() == UNFINISHED_REVIEW:
            self.surface_combo.setEnabled(False)
            self.apply_lakes_btn.setEnabled(False)
            for checkbox in self.terrain_checks.values():
                checkbox.setEnabled(False)

    def accept_transport_component(self):
        if not self.queue or not self.accept_transport_btn.isEnabled():
            return
        item = self.queue[self.index]
        try:
            self.update_saved_transport_for_hex(item)
        except ValueError as error:
            QMessageBox.warning(self, "Transport", str(error))
            return
        properties = self.saved_records.setdefault(item["key"], {})
        properties["transport_review_status"] = "Verified"
        self.write_all_records()
        self.accept_transport_btn.setEnabled(False)
        self.status_label.setText("Transport verified for all six sides.")
        if self.filter_combo.currentIndex() == UNFINISHED_REVIEW:
            if properties.get("review_status") == "Verified":
                self.queue.pop(self.index)
                self.move_queue(0)
            else:
                for controls in self.side_controls.values():
                    controls["transport"].setEnabled(False)

    def accept_current_hex(self):
        if not self.queue:
            return
        item = self.queue[self.index]
        key = item["key"]
        pred = item["pred"]
        existing = self.saved_records.get(key, {})
        unfinished = self.filter_combo.currentIndex() == UNFINISHED_REVIEW
        review_terrain = not unfinished or existing.get("review_status") != "Verified"
        review_transport = not unfinished or existing.get("transport_review_status") != "Verified"

        selected_terrain = self.selected_terrain()
        if review_terrain and not selected_terrain:
            QMessageBox.warning(self, "Select Terrain", "Select the terrain shown in the hex before verifying it.")
            return

        stype = self.settlement_type.currentText()
        sname = self.settlement_name.text().strip()
        if review_terrain and stype != "None" and not sname:
            QMessageBox.warning(self, "Settlement Name", "Enter the settlement name or set Settlement Type to None.")
            return

        ptype = self.port_type.currentText()
        if review_transport:
            try:
                self.update_saved_transport_for_hex(item)
            except ValueError as error:
                QMessageBox.warning(self, "Transport", str(error))
                return
        if review_terrain:
            pred = {**pred, "terrain": selected_terrain, "surface": self.surface_combo.currentText()}
            item = {**item, "pred": pred}
        props = self.build_props_from_pred(item, stype, sname, ptype, use_ui_sides=True) if review_terrain else existing.copy()
        if review_transport:
            props["transport_review_status"] = "Verified"
        self.saved_records[key] = props
        self.write_all_records()
        if unfinished:
            self.queue.pop(self.index)
        self.move_queue(0 if unfinished else 1)

    def accept_grid_page(self):
        if not self.queue:
            return
        end_idx = min(len(self.queue), self.index + 20)
        saved = False
        for q_idx in range(self.index, end_idx):
            item = self.queue[q_idx]
            pred = item["pred"]
            if not pred["terrain"] or pred.get("has_settlement") or pred.get("port_candidate"):
                continue
            key = item["key"]
            existing = self.saved_records.get(key, {})
            if (terrain_component_verified(existing) or existing.get("review_status") == "In progress"
                    or existing.get("surface") not in (None, "", "Unknown", pred["surface"])
                    or existing.get("terrain") and set(existing["terrain"]) != set(pred["terrain"])):
                continue
            self.saved_records[key] = self.build_props_from_pred(item)
            saved = True
        if saved:
            self.write_all_records()
        self.move_queue(20)

    def move_queue(self, delta):
        if not self.queue:
            self.refresh_view()
            return
        index = max(0, min(len(self.queue) - 1, self.index + delta))
        if self.action_findings:
            self.select_finding(index)
            return
        self.index = index
        self.refresh_view()

    def bulk_save_board(self):
        if not getattr(self, "all_board_predictions", None):
            QMessageBox.information(self, "Scan First", "Click '1. Scan Board' first.")
            return

        suggested_drafts = 0
        for item in self.all_board_predictions:
            key = item["key"]
            props = self.saved_records.get(key, {})
            pred = item["pred"]
            if (props.get("review_status") not in (None, "Unknown")
                    or props.get("terrain") or props.get("surface") not in (None, "", "Unknown")
                    or not pred["terrain"]):
                continue

            self.saved_records[key] = {
                **props, "surface": pred["surface"], "terrain": pred["terrain"],
                "review_status": "Suggested",
            }
            suggested_drafts += 1

        if suggested_drafts:
            self.write_all_records()
        self.rebuild_queue_from_cache()
        QMessageBox.information(
            self, "Terrain Suggestions",
            f"Saved {suggested_drafts} terrain suggestions for {self.current_board_id}. "
            "Review each suggestion against the map artwork before verifying it.",
        )


def main():
    app = QApplication([])
    import argparse
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--assisted-review", action="store_true", help="Enable read-only shared-edge evidence")
    mode.add_argument("--blind-review", action="store_true", help="Hide shared-edge evidence (default)")
    parser.add_argument("--review-queue", type=Path, help="Open a grouped cross-board priority queue")
    args = parser.parse_args()
    win = RapidMapReviewer(assisted_review=args.assisted_review, blind_review=args.blind_review)
    if args.review_queue:
        win.load_action_queue(args.review_queue)
    win.show()
    app.exec()


if __name__ == "__main__":
    main()
