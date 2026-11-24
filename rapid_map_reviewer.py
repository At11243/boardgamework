from datetime import datetime
import json
import math
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile
import numpy as np

from PySide6.QtCore import QPointF, Qt, Signal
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
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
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
from maps.hex_model import (
    hex_center,
    hex_vertices,
    is_playable_hex,
    nearest_hex,
    nearest_hexside,
    printed_hex_number,
)
from maps.terrain_editor import port_types, settlement_types

project_dir = Path(__file__).resolve().parent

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


def detect_edge_crossings(f_arr, x0, y0, cx, cy, vertices):
    """Accurately detect Rivers, Roads/Tracks, Railways, and Escarpments on sides 0..5.

    Uses local contrast along the edge and straddles 95%..105% of the hex radius
    so printed hex numbers (at 75..88% on sides 0 & 5) and uniform brown hill
    shading never cause false-positive roads!
    """
    h, w, _ = f_arr.shape
    river_sides = {}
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

        # 4. River check: blue waterway running along the hexside (100%)
        ex = np.clip((edge_x - x0).astype(int), 0, w - 1)
        ey = np.clip((edge_y - y0).astype(int), 0, h - 1)
        epix = f_arr[ey, ex]
        blue_frac = float(((epix[:, 2] > epix[:, 0] + 14) & (epix[:, 2] > 132)).mean())
        if blue_frac > 0.45:
            river_sides[str(side)] = "Major River"
        elif blue_frac > 0.25:
            river_sides[str(side)] = "Minor River"

    return river_sides, transport_sides, escarpment_sides


