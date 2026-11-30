"""Find full native panels with a high-mountain band for manual side review."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import sys

import numpy as np
from PySide6.QtGui import QImage, QImageReader

from audit_tools.campaign_review import campaign_cells, pending_components
from audit_tools.clean_woods import legible_number_box
from audit_tools.preview_feature_free import has_positive_details
from audit_tools.terrain import crop_hex, rgb_array
from audit_tools.verify_native_land import core_masks
from maps.artwork_symbols import blue_ink
from maps.campaign_grid_definitions import barbarossa_grids

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT.parent / "blind-15197-review"))
from apply_sample_transport import editor_neighbor

PAINTS = {
    "Clear": (197,197,162), "Steppe": (206,204,164), "Hills": (153,157,111),
    "Mountain": (119,123,79), "Desert Mountain": (150,143,108), "Desert Hills": (183,173,129)
}
HIGH = ((83,71,46),(75,62,37))


def high_sides(mask, geometry):
    vertices = np.array(geometry["vertices"]) - geometry["bbox"][:2]
    data = {}
    for side, (start, end) in enumerate(zip(vertices,np.roll(vertices,-1,axis=0))):
        delta = end - start
        normal = np.array((-delta[1],delta[0])) / np.linalg.norm(delta)
        at = start + np.linspace(.15,.85,27)[None,:,None] * delta
        at = at + np.arange(-13,14)[:,None,None] * normal
        x,y = np.rint(at).astype(int).transpose(2,0,1)
        p = mask[y,x].sum(axis=0)
        data[side] = (int(np.median(p)),float(np.mean(p>=5)))
    return data


def main():
    raw = Path("map_terrain.json").read_bytes()
    network = Path("map_transport.json").read_bytes()
    records = {tuple(r["key"]):r["properties"] for r in json.loads(raw)["hexes"]}
    cells = set(campaign_cells(Path("assets/maps")))
    by_board = defaultdict(list)
    for key in sorted(cells):
        props = records.get(key,{})
        p = pending_components(props)
        if p["details"] and props.get("surface") in (None,"","Unknown","Land") and not has_positive_details(props):
            by_board[key[0]].append((key,props,p))
    QImageReader.setAllocationLimit(2048)
    selected = defaultdict(list)
    for board, rows in sorted(by_board.items()):
        print(board,flush=True)
        image = QImage(str(Path("assets/maps") / barbarossa_grids[board]["filename"]))
        for key, props, p in rows:
            crop,_,geometry = crop_hex(image,key,padding=17)
            if crop is None:
                continue
            rgb = rgb_array(crop)
            high = np.logical_or.reduce([np.all(rgb==ink,axis=2) for ink in HIGH])
            if high.sum() < 140 or not legible_number_box(rgb,geometry):
                continue
            parts = rgb.shape, geometry["bbox"], geometry["vertices"]
            body,digits = core_masks(*parts,inset=5)
            rim,_ = core_masks(*parts,inset=0)
            if (blue_ink(rgb) & (rgb[...,0]<110) & rim).sum() > 15:
                continue
            vals = rgb[body & ~digits]
            dark = ((np.ptp(vals,axis=1)<28) & (vals.max(axis=1)<145)).sum()
            if dark > 190:
                continue
            choices = {label:np.all(vals==paint,axis=1).mean() for label,paint in PAINTS.items()}
            main = max(choices,key=choices.get)
            if choices[main] < .40:
                continue
            if main == "Clear" and choices["Mountain"] >= .15:
                main = "Mountain"
            if main == "Clear" and choices["Hills"] >= .22:
                main = "Hills"
            tags = [main]
            trees = np.count_nonzero(((vals==(2,79,3)).all(axis=1) | (vals==(27,79,22)).all(axis=1)))
            if trees >= 325:
                tags = ["Woods"] if main == "Clear" else [main,"Woods"]
            elif trees > 38:
                continue
            if props.get("terrain") and set(props["terrain"])!=set(tags):
                continue
            tags = props.get("terrain") or tags
            info = high_sides(high,geometry)
            labels = [side for side,(median,fraction) in info.items() if median>=9 and fraction>=.7]
            if not labels or any(3<=median<9 for median,_ in info.values()):
                continue
            for side in labels:
                pair = editor_neighbor(key,side)
                if not pair or pair[0] not in cells:
                    break
                reverse = records.get(pair[0],{})
                current = props.get("hexsides",{}).get(str(side),{}).get("high_mountain")
                opposite = reverse.get("hexsides",{}).get(str(pair[1]),{}).get("high_mountain")
                if current not in (None,"Unknown","Present") or opposite not in (None,"Unknown","Present"):
                    break
                if reverse.get("review_status")=="Verified" and opposite!="Present":
                    break
            else:
                selected[tuple(tags)].append(dict(key=key,terrain=tags,surface="Land",pending=p,high_side_hint=labels))
        del image
    for tags, rows in selected.items():
        print(tags,len(rows),flush=True)
    result = dict(candidates=[row for rows in selected.values() for row in rows],
                  terrain_sha256=sha256(raw).hexdigest(),transport_sha256=sha256(network).hexdigest())
    (ROOT/"high-bands-preview.json").write_text(json.dumps(result,indent=2),encoding="utf-8")


if __name__ == "__main__":
    main()
