"""Draw original, print-style terrain graphics for generated hex maps."""
from math import ceil, floor
from functools import cache
import os
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QImage, QPainter, QPainterPath, QPainterPathStroker, QPen, QPolygonF

from maps.hex_model import hex_vertices


PAPER = QColor("#f2eddb")
SEA = QColor("#016b9c")
GRID = QColor("#212821")
COAST = QColor("#263d36")
LAND_COLORS = {
    "Clear": "#c9c9a5", "Steppe": "#cfcea9", "Hills": "#9b9f6d",
    "Desert Hills": "#beb27f", "Stony Hills": "#beb27f", "Mountain": "#757c45",
    "Desert Mountain": "#90865d", "Woods": "#c9c9a5", "Paddy Fields": "#50b687",
    "Jungle": "#aab88b", "Waterways": "#c9c9a5", "Lakes": "#c9c9a5",
    "Salt Marsh": "#fff4c1", "Swamp": "#c9c9a5", "Desert": "#e3d295",
    "Sandy Desert": "#fff4c1", "Stony Desert": "#e3d295",
    "Irrigation Intensive": "#50b687", "Bocage": "#c9c9a5", "Glacier": "#ffffff",
    "Lava Flow": "#4e3636", "Salt Lake": "#4a99bc", "Lake/Sea": "#016b9c",
    "Intensive Lakes": "#c9c9a5",
}
FILL_PRIORITY = (
    "Salt Lake", "Glacier", "Lava Flow", "Desert Mountain", "Mountain", "Stony Hills",
    "Desert Hills", "Hills", "Salt Marsh", "Paddy Fields", "Irrigation Intensive",
    "Stony Desert", "Sandy Desert", "Desert", "Jungle", "Steppe",
)
MOTIF_DIR = Path(__file__).resolve().parents[1] / "assets/generated_map/uic"


@cache
def map_font(size):
    family = "Sans Serif"
    if system_root := os.environ.get("SystemRoot"):
        font_id = QFontDatabase.addApplicationFont(str(Path(system_root) / "Fonts/arial.ttf"))
        if font_id >= 0:
            family = QFontDatabase.applicationFontFamilies(font_id)[0]
    font = QFont(family)
    font.setPixelSize(size)
    return font


def land_fill(tags):
    selected = next((tag for tag in FILL_PRIORITY if tag in tags), "Clear")
    return QColor(LAND_COLORS[selected])


@cache
def motif(name):
    image = QImage(str(MOTIF_DIR / f"{name}.png"))
    if image.isNull():
        raise OSError(f"Missing UIC terrain motif: {name}")
    return image


def texture_points(bounds, pitch, spacing):
    """Anchor texture positions to the map so clipping at a hex never resets them."""
    step = pitch * spacing
    margin = pitch * .18
    for row in range(floor((bounds.top() - margin) / step), ceil((bounds.bottom() + margin) / step)):
        for column in range(floor((bounds.left() - margin) / step) - 1,
                            ceil((bounds.right() + margin) / step) + 1):
            seed = (row * 47 + column * 71) % 103
            x = (column + (row % 2) * .46 + (seed % 9 - 4) * .029) * step
            y = (row + ((seed * 7) % 11 - 5) * .033) * step
            yield x, y, seed


def stamp(painter, name, x, y, width):
    image = motif(name)
    height = width * image.height() / image.width()
    painter.drawImage(QRectF(x - width / 2, y - height / 2, width, height), image)


def terrain_marks(painter, bounds, tags, pitch):
    trees = "Woods" in tags or "Jungle" in tags
    marsh = any(tag in tags for tag in ("Swamp", "Salt Marsh", "Paddy Fields"))
    if trees or marsh or "Steppe" in tags:
        spacing = .155 if "Jungle" in tags else .26 if trees else .23 if marsh else .29
        for x, y, seed in texture_points(bounds, pitch, spacing):
            if trees:
                name = "broadleaf" if "Jungle" in tags or seed % 3 else "conifer"
                stamp(painter, name, x, y, pitch * (.165 + seed % 4 * .018))
            elif marsh:
                stamp(painter, "reeds", x, y, pitch * .138)
            else:
                stamp(painter, "steppe", x, y, pitch * .078)

    stony = "Stony Hills" in tags or "Stony Desert" in tags
    lakes = "Lakes" in tags or "Intensive Lakes" in tags
    if stony or lakes:
        shade = QColor("#016b9c" if lakes else "#9b8069")
        spacing = .16 if "Intensive Lakes" in tags else .225 if lakes else .17
        painter.save()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(shade)
        for x, y, seed in texture_points(bounds, pitch, spacing):
            width = pitch * (.043 + seed % 5 * .007)
            painter.save()
            painter.translate(x, y)
            painter.rotate(seed - 51)
            painter.drawEllipse(QPointF(), width * .6, width * .35)
            painter.restore()
        painter.restore()

    channels = "Waterways" in tags or "Irrigation Intensive" in tags
    if channels or "Bocage" in tags:
        painter.setPen(QPen(QColor("#23758f" if channels else "#426235"), pitch * .012))
        for x, y, seed in texture_points(bounds, pitch, .34):
            painter.drawLine(QPointF(x - pitch * .11, y + pitch * .07),
                             QPointF(x + pitch * .14, y - pitch * .08))
            if seed % 2:
                painter.drawLine(QPointF(x - pitch * .04, y - pitch * .07),
                                 QPointF(x + pitch * .01, y + pitch * .15))