def analyze_hex_complete(image, grid, col, row):
    """Analyze whole-hex terrain, off-center settlements, rivers, roads, and escarpments."""
    cx, cy = hex_center(grid, col, row)
    vertices = hex_vertices(grid, cx, cy)
    pad_px = 14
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
    for i, (vx, vy) in enumerate(vertices):
        nvx, nvy = vertices[(i + 1) % 6]
        for inset, m in ((0.90, poly_90), (0.82, poly_82)):
            ix, iy = cx + (vx - cx) * inset, cy + (vy - cy) * inset
            nix, niy = cx + (nvx - cx) * inset, cy + (nvy - cy) * inset
            m &= ((nix - ix) * (yy - iy) - (niy - iy) * (xx - ix)) >= -1e-7

    hex_top = min(y for x, y in vertices)
    hex_bot = max(y for x, y in vertices)
    hex_h = max(1.0, float(hex_bot - hex_top))
    not_hex_num = yy > (hex_top + 0.23 * hex_h)
    not_center_dot = ((xx - cx) ** 2 + (yy - cy) ** 2) > 25.0

    # 1. Off-Center Settlement & Port Detection (inside 90% polygon)
    scan_mask = poly_90 & not_hex_num & not_center_dot
    if scan_mask.sum() < 100:
        return None

    spix = f_arr[scan_mask]
    sr, sg, sb = spix[:, 0], spix[:, 1], spix[:, 2]
    sgray = spix.mean(axis=1)

    very_dark_count = int((sgray < 65.0).sum())
    urban_red_count = int(((sr > sb + 50) & (sr > sg + 25) & (sr > 165)).sum())
    bright_white_count = int(((sr > 238) & (sg > 238) & (sb > 235)).sum())

    has_settlement = (
        urban_red_count > 35
        or (bright_white_count > 25 and very_dark_count > 60)
        or very_dark_count > 190
    )

    # 2. Pure Terrain Analysis
    t_mask = poly_82 & not_hex_num & not_center_dot
    tpix = f_arr[t_mask]
    tr, tg, tb = tpix[:, 0], tpix[:, 1], tpix[:, 2]
    tgray = tpix.mean(axis=1)
    n_pix = float(len(tpix))

    bg_sel = tgray >= np.quantile(tgray, 0.25)
    r_med = float(np.median(tr[bg_sel]))
    g_med = float(np.median(tg[bg_sel]))
    b_med = float(np.median(tb[bg_sel]))
    rg_diff = r_med - g_med
    gb_diff = g_med - b_med

    gray_2d = f_arr.mean(axis=2)
    padded = np.pad(gray_2d, 4, mode="edge")
    cs_y = np.cumsum(padded, axis=0)
    cs_y = cs_y[8:, :] - np.vstack([np.zeros((1, padded.shape[1])), cs_y[:-9, :]])
    cs_x = np.cumsum(cs_y, axis=1)
    local_bg = (cs_x[:, 8:] - np.hstack([np.zeros((cs_y.shape[0], 1)), cs_x[:, :-9]])) / 81.0

    ink_diff = (local_bg - gray_2d) * t_mask
    tuft_marks = (ink_diff > 10.0) & (ink_diff < 60.0) & (gray_2d > 75.0) & t_mask

    h_runs, v_runs = [], []
    for row_slice in tuft_marks:
        if row_slice.any():
            edges = np.diff(np.r_[False, row_slice, False].astype(np.int8))
            h_runs.extend((np.where(edges == -1)[0] - np.where(edges == 1)[0]).tolist())
    for col_slice in tuft_marks.T:
        if col_slice.any():
            edges = np.diff(np.r_[False, col_slice, False].astype(np.int8))
            v_runs.extend((np.where(edges == -1)[0] - np.where(edges == 1)[0]).tolist())

    short_h = sum(1 <= x <= 4 for x in h_runs) / n_pix * 1000.0
    short_v = sum(1 <= x <= 4 for x in v_runs) / n_pix * 1000.0

    ys, xs = np.where(t_mask)
    mid_y, mid_x = np.median(ys), np.median(xs)
    q_dens = []
    for qm in [
        (ys < mid_y) & (xs < mid_x),
        (ys < mid_y) & (xs >= mid_x),
        (ys >= mid_y) & (xs < mid_x),
        (ys >= mid_y) & (xs >= mid_x),
    ]:
        if qm.sum() > 20:
            q_dens.append(float(tuft_marks[ys[qm], xs[qm]].mean()))
    q_min2 = float(sorted(q_dens)[1]) if len(q_dens) == 4 else 0.0

    water_mask = (tb > tr + 10) & (tb > tg - 10) & (tb > 135)
    water_frac = float(water_mask.sum() / n_pix)

    woods_mask = (tg > tr + 6) & (tg > tb + 15) & (tgray > 80) & (tgray < 205)
    woods_frac = float(woods_mask.sum() / n_pix)

    teal_mask = (tb >= tr - 2) & (tg > tr + 5) & (tgray > 115) & (tgray < 200) & (~water_mask)
    teal_frac = float(teal_mask.sum() / n_pix)

    hill_mask = (tr > tg + 6) & (tg > tb + 22) & (tr > 135) & (tr < 210)
    mtn_mask = (tgray < 165) & (gb_diff > 32) & (tr > tb + 30) & (~woods_mask)
    hill_frac = float(hill_mask.sum() / n_pix)
    mtn_frac = float(mtn_mask.sum() / n_pix)

    # 3. Classify Surface & Terrain
    if water_frac >= 0.90 and not has_settlement:
        return {
            "surface": "Water",
            "terrain": ["Lake/Sea"],
            "confidence": 0.99,
            "has_settlement": False,
            "river_sides": {},
            "transport_sides": {},
            "escarpment_sides": [],
        }

    river_sides, transport_sides, escarpment_sides = detect_edge_crossings(
        f_arr, x0, y0, cx, cy, vertices
    )
    if water_frac >= 0.50:
        river_sides = {}

    surface = "Mixed land/water" if water_frac >= 0.18 else "Land"
    terrain = []

    if r_med > 232 and g_med > 235 and b_med > 232 and abs(gb_diff) < 12:
        terrain.append("Glacier")
    elif mtn_frac > 0.30 or (r_med < 160 and gb_diff > 36 and woods_frac < 0.15):
        terrain.append("Mountain")
    elif hill_frac > 0.25 or (rg_diff > 6 and gb_diff > 28 and r_med < 208):
        terrain.append("Hills")

    if woods_frac >= 0.22:
        terrain.append("Woods")

    if (short_h > 28 and short_v > 25 and q_min2 > 0.045) or teal_frac > 0.22:
        terrain.append("Swamp")
    elif "Swamp" not in terrain and "Woods" not in terrain:
        has_steppe_tufts = q_min2 >= 0.014 and short_h >= 12.0
        has_steppe_tint = (
            165 <= r_med <= 202
            and 168 <= g_med <= 205
            and rg_diff <= 1.5
            and gb_diff >= 22
        )
        if has_steppe_tufts or has_steppe_tint:
            terrain.append("Steppe")

    if 0.06 <= water_frac < 0.90 and surface == "Land":
        terrain.append("Lakes")

    if not terrain:
        terrain = ["Clear"]

    is_clean_interior = (
        surface == "Land"
        and water_frac < 0.04
        and len(terrain) == 1
        and not has_settlement
        and not escarpment_sides
        and not transport_sides
    )
    conf = 0.96 if is_clean_interior else 0.88

    return {
        "surface": surface,
        "terrain": terrain,
        "confidence": conf,
        "has_settlement": has_settlement,
        "river_sides": river_sides,
        "transport_sides": transport_sides,
        "escarpment_sides": escarpment_sides,
    }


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
        self.terr_btn.setText(f"{t_str} (Click to change)")
        color = "#1b5e20" if item["pred"]["confidence"] >= 0.95 else "#e65100"
        self.terr_btn.setStyleSheet(f"background-color: {color}; color: white; font-weight: bold;")


