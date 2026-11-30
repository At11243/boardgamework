"""Read both live map files through MainWindow and sample the review overlays."""

from hashlib import sha256
import json
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QRectF, QPointF
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication, QMessageBox

from audit_tools.campaign_review import pending_components
from audit_tools.terrain import region_for
from main import MainWindow
from maps.hex_model import hex_center


def fingerprint(paths):
    return {str(path): sha256(path.read_bytes()).hexdigest() for path in paths}


def sample(view, key):
    x, y = hex_center(region_for(key)["grid"], *key[2:])
    offset_x, offset_y = view.board_records[key[0]]["origin"]
    x, y = x + offset_x, y + offset_y
    assert view.find_hex_at(QPointF(x,y))["key"] == key
    image = QImage(7, 7, QImage.Format.Format_RGB32)
    image.fill(QColor("white"))
    painter = QPainter(image)
    painter.translate(3-x, 3-y)
    view.drawForeground(painter, QRectF(x-3,y-3,7,7))
    painter.end()
    return image.pixelColor(3,3).getRgb()[:3]


def main():
    paths = [Path(p) for p in ("map_terrain.json","map_transport.json")]
    before = fingerprint(paths)
    dialogs = []
    app = QApplication.instance() or QApplication([])
    QMessageBox.critical = lambda _owner,title,message,*_: dialogs.append((title,str(message)))
    window = MainWindow()
    assert window.terrain_storage_ready and not dialogs, dialogs
    window.open_campaign()
    view = window.map_view
    assert len(view.board_records) == 8 and not dialogs, dialogs
    linked = {row[end+"_key"] for row in view.transport_segments.values() for end in ("source","target")}
    choices = {}
    for key, props in view.map_definitions.items():
        if key[0] not in ("Map 5","Map 6","Map 8","Map 9"):
            continue
        missing = pending_components(props)
        if not any(missing.values()):
            label = "verified_linked" if key in linked else "verified_empty"
        elif (missing["terrain"] and missing["transport"] and props.get("review_status") is None
              and props.get("transport_review_status") in (None,"Unknown")):
            label = "unreviewed"
        else:
            continue
        if label not in choices:
            x, y = hex_center(region_for(key)["grid"], *key[2:])
            dx, dy = view.board_records[key[0]]["origin"]
            found = view.find_hex_at(QPointF(x+dx,y+dy))
            if found and found["key"] == key:
                choices[label] = key
        if len(choices) == 3:
            break
    assert len(choices) == 3
    view.set_review_overlay(True)
    terrain = {name:sample(view,key) for name,key in choices.items()}
    view.set_transport_review_overlay(True)
    transport = {name:sample(view,key) for name,key in choices.items()}
    assert terrain["verified_empty"] == terrain["verified_linked"] != terrain["unreviewed"]
    assert len(set(transport.values())) == 3
    assert fingerprint(paths) == before
    answer = dict(terrain_storage_ready=window.terrain_storage_ready, boards=len(view.board_records),
                  terrain_records=len(view.map_definitions), rendered_routes=len(view.transport_segments),
                  keys=choices, terrain_rgb=terrain, transport_rgb=transport, live_fingerprints=before,
                  interactive_desktop_covered=False)
    (Path(__file__).parent/"live-campaign-smoke.json").write_text(json.dumps(answer,indent=2),encoding="utf-8")
    print(json.dumps(answer,indent=2))


if __name__ == "__main__":
    main()
