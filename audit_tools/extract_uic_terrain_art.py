"""Extract individual authorized terrain motifs from the local UICFB p4 chart."""
from pathlib import Path

import pymupdf
from PySide6.QtGui import QColor, QImage

ROOT = Path(__file__).resolve().parents[1]
# Pixel rectangles in the 2278 × 1602 backing image. The bounding boxes avoid
# the printed grid and caption ink which are already baked into this image.
MOTIFS = {
    "broadleaf": ((1485, 511, 35, 32), "#c9c9a5", "#1a5317"),
    "conifer": ((1614, 534, 34, 43), "#c9c9a5", "#1a5317"),
    "steppe": ((1700, 120, 16, 18), "#cfcea9", "#627854"),
    "reeds": ((1654, 940, 31, 25), "#c9c9a5", "#676f04"),
}


def extract_chart():
    with pymupdf.open(ROOT / "reference/charts/UICFB.pdf") as document:
        page = document[3]
        image = next(item for item in page.get_image_info(xrefs=True) if item["width"] == 2277)
        left, top, right, bottom = image["bbox"]
        resource = next(row[7] for row in page.get_images() if row[0] == image["xref"])
        new_content = document.get_new_xref()
        document.update_object(new_content, "<<>>")
        document.update_stream(new_content, (
            f"q {right-left} 0 0 {bottom-top} {left} {page.rect.height-bottom} cm /{resource} Do Q"
        ).encode())
        page.set_contents(new_content)
        clip = pymupdf.Rect(24.54, 67.18, 570.74, 451.23)
        return QImage.fromData(page.get_pixmap(matrix=pymupdf.Matrix(4.17, 4.17), clip=clip).tobytes("png"))


def isolate_motif(chart, rect, ground, ink):
    sprite = chart.copy(*rect).convertToFormat(QImage.Format.Format_ARGB32)
    background, foreground = QColor(ground), QColor(ink)
    levels = (background.red(), background.green(), background.blue())
    delta = tuple(a - b for a, b in zip((foreground.red(), foreground.green(), foreground.blue()), levels))
    norm = sum(d * d for d in delta)
    for y in range(sprite.height()):
        for x in range(sprite.width()):
            sample = sprite.pixelColor(x, y)
            rgb = sample.red(), sample.green(), sample.blue()
            alpha = min(1, max(0, sum((value - base) * d for value, base, d in zip(rgb, levels, delta)) / norm))
            color = QColor(foreground)
            color.setAlpha(round(255 * alpha) if alpha >= .09 and sample.green() > sample.red() else 0)
            sprite.setPixelColor(x, y, color)
    return sprite


def main():
    chart = extract_chart()
    if (chart.width(), chart.height()) != (2278, 1602):
        raise ValueError("Unexpected UICFB page 4 raster dimensions.")
    output = ROOT / "assets/generated_map/uic"
    output.mkdir(parents=True, exist_ok=True)
    for name, (rect, background, ink) in MOTIFS.items():
        if not isolate_motif(chart, rect, background, ink).save(str(output / f"{name}.png")):
            raise OSError(f"Could not write {name} motif.")


if __name__ == "__main__":
    main()
