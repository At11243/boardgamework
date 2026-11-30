"""Compare rapid-reviewer transport candidates with recorded map connections.

The recorded connections are leads for visual review. Missing records provide
no negative labels. This audit writes neither predictions nor map data.
"""
from collections import Counter
from itertools import groupby
import json
from pathlib import Path

from PySide6.QtGui import QImageReader

from audit_tools.terrain import crop_hex, rgb_array
from maps.campaign_grid_definitions import barbarossa_grids
from rapid_map_reviewer import detect_edge_crossings


def main():
    QImageReader.setAllocationLimit(2048)
    connections = json.loads(Path("map_transport.json").read_text(encoding="utf-8"))["connections"]
    keys = {tuple(connection[f"{end}_key"]) for connection in connections for end in ("source", "target")}
    predictions = {}
    for board, board_keys in groupby(sorted(keys), key=lambda key: key[0]):
        reader = QImageReader(str(Path("assets/maps") / barbarossa_grids[board]["filename"]))
        image = reader.read()
        if image.isNull():
            raise SystemExit(f"Could not read original artwork for {board}: {reader.errorString()}")
        for key in board_keys:
            crop, _, geometry = crop_hex(image, key, padding=12)
            if crop is None:
                continue
            x0, y0, _, _ = geometry["bbox"]
            cx, cy = geometry["center"]
            _, candidates, _ = detect_edge_crossings(
                rgb_array(crop).astype(float), x0, y0, cx, cy, geometry["vertices"],
            )
            predictions[key] = candidates

    summary = Counter()
    for connection in connections:
        endpoints = [
            (tuple(connection[f"{end}_key"]), str(connection[f"{end}_side"]))
            for end in ("source", "target")
        ]
        if any(key not in predictions for key, _ in endpoints):
            summary["clipped"] += 1
            continue
        calls = [predictions[key].get(side) for key, side in endpoints]
        summary[f"{sum(call is not None for call in calls)} endpoints detected"] += 1
        if all(call == connection["type"] for call in calls):
            summary["both endpoints match recorded type"] += 1
    print(json.dumps({"recorded_connections": len(connections), "comparison": dict(summary)}, indent=2))


if __name__ == "__main__":
    main()