class RapidMapReviewer(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("TSWW Barbarossa — Rapid Hex, Settlement, Road & Escarpment Classifier")
        self.resize(1380, 860)
        QImageReader.setAllocationLimit(2048)

        self.terrain_path = project_dir / "map_terrain.json"
        self.transport_path = project_dir / "map_transport.json"
        self.load_saved_terrain()
        self.load_saved_transport()

        self.current_board_id = None
        self.current_board_image = None
        self.queue = []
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
            "Settlement / Town Candidates Only (Fast Naming)",
            "Road / Railway Candidates",
            "Escarpment / Cliff / Relief Candidates",
            "Remaining Ambiguous / Coastal / Multi-Terrain Hexes",
            "Steppe & Swamp Candidates",
            "All Unverified Land/Coastal Hexes",
            "All Hexes on Board (Including Verified - Search/Edit)",
        ])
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

        self.bulk_btn = QPushButton("2. Auto-Verify Clean Water & Interior Terrain")
        self.bulk_btn.setStyleSheet("background-color: #1565c0; color: white; font-weight: bold; padding: 5px;")
        self.bulk_btn.clicked.connect(self.bulk_save_board)
        top_bar.addWidget(self.bulk_btn)

        self.mode_btn = QPushButton("Switch to 20-Hex Grid Mode")
        self.mode_btn.setCheckable(True)
        self.mode_btn.toggled.connect(self.toggle_view_mode)
        top_bar.addWidget(self.mode_btn)

        self.status_label = QLabel("Step 1: Select a Board and click '1. Scan Board' (or type a hex like 0916 to jump).")
        self.status_label.setFont(QFont("Arial", 11, QFont.Weight.Bold))
        root_layout.addWidget(self.status_label)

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
        form.addRow("Settlement Name:", self.settlement_name)

        self.port_type = QComboBox()
        self.port_type.addItems(port_types)
        form.addRow("Port Class:", self.port_type)

        self.detected_info = QLabel()
        self.detected_info.setWordWrap(True)
        form.addRow("Auto-Detected:", self.detected_info)

        terrain_group = QGroupBox("Terrain Types (Clear is mutually exclusive)")
        t_grid = QGridLayout(terrain_group)
        self.terrain_checks = {}
        t_list = [
            "Clear", "Steppe", "Woods", "Swamp", "Hills", "Mountain",
            "Lakes", "Lake/Sea", "Salt Marsh", "Desert", "Stony Desert", "Glacier",
        ]
        for idx, t_name in enumerate(t_list):
            cb = QCheckBox(t_name)
            self.terrain_checks[t_name] = cb
            t_grid.addWidget(cb, idx // 2, idx % 2)
        right_col.addWidget(terrain_group)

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
        verify_page_btn = QPushButton("✓ Verify & Save All 20 Shown Hexes (F6)")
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
            self.side_controls[str(s)]["transport"].setCurrentText("None")

    def on_image_side_clicked(self, side):
        ctrl = self.side_controls[str(side)]
        action = self.edge_click_action.currentText()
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
        if self.terrain_path.is_file():
            raw = json.loads(self.terrain_path.read_text(encoding="utf-8"))
            self.saved_records = {}
            for r in raw.get("hexes", []):
                k = tuple(r["key"])
                props = r["properties"]
                if "hexsides" in props and isinstance(props["hexsides"], dict):
                    for s_key, s_val in list(props["hexsides"].items()):
                        full_s = default_hexside_dict()
                        full_s.update(s_val)
                        props["hexsides"][s_key] = full_s
                self.saved_records[k] = props
        else:
            self.saved_records = {}

    def load_saved_transport(self):
        self.transport_connections = []
        if self.transport_path.is_file():
            raw = json.loads(self.transport_path.read_text(encoding="utf-8"))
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

        new_conns = [
            c for c in self.transport_connections
            if c.get("source_key") != k_list and c.get("target_key") != k_list
        ]

        for s in range(6):
            t_type = self.side_controls[str(s)]["transport"].currentText()
            if t_type == "None":
                continue
            v1, v2 = verts[s], verts[(s + 1) % 6]
            tx, ty = v1[0] + v2[0] - cx, v1[1] + v2[1] - cy
            found = find_hex_at_campaign(tx, ty)
            if found is None:
                continue
            nkey = canonical_hex_key(found)
            if nkey == key:
                continue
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
            "hexes": [
                {"key": list(k), "properties": v}
                for k, v in self.saved_records.items()
            ],
        }
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.terrain_path)

        tmp_tr = self.transport_path.with_name("map_transport.json.tmp")
        tr_data = {
            "format": "tsww-barbarossa-transport",
            "version": 1,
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
        w, h = self.current_board_image.width(), self.current_board_image.height()

        self.all_board_predictions = []
        seen_keys = set() 

        for region in barbarossa_grids[bid]["regions"]:
            rname = region["name"]
            grid = region["grid"]
            poly = QPolygonF([QPointF(x, y) for x, y in region["boundary"]])
            xs = [x for x, y in region["boundary"]]
            ys = [y for x, y in region["boundary"]]
            min_x, max_x = max(0, min(xs)), min(w, max(xs))
            min_y, max_y = max(0, min(ys)), min(h, max(ys))

            for col in range(-2, 125):
                for row in range(-2, 125):
                    cx, cy = hex_center(grid, col, row)
                    if not (min_x <= cx <= max_x and min_y <= cy <= max_y):
                        continue
                    if not poly.containsPoint(QPointF(cx, cy), Qt.FillRule.OddEvenFill):
                        continue
                    if not is_playable_hex(bid, rname, col, row):
                        continue

                    key = canonical_hex_key((bid, rname, col, row))
                    if key in seen_keys:
                        continue
                    seen_keys.add(key)
                    pred = analyze_hex_complete(self.current_board_image, grid, col, row)
                    if not pred:
                        continue

                    self.all_board_predictions.append({
                        "key": key,
                        "ref": f"{rname}:{printed_hex_number(region, col, row)}",
                        "grid": grid,
                        "center": (cx, cy),
                        "pred": pred,
                    })

        self.rebuild_queue_from_cache()

    def rebuild_queue_from_cache(self):
        if not getattr(self, "all_board_predictions", None):
            return
        mode = self.filter_combo.currentIndex()
        self.queue = []
        for item in self.all_board_predictions:
            is_ver = self.saved_records.get(item["key"], {}).get("review_status") == "Verified"
            if mode != 6 and is_ver:
                continue
            pred = item["pred"]
            if mode == 0 and not pred["has_settlement"]:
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

    def refresh_view(self):
        if self.mode_btn.isChecked():
            self.show_grid_page()
        else:
            self.show_current_hex()

    def show_current_hex(self):
        if not self.queue:
            self.status_label.setText("No hexes in this filter! Choose another filter or board.")
            self.image_label.clear()
            self.image_label.current_item = None
            return

        item = self.queue[self.index]
        pred = item["pred"]
        key = item["key"]
        existing = self.saved_records.get(key, {})

        self.status_label.setText(
            f"[{self.index + 1} / {len(self.queue)}] {key[0]} | {item['ref']} | Grid ({key[2]}, {key[3]}) "
            f"| Status: {existing.get('review_status', 'Unreviewed')} | Auto: {', '.join(pred['terrain'])}"
        )

        self.image_label.current_item = item
        self.image_label.current_radius = self.crop_radius
        self.image_label.setPixmap(self.render_hex_pixmap(item, self.crop_radius, 540))

        self.surface_combo.setCurrentText(existing.get("surface") or pred["surface"])
        terr_list = existing.get("terrain") or pred["terrain"]
        for name, cb in self.terrain_checks.items():
            cb.setChecked(name in terr_list)

        sett = existing.get("settlement")
        if sett and sett.get("type") != "None":
            self.settlement_type.setCurrentText(sett.get("type", "Town"))
            self.settlement_name.setText(sett.get("name", ""))
        else:
            self.settlement_type.setCurrentText("Town" if pred["has_settlement"] else "None")
            self.settlement_name.clear()

        port = existing.get("port") or {}
        self.port_type.setCurrentText(port.get("type", "None"))

        # Populate Hexsides (0..5) + Transport (from map_transport.json or auto-detected)
        saved_sides = existing.get("hexsides") or {}
        saved_tr = self.get_saved_transport_for_hex(key)
        for s in range(6):
            s_str = str(s)
            s_data = saved_sides.get(s_str, {})
            ctrl = self.side_controls[s_str]

            tr_val = saved_tr.get(s_str) or pred["transport_sides"].get(s_str, "None")
            ctrl["transport"].setCurrentText(tr_val)

            default_w = pred["river_sides"].get(s_str, "None")
            w_val = s_data.get("waterway", default_w)
            ctrl["waterway"].setCurrentText("None" if w_val == "Unknown" else w_val)

            ctrl["escarpment"].setChecked(s_data.get("escarpment") == "Present")
            ctrl["higher_ground"].setCurrentText(s_data.get("higher_ground", "Unknown"))
            ctrl["coastal_cliff"].setChecked(s_data.get("coastal_cliff") == "Present")
            ctrl["high_mountain"].setChecked(s_data.get("high_mountain") == "Present")

        self.detected_info.setText(
            f"Settlement/Text: {'YES' if pred['has_settlement'] else 'No'} | "
            f"Rivers: {list(pred['river_sides'].keys()) or 'None'} | "
            f"Escarpment Candidates: {pred['escarpment_sides'] or 'None'} | "
            f"Road/Rail Candidates: {pred['transport_sides'] or 'None'}"
        )

    def show_grid_page(self):
        if not self.queue:
            self.status_label.setText("No unverified hexes remaining in this filter!")
            for c in self.grid_cards:
                c.setVisible(False)
            return

        end_idx = min(len(self.queue), self.index + 20)
        self.status_label.setText(
            f"Showing Hexes {self.index + 1} – {end_idx} of {len(self.queue)} "
            "| Click any button below a hex to cycle its terrain, then press F6 to Verify All 20!"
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
        props = self.saved_records.get(key, {}).copy()
        props["surface"] = pred["surface"]
        props["terrain"] = pred["terrain"]
        props["settlement"] = {"type": stype, "name": sname if stype != "None" else ""}
        props["port"] = {
            "type": ptype,
            "name": sname if ptype not in ("Unknown", "None") else "",
            "facilities": "Present" if ptype in ("Great Port", "Large Port", "General Port") else "Absent",
            "anchorage": "Absent",
            "naval_base_type": None,
            "shipbuilding_capacity": None,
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
                if s_str in pred.get("river_sides", {}):
                    s_dict["waterway"] = pred["river_sides"][s_str]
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

    def accept_current_hex(self):
        if not self.queue:
            return
        item = self.queue[self.index]
        key = item["key"]
        pred = item["pred"]

        selected_terrain = [name for name, cb in self.terrain_checks.items() if cb.isChecked()]
        if "Clear" in selected_terrain and len(selected_terrain) > 1:
            selected_terrain.remove("Clear")
        pred["terrain"] = selected_terrain or ["Clear"]
        pred["surface"] = self.surface_combo.currentText()

        stype = self.settlement_type.currentText()
        sname = self.settlement_name.text().strip()
        if stype != "None" and not sname:
            QMessageBox.warning(self, "Settlement Name", "Enter the settlement name or set Settlement Type to None.")
            return

        ptype = self.port_type.currentText()
        self.update_saved_transport_for_hex(item)
        self.saved_records[key] = self.build_props_from_pred(item, stype, sname, ptype, use_ui_sides=True)
        self.write_all_records()
        self.move_queue(1)

    def accept_grid_page(self):
        if not self.queue:
            return
        end_idx = min(len(self.queue), self.index + 20)
        for q_idx in range(self.index, end_idx):
            item = self.queue[q_idx]
            key = item["key"]
            self.saved_records[key] = self.build_props_from_pred(item)
        self.write_all_records()
        self.move_queue(20)

    def move_queue(self, delta):
        if not self.queue:
            return
        self.index = max(0, min(len(self.queue) - 1, self.index + delta))
        self.refresh_view()

    def bulk_save_board(self):
        if not getattr(self, "all_board_predictions", None):
            QMessageBox.information(self, "Scan First", "Click '1. Scan Board' first.")
            return

        auto_verified = 0
        suggested_drafts = 0
        for item in self.all_board_predictions:
            key = item["key"]
            if self.saved_records.get(key, {}).get("review_status") == "Verified":
                continue
            pred = item["pred"]

            if pred["confidence"] >= 0.95 and not pred["has_settlement"]:
                self.saved_records[key] = self.build_props_from_pred(item)
                auto_verified += 1
            else:
                props = self.build_props_from_pred(item)
                props["review_status"] = "Suggested"
                self.saved_records[key] = props
                suggested_drafts += 1

        self.write_all_records()
        self.rebuild_queue_from_cache()
        QMessageBox.information(
            self,
            "Board Auto-Verified!",
            f"Saved {self.current_board_id} to map_terrain.json:\n\n"
            f"• Automatically Verified (Water + Clean Interior Land): {auto_verified} hexes\n"
            f"• Flagged for Quick Review (Settlements / Coasts / Roads / Escarpments): {suggested_drafts} hexes\n\n"
            "Use the Queue dropdown to review Settlements, Roads, Escarpments, or switch to 20-Hex Grid Mode!",
        )


def main():
    app = QApplication([])
    win = RapidMapReviewer()
    win.show()
    app.exec()


if __name__ == "__main__":
    main()