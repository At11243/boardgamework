"""Retrieve overlooked native river and wadi corridors for direct artwork review."""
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

ROOT=Path(__file__).parent
sys.path.insert(0,str(ROOT.parent/"blind-15197-review"))
from apply_sample_transport import editor_neighbor
from prepare_remaining_inland import PAINTS

PAINT={**PAINTS,"Desert Hills":(183,173,129),"Desert Mountain":(150,143,108)}


def classify(image, geometry):
    parts=image.shape,geometry["bbox"],geometry["vertices"]
    interior,digits=core_masks(*parts,inset=5)
    body=image[interior & ~digits]
    if not len(body):
        return None
    red, green, blue = np.moveaxis(image.astype(np.int16),-1,0)
    river=blue_ink(image) & (red<110) & (green>78)
    wadi=np.max(np.abs(image.astype(np.int16)-(110,144,122)),axis=2)<=8
    if river.sum()<60 and wadi.sum()<60:
        return None
    if not legible_number_box(image,geometry):
        return None
    core,_=core_masks(*parts,inset=15)
    if (river & core).sum()>260:
        return None
    if np.count_nonzero((body==(83,71,46)).all(axis=1) | (body==(75,62,37)).all(axis=1))>80:
        return None
    neutral=int(((body.max(axis=1)<135) & (np.ptp(body,axis=1)<25)).sum())
    if neutral>330:
        return None
    paints={k:np.all(body==v,axis=1).mean() for k,v in PAINT.items()}
    base=max(paints,key=paints.get)
    if paints[base]<.39:
        return None
    if base=="Clear" and paints["Hills"]>=.21:
        base="Hills"
    if base=="Clear" and paints["Mountain"]>=.14:
        base="Mountain"
    forest=((body==(2,79,3)).all(axis=1) | (body==(27,79,22)).all(axis=1)).sum()
    if 40<forest<270:
        return None
    terrain=["Woods"] if base=="Clear" and forest>=270 else [base]
    if base!="Clear" and forest>=270:
        terrain.append("Woods")
    swamp=(body==(113,119,51)).all(axis=1).sum()
    if swamp>=120:
        terrain=["Swamp"] if terrain==["Clear"] else [*terrain,"Swamp"]
    if base=="Sandy Desert" and (body==(217,215,174)).all(axis=1).sum()>95:
        terrain=["Salt Marsh"]
    if base=="Desert" and (body==(150,133,116)).all(axis=1).sum()>460:
        terrain=["Stony Desert"]
    points=np.array(geometry["vertices"])-geometry["bbox"][:2]
    edges={}
    for side,(a,b) in enumerate(zip(points,np.roll(points,-1,axis=0))):
        delta=b-a
        normal=np.array((-delta[1],delta[0]))/np.linalg.norm(delta)
        sample=a+np.linspace(.16,.84,29)[None,:,None]*delta
        sample=sample+np.arange(-21,22)[:,None,None]*normal
        x,y=np.rint(sample).astype(int).transpose(2,0,1)
        widths=river[y,x].sum(axis=0)
        wadis=wadi[y,x].sum(axis=0)
        if np.mean(wadis>=2)>.62 and np.median(wadis)>=3:
            edges[side]="Wadi"
        elif np.mean(widths>=3)>.60:
            middle=np.median(widths)
            if 5<=middle<=10 and np.percentile(widths,75)<=13:
                edges[side]="Minor River"
            elif 13<=middle<=20 and np.percentile(widths,75)<=23:
                edges[side]="Major River"
            else:
                return None
    return (terrain,edges,neutral) if edges else None


def main():
    raw=Path("map_terrain.json").read_bytes()
    graph=Path("map_transport.json").read_bytes()
    data={tuple(r["key"]):r["properties"] for r in json.loads(raw)["hexes"]}
    incident={tuple(r[f"{e}_key"]) for r in json.loads(graph)["connections"] for e in ("source","target")}
    seen=set()
    old=ROOT.parent/"blind-72-review"
    for name in ("river-branch-manifest.json","river-reach-manifest.json"):
        index=json.loads((old/name).read_bytes())
        seen.update(tuple(r["key"]) for r in index["candidates"])
    cells=set(campaign_cells(Path("assets/maps")))
    buckets=defaultdict(list)
    for key in sorted(cells-seen):
        p=data.get(key,{})
        pending=pending_components(p)
        if (pending["details"] and p.get("surface") in (None,"","Unknown","Land")
                and not has_positive_details(p) and (not pending["transport"] or key not in incident)):
            buckets[key[0]].append((key,p,pending))
    candidates=[]
    QImageReader.setAllocationLimit(2048)
    for board,rows in sorted(buckets.items()):
        image=QImage(str(Path("assets/maps")/barbarossa_grids[board]["filename"]))
        stats=Counter()
        for key,props,pending in rows:
            crop,_,geometry=crop_hex(image,key,padding=24)
            if crop is None:
                continue
            info=classify(rgb_array(crop),geometry)
            if info is None:
                continue
            tags,edges,ink=info
            if props.get("terrain") and set(props["terrain"])!=set(tags):
                continue
            for side,kind in edges.items():
                reciprocal=editor_neighbor(key,side)
                if reciprocal is None or reciprocal[0] not in cells:
                    break
                pair,rev=reciprocal
                neighbor=data.get(pair,{})
                other=neighbor.get("hexsides",{}).get(str(rev),{}).get("waterway")
                value=props.get("hexsides",{}).get(str(side),{}).get("waterway")
                if value not in (None,"Unknown",kind) or other not in (None,"Unknown",kind):
                    break
                if neighbor.get("review_status")=="Verified" and other!=kind:
                    break
            else:
                stats.update(set(edges.values()))
                candidates.append(dict(key=key,pending=pending,terrain=props.get("terrain") or tags,
                                       surface="Land",native_hints=edges,native_ink=ink))
        print(board,stats,flush=True)
        del image
    doc=dict(candidates=candidates,terrain_sha256=sha256(raw).hexdigest(),transport_sha256=sha256(graph).hexdigest())
    (ROOT/"new-waterlines-preview.json").write_text(json.dumps(doc,indent=2),encoding="utf-8")
    print("Panels",len(candidates),flush=True)


if __name__=="__main__":
    main()
