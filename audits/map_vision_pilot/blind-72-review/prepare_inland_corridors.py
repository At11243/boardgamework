"""Retrieve new native inland panels with continuous lines for manual review."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import sys

from PySide6.QtGui import QImage, QImageReader

from audit_tools.campaign_review import campaign_cells, pending_components
from audit_tools.preview_feature_free import has_positive_details
from audit_tools.terrain import crop_hex, rgb_array
from maps.campaign_grid_definitions import barbarossa_grids


ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT.parent / "blind-15197-review"))
from prepare_remaining_inland import panel_hint


def main():
    raw, graph = [Path(p).read_bytes() for p in ("map_terrain.json", "map_transport.json")]
    data = {tuple(r["key"]): r["properties"] for r in json.loads(raw)["hexes"]}
    incident = {tuple(r[f"{e}_key"]) for r in json.loads(graph)["connections"]
                for e in ("source", "target")}
    seen = set()
    for folder in (ROOT, ROOT.parent / "blind-15197-review"):
        for path in folder.glob("*manifest.json"):
            manifest = json.loads(path.read_bytes())
            for panels in manifest.get("sheets", {}).values():
                if isinstance(panels, list):
                    seen.update(tuple(r["key"]) for r in panels if "key" in r)
    assigned = defaultdict(list)
    for key in campaign_cells(Path("assets/maps")):
        if key in seen:
            continue
        props = data.get(key, {})
        pending = pending_components(props)
        if (not pending["details"] or has_positive_details(props)
                or props.get("surface") not in (None, "", "Land", "Unknown")
                or pending["transport"] and key in incident):
            continue
        assigned[key[0]].append((key, props, pending))
    QImageReader.setAllocationLimit(2048)
    candidates = defaultdict(list)
    for board, entries in sorted(assigned.items()):
        image = QImage(str(Path("assets/maps") / barbarossa_grids[board]["filename"]))
        counts = Counter()
        for key, record, pending in entries:
            patch, _, geometry = crop_hex(image, key, padding=4)
            if patch is None:
                continue
            native = rgb_array(patch)
            result = panel_hint(native, geometry)
            if result is None:
                continue
            tags, ink = result
            if ink > 1520 or record.get("terrain") not in (None, [], tags):
                continue
            counts[tuple(tags)] += 1
            candidates[tuple(tags)].append(dict(
                key=key, pending=pending, terrain=tags, surface="Land", native_neutral_ink=ink
            ))
        print(board, dict(counts), flush=True)
        del image
    selected = []
    for tags, rows in sorted(candidates.items()):
        ordered = sorted(rows, key=lambda r: (r["native_neutral_ink"], r["key"]))
        group = sorted(ordered[:192], key=lambda r: r["key"])
        selected.extend(group)
        print(tags, len(rows), len(group), flush=True)
    output = ROOT / "inland-corridor-preview.json"
    with output.open("x", encoding="utf-8") as handle:
        json.dump(dict(candidates=selected, terrain_sha256=sha256(raw).hexdigest(),
                       transport_sha256=sha256(graph).hexdigest()), handle, indent=2)


if __name__ == "__main__":
    main()
