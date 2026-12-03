"""Shared map-layer colors, transport strokes and viewport legend."""

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QGraphicsPathItem, QStyleOptionGraphicsItem, QWidget


TERRAIN_COLORS = {"Verified": QColor(30, 200, 90, 100), "Draft": QColor(255, 185, 25, 105)}
TERRAIN_UNREVIEWED = QColor(218, 81, 78, 55)
TRANSPORT_COLORS = {
    "Linked": QColor(32, 187, 124, 125),
    "Empty": QColor(143, 203, 163, 95),
    "Draft": QColor(255, 185, 0, 90),
}
TRANSPORT_UNREVIEWED = QColor(218, 81, 78, 60)
OWNERSHIP_COLORS = {
    "axis": QColor(226, 155, 67, 118), "allied": QColor(86, 163, 239, 125),
    "neutral": QColor(179, 176, 193, 125),
}
BORDER_COLOR = QColor(238, 173, 71)
BORDER_STYLES = {
    "International Border": (BORDER_COLOR, Qt.PenStyle.SolidLine),
    "Internal Border": (QColor("#dd97ef"), Qt.PenStyle.SolidLine),
    "Future Border": (QColor("#f1e7c2"), Qt.PenStyle.DashLine),
}


def border_pen(kind):
    color, style = BORDER_STYLES[kind]
    pen = QPen(color, 2, style)
    pen.setCosmetic(True)
    return pen
WEATHER_UNMAPPED = QColor(220, 65, 65, 35)
WEATHER_COLORS = {
    "A": QColor(120, 220, 255, 95), "SA": QColor(70, 140, 255, 95),
    "CC": QColor(150, 90, 235, 95), "GP": QColor(60, 200, 100, 95),
    "ST": QColor(245, 195, 50, 95), "HC": QColor(40, 175, 165, 95),
    "CD": QColor(245, 130, 50, 95), "MW": QColor(240, 80, 120, 95),
    "NW": QColor(210, 60, 200, 95),
}

SOLID, DASH, DOT = Qt.PenStyle.SolidLine, Qt.PenStyle.DashLine, Qt.PenStyle.DotLine
TRANSPORT_STYLES = {
    "Tarmac Road": ("#edc479", 4.8, SOLID),
    "Metalled Road": ("#edc479", 4.3, SOLID),
    "Gravel Road": ("#edc479", 3.7, DASH),
    "Track": ("#edc479", 3.2, DOT),
    "High Capacity Railway": ("#b4e4f8", 1.9, SOLID),
    "Low Capacity Railway": ("#b4e4f8", 1.9, DASH),
    "Broad Gauge High Cap RR": ("#e6bbf2", 1.9, SOLID),
    "Broad Gauge Low Cap RR": ("#e6bbf2", 1.9, DASH),
    "High Capacity Ferry": ("#a9e3ba", 2.6, DASH),
    "Ferry": ("#a9e3ba", 2.6, DOT),
}


def transport_pen(transport_type):
    color, width, pattern = TRANSPORT_STYLES[transport_type]
    pen = QPen(QColor(color), width, pattern, Qt.PenCapStyle.FlatCap)
    pen.setCosmetic(True)
    return pen


class TransportStroke(QGraphicsPathItem):
    def __init__(self, path, pen):
        super().__init__(path)
        self.setPen(pen)
        self.casing = QPen(pen)
        self.casing.setColor(QColor("#252b31"))
        self.casing.setWidthF(pen.widthF() + 1.1)
        if pen.style() != SOLID:
            # Keep both strokes' dash spacing identical in viewport pixels.
            self.casing.setDashPattern([n * pen.widthF() / self.casing.widthF() for n in pen.dashPattern()])
        self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)

    def paint(self, painter, option, widget=None):
        if QStyleOptionGraphicsItem.levelOfDetailFromTransform(painter.worldTransform()) >= .12:
            painter.setPen(self.casing)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(self.path())
        super().paint(painter, option, widget)


class MapLegend(QWidget):
    """Screen-aligned legend that stays fixed while scene contents pan and zoom."""

    def __init__(self, view):
        super().__init__(view)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAccessibleName("Map legend")
        self.entries = []
        self.layout_request = None
        self.hide()

    def show_sections(self, viewport, sections):
        request = (viewport, sections, self.font())
        if request == self.layout_request:
            return
        self.layout_request = request
        if not sections:
            self.hide()
            self.entries = []
            return
        metrics = self.fontMetrics()
        title_font = QFont(self.font())
        title_font.setBold(True)
        title_metrics = QFontMetrics(title_font)
        row_height = metrics.height() + 4
        sizes = [(max(title_metrics.horizontalAdvance(title) + 22,
                      max(metrics.horizontalAdvance(label) + 50 for label, _ in rows)),
                  16 + row_height * (1 + len(rows))) for title, rows in sections]
        available = viewport.adjusted(12, 12, -12, -12)
        inline = sum(w for w, _ in sizes) + 8 * (len(sizes) - 1) <= available.width()
        x, bottom = available.left(), available.bottom()
        entries = []
        for (title, rows), (width, height) in zip(sections, sizes):
            panel = QRect(x, bottom - height + 1, width, height)
            if not available.contains(panel):
                break
            entries.append((panel, title, rows))
            if inline:
                x += width + 8
            else:
                bottom -= height + 8
        if not entries:
            self.hide()
            self.entries = []
            return
        bounds = QRect(entries[0][0])
        for panel, _, _ in entries[1:]:
            bounds = bounds.united(panel)
        if self.geometry() != bounds:
            self.setGeometry(bounds)
        if entries != self.entries:
            self.entries = entries
            self.setAccessibleDescription(". ".join(f"{title}: {', '.join(label for label, _ in rows)}"
                                                    for _, title, rows in entries))
            self.update()
        if self.isHidden():
            self.show()
            self.raise_()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        body = self.font()
        title_font = QFont(body)
        title_font.setBold(True)
        metrics = self.fontMetrics()
        for panel, title, rows in self.entries:
            self.paint_section(painter, panel.translated(-self.pos()), title, rows, body, title_font, metrics)
        painter.end()

    @staticmethod
    def paint_section(painter, panel, title, rows, body, title_font, metrics):
        x, y = panel.x(), panel.y()
        painter.setPen(QPen(QColor("#68717b")))
        painter.setBrush(QColor(30, 36, 42, 242))
        painter.drawRoundedRect(QRectF(panel).adjusted(.5, .5, -.5, -.5), 5, 5)
        painter.setFont(title_font)
        painter.setPen(QColor("#f1e7d2"))
        text_y = y + 8 + metrics.ascent()
        painter.drawText(QPointF(x + 11, text_y), title)
        painter.setFont(body)
        for label, sample in rows:
            text_y += metrics.height() + 4
            center = text_y - metrics.ascent() / 2 + 1
            painter.setPen(QPen(QColor("#9ba5af")))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            if isinstance(sample, QPen):
                painter.setPen(sample)
                painter.drawLine(QPointF(x + 11, center), QPointF(x + 31, center))
            else:
                if sample is not None:
                    color = QColor(sample)
                    color.setAlpha(230)
                    painter.setBrush(color)
                painter.drawRoundedRect(QRectF(x + 11, center - 4, 17, 8), 2, 2)
            painter.setPen(QColor("#f1ece3"))
            painter.drawText(QPointF(x + 38, text_y), label)
