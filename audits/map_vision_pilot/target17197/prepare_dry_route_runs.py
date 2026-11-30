"""Locate dry native route runs for direct inspection of both approaches."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import sys

import numpy as np
from PySide6.QtGui import QImage, QImageReader

from audit_tools.campaign_review import campaign_cells, pending_components
from audit_tools.map_vision_pilot import crossing_stroke_review, edge_sample
from audit_tools.preview_feature_free import has_positive_details
from audit_tools.terrain import crop_hex, rgb_array
from audit_tools.verify_native_land import core_masks
from maps.campaign_grid_definitions import barbarossa_grids

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT.parent/"blind-15197-review"))
from apply_sample_transport import editor_neighbor
from prepare_remaining_inland import panel_hint


def main():
    ground = Path("map_terrain.json").read_bytes()
    network = Path("map_transport.json").read_bytes()
    records = {tuple(r["key"]):r["properties"] for r in json.loads(ground)["hexes"]}
    incident = {(tuple(r[e+"_key"]),r[e+"_side"]) for r in json.loads(network)["connections"]
                for e in ("source","target")}
    occupied = {k for k,_ in incident}
    reviewed = set()
    for prefix in ("campaign-review-20261128-target16197-", "campaign-review-20261128-target17197-"):
        for path in Path("map_batches").glob(prefix+"*.json"):
            batch = json.loads(path.read_bytes())
            for row in batch.get("deferred", []):
                if isinstance(row,dict) and "key" in row:
                    reviewed.add(tuple(row["key"]))
    cells = set(campaign_cells(Path("assets/maps")))
    inputs = defaultdict(list)
    for key in sorted(cells-reviewed):
        props = records.get(key,{})
        pending = pending_components(props)
        if (pending["details"] and pending["transport"] and key not in occupied
                and not has_positive_details(props) and props.get("surface") in (None,"","Unknown","Land")):
            inputs[key[0]].append((key,props,pending))
    QImageReader.setAllocationLimit(2048)
    groups = defaultdict(list)
    for board,rows in sorted(inputs.items()):
        artwork = QImage(str(Path("assets/maps")/barbarossa_grids[board]["filename"]))
        candidates = Counter()
        for key,props,pending in rows:
            crop,_,geometry = crop_hex(artwork,key,padding=4)
            if crop is None:
                continue
            native = rgb_array(crop)
            hint = panel_hint(native,geometry)
            if hint is None:
                continue
            tags,ink = hint
            if not 230<=ink<=1550 or (props.get("terrain") and set(props["terrain"])!=set(tags)):
                continue
            core,digits = core_masks(native.shape,geometry["bbox"],geometry["vertices"],inset=4)
            body = native[core & ~digits]
            if ((body==(83,71,46)).all(axis=1) | (body==(75,62,37)).all(axis=1)).sum()>28:
                continue
            if (np.abs(body.astype(np.int16)-(110,144,122)).max(axis=1)<=8).sum()>12:
                continue
            history={}
            held=False
            for side in range(6):
                strip = edge_sample(artwork,key,side,depth=20,endpoint_margin=2)
                if strip is None:
                    held=True
                    break
                observation = crossing_stroke_review(strip)
                if observation is None:
                    continue
                pair = editor_neighbor(key,side)
                if pair is None or pair[0] not in cells or (
                    records.get(pair[0],{}).get("transport_review_status") == "Verified" and pair not in incident
                ):
                    held=True
                    break
                history[side]=observation
            if held or not 1<=len(history)<=3:
                continue
            tags=props.get("terrain") or tags
            groups[tuple(tags)].append(dict(key=key,pending=pending,terrain=tags,surface="Land",
                                           ink=ink,stroke_hints=history))
            candidates[tuple(tags)]+=1
        print(board,dict(candidates),flush=True)
        del artwork
    options=[]
    for tags, rows in sorted(groups.items()):
        print(tags,len(rows),flush=True)
        rows.sort(key=lambda x:(len(x["stroke_hints"])!=2, x["ink"], x["key"]))
        options.extend(sorted(rows[:250],key=lambda x:x["key"]))
    out=dict(candidates=options,terrain_sha256=sha256(ground).hexdigest(),
             transport_sha256=sha256(network).hexdigest())
    (ROOT/"dry-route-preview.json").write_text(json.dumps(out,indent=2),encoding="utf-8")
    print("Panels",len(options),flush=True)


if __name__=="__main__":
    main()
