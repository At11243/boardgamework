"""Score strict candidates and prepare a frozen visual pilot, without map writes."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QRectF
from PySide6.QtGui import QGuiApplication, QImage, QImageReader, QPainter, QColor, QFont, QFontDatabase

from audit_tools.map_vision_pilot import edge_sample
from audit_tools.model_agreement import load_cnn
from audit_tools.preview_feature_free import ROOT
from audit_tools.terrain import region_for
from maps.campaign_grid_definitions import barbarossa_grids
from maps.hex_model import hex_center


def order(row):
    return sha256(json.dumps(row["key"]).encode()).hexdigest()


def main():
    app = QGuiApplication.instance() or QGuiApplication([])
    QFontDatabase.addApplicationFont("C:/Windows/Fonts/arial.ttf")
    QImageReader.setAllocationLimit(2048)
    preview = json.loads((ROOT / "feature-free-preview.json").read_bytes())
    if sha256(Path("map_terrain.json").read_bytes()).hexdigest() != preview["terrain_sha256"]:
        raise ValueError("Map changed since candidate preview.")
    model = ROOT / "expanded.npz"
    classifier = load_cnn(model, average_reflections=True, expected_classes={"No crossing", "Crossing"})
    comparison = json.loads((ROOT / "crossing_comparison.json").read_bytes())
    cutoff = comparison["models"]["expanded"]["empty_margin_cutoff"]
    groups = defaultdict(list)
    for row in preview["candidates"]:
        groups[row["key"][0]].append(row)
    scored = []
    for board, rows in groups.items():
        image = QImage(str(Path("assets/maps") / barbarossa_grids[board]["filename"]))
        for row in rows:
            edges, flags = [], []
            for side in range(6):
                pixels = edge_sample(image, row["key"], side)
                if pixels is None:
                    edges.append({"side": side, "deferred": "unavailable artwork"})
                    flags.append(side)
                    continue
                label, margin = classifier(pixels)
                opposite, opposite_margin = classifier(pixels[::-1, ::-1])
                edges.append({"side": side, "prediction": label, "margin": margin,
                              "opposite_prediction": opposite, "opposite_margin": opposite_margin})
                if label != "No crossing" or opposite != "No crossing" or min(margin, opposite_margin) < cutoff:
                    flags.append(side)
            scored.append({**row, "cnn_edges": edges, "cnn_deferred_sides": flags})
        print(board, "scored", len(rows), flush=True)
        del image
    # Review every underrepresented uniform-paint class. Steppe receives a
    # preselected 100-hex, board-stratified pilot plus every model disagreement.
    pilot_keys = {tuple(r["key"]) for r in scored if r["terrain"] != "Steppe"}
    steppe_groups = defaultdict(list)
    for row in scored:
        if row["terrain"] == "Steppe":
            steppe_groups[row["key"][0]].append(row)
    selected = set()
    for rows in steppe_groups.values():
        selected.update(tuple(r["key"]) for r in sorted(rows, key=order)[:15])
    for row in sorted([r for rows in steppe_groups.values() for r in rows], key=order):
        if len(selected) >= 100:
            break
        selected.add(tuple(row["key"]))
    pilot_keys.update(selected)
    groups = {"pilot": [r for r in scored if tuple(r["key"]) in pilot_keys],
              "cnn-review": [r for r in scored if r["cnn_deferred_sides"] and tuple(r["key"]) not in pilot_keys]}
    manifest = {"terrain_sha256": preview["terrain_sha256"], "transport_sha256": preview["transport_sha256"],
                "model": str(model), "model_sha256": sha256(model.read_bytes()).hexdigest(),
                "cutoff": cutoff, "candidates": scored, "sheets": {}}
    for kind, rows in groups.items():
        board = None
        for start in range(0, len(rows), 48):
            sheet = QImage(1360, 1230, QImage.Format.Format_RGB32)
            sheet.fill(QColor("white"))
            painter = QPainter(sheet)
            painter.setFont(QFont("Arial", 9))
            name = f"{kind}-{start // 48 + 1:02d}"
            panels = []
            for i, row in enumerate(rows[start:start + 48]):
                key = row["key"]
                if board != key[0]:
                    board = key[0]
                    image = QImage(str(Path("assets/maps") / barbarossa_grids[board]["filename"]))
                x, y = hex_center(region_for(key)["grid"], *key[2:])
                X, Y = i % 8 * 170, i // 8 * 205
                painter.drawImage(QRectF(X + 3, Y, 164, 176), image, QRectF(x - 82, y - 88, 164, 176))
                painter.drawText(X + 3, Y + 189, f'{i + 1}: {key[0]} {key[2]},{key[3]}')
                panels.append({"panel": i + 1, "key": key, "terrain": row["terrain"]})
            painter.end()
            sheet.save(str(ROOT / (name + ".png")))
            manifest["sheets"][name] = panels
    (ROOT / "verification-manifest.json").write_text(json.dumps(manifest, indent=2))
    print(json.dumps({"candidate_count": len(scored), "manual_pilot": len(groups["pilot"]),
                      "additional_CNN_reviews": len(groups["cnn-review"]),
                      "model_clear": sum(not r["cnn_deferred_sides"] for r in scored),
                      "terrain_scope": dict(Counter(r["terrain"] for r in scored))}, indent=2))


if __name__ == "__main__":
    main()