def render_generated_map(path, cells, modern_land, historical, historical_land, pitch,
                         title="Generated terrain", *, sheet_frames=None, route_traces=()):
    """Render the selected grid and exact geographic land masks without artwork."""
    bounds = QRectF(cells[0][1].boundingRect())
    for _, polygon, _ in cells[1:]:
        bounds = bounds.united(polygon.boundingRect())
    scale = min(130 / pitch, 2200 / max(bounds.width(), bounds.height()))
    width = ceil(bounds.width() * scale) + 56
    height = ceil(bounds.height() * scale) + 101
    image = QImage(width, height, QImage.Format.Format_ARGB32)
    image.fill(PAPER)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    painter.setFont(map_font(17))
    painter.setPen(GRID)
    painter.drawText(28, 32, title)
    painter.save()
    painter.translate(28, 49)
    painter.scale(scale, scale)
    painter.translate(-bounds.left(), -bounds.top())
    for _, polygon, props in cells:
        tags = props["terrain_suggestion"]
        fill = land_fill(tags)
        painter.save()
        painter.setClipPath(polygon)
        painter.fillPath(polygon, SEA)
        painter.fillPath(modern_land, fill)
        painter.save()
        painter.setClipPath(modern_land, Qt.ClipOperation.IntersectClip)
        terrain_marks(painter, polygon.boundingRect(), tags, pitch)
        painter.restore()
        if not historical.isEmpty():
            painter.save()
            painter.setClipPath(historical, Qt.ClipOperation.IntersectClip)
            painter.fillPath(historical, SEA)
            painter.fillPath(historical_land, fill)
            painter.setClipPath(historical_land, Qt.ClipOperation.IntersectClip)
            terrain_marks(painter, polygon.boundingRect(), tags, pitch)
            painter.restore()
        painter.restore()
    # A source sheet boundary can cut through land. Suppress the artificial
    # coastline stroke within a narrow strip around that boundary.
    seam_stroker = QPainterPathStroker()
    seam_stroker.setWidth(pitch * .025)
    seam = seam_stroker.createStroke(historical if sheet_frames is None else sheet_frames)
    painter.setPen(QPen(COAST, 1.25 / scale))
    for _, polygon, _ in cells:
        painter.save()
        stroke_area = polygon.subtracted(seam)
        painter.setClipPath(stroke_area.subtracted(historical))
        painter.drawPath(modern_land)
        if not historical.isEmpty():
            painter.setClipPath(stroke_area.intersected(historical))
            painter.drawPath(historical_land)
        painter.restore()
    painter.setPen(QPen(GRID, 1.25 / scale))
    for _, polygon, _ in cells:
        painter.drawPath(polygon)
    if route_traces:
        footprint = QPainterPath()
        for _, polygon, _ in cells:
            footprint.addPath(polygon)
        painter.save()
        painter.setClipPath(footprint)
        for family, points in route_traces:
            color = {"rail": "#392923", "road": "#79582d", "ferry": "#f7efb9"}[family]
            painter.setPen(QPen(QColor(color), 2.2 / scale, Qt.PenStyle.DashLine))
            line = QPainterPath(QPointF(*points[0]))
            for point in points[1:]:
                line.lineTo(QPointF(*point))
            painter.drawPath(line)
        painter.restore()
    for _, polygon, props in cells:
        center = polygon.boundingRect().center()
        painter.save()
        label_point = QPointF(center.x(), center.y() - pitch * .32)
        painter.translate(label_point)
        painter.scale(1 / scale, 1 / scale)
        painter.setFont(map_font(11))
        label_land = historical_land if historical.contains(label_point) else modern_land
        on_land = label_land.contains(label_point)
        ink = GRID if on_land and land_fill(props["terrain_suggestion"]).lightness() >= 104 else QColor("#eff1dc")
        # A small text halo keeps labels legible over continuous foliage.
        label = props["printed_hex"]
        box = QRectF(-59, -8, 118, 16)
        flags = Qt.AlignmentFlag.AlignCenter
        painter.setPen(land_fill(props["terrain_suggestion"]) if on_land else SEA)
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            painter.drawText(box.translated(dx, dy), flags, label)
        painter.setPen(ink)
        painter.drawText(box, flags, label)
        painter.restore()
    painter.restore()
    painter.setFont(map_font(11))
    painter.drawText(28, height - 16, f"{pitch / 1000:.2f} km between hex centers")
    painter.end()
    if not image.save(str(path)):
        raise OSError(f"Failed to save {path}")


def render_style_sheet(path, grid, pitch):
    """Render synthetic swatches through the same map renderer."""
    terrain = [(name,) for name in LAND_COLORS]
    terrain.extend([("Hills", "Woods"), ("Woods",), ("Woods",),
                    ("Steppe",), ("Steppe",), ("Swamp",)])
    cells = []
    land = QPainterPath()
    for index, tags in enumerate(terrain):
        if index < len(LAND_COLORS):
            x, y = index % 6 * pitch * 1.23, index // 6 * pitch * 1.32
        else:
            seam_index = index - len(LAND_COLORS)
            x = (seam_index + seam_index // 3 * .53) * pitch
            y = 5.35 * pitch
        polygon = QPainterPath()
        polygon.addPolygon(QPolygonF([QPointF(*p) for p in hex_vertices(grid, x, y)]))
        polygon.closeSubpath()
        surface = "Water" if tags == ("Lake/Sea",) else "Land"
        if surface == "Land":
            land.addPath(polygon)
        cells.append((None, polygon, {"printed_hex": " + ".join(tags), "surface_suggestion": surface,
                                      "terrain_suggestion": tags}))
    render_generated_map(path, cells, land, QPainterPath(), QPainterPath(), pitch, "Terrain style sheet")
