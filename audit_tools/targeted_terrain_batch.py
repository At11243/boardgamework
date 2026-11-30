"""Retrieve candidate textures, without asserting labels or touching saved maps."""
import json, os, shutil
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
import numpy as np
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QImage,QImageReader,QPolygonF,QPainter,QPen,QColor
from PySide6.QtCore import QPointF,Qt
from audit_tools.terrain import region_for,crop_hex,features,identifier
from maps.campaign_grid_definitions import barbarossa_grids
from maps.hex_model import hex_center,is_playable_hex,printed_hex_number

SOURCE=Path('audits/20261109/terrain')
OUT=Path('audits/20261112/terrain_targeted')

def main():
    app=QApplication.instance() or QApplication([]); QImageReader.setAllocationLimit(2048)
    if (OUT/'review_queue.json').exists(): raise SystemExit('Batch exists; preserving it and its answers.')
    OUT.mkdir(parents=True,exist_ok=True); (OUT/'crops').mkdir(exist_ok=True)
    reference=SOURCE.parent/'references/UICFB-4.png'
    if reference.exists():shutil.copyfile(reference,OUT/'terrain-reference.png')
    previous=json.loads((SOURCE/'review_queue.json').read_text()); labels=json.loads((SOURCE/'human_labels.json').read_text())
    oldkeys={tuple(z['key']) for z in previous}
    seed=json.loads((SOURCE/'extra_crops.json').read_text()); manifest=json.loads((SOURCE/'manifest.json').read_text())
    X=np.load(SOURCE/'features.npz')['X']; known={tuple(z['key']):X[z['features_index']] for z in manifest['rows']}
    known.update({tuple(z['key']):np.array(z['features']) for z in seed})
    targets={c:[known[tuple(z['key'])] for z in labels.values() if z['split']=='training' and z['label']==c] for c in ['Clear','Steppe','Swamp']}
    # Assistant reviewed reeds add retrieval examples only, not answers for this batch.
    targets['Swamp'] += [np.array(z['features']) for z in seed if z.get('seed_candidate')]
    scale=np.maximum(np.array(list(known.values())).std(axis=0),.01)
    queue=[]; retrieval=[]
    for board in ['Map 6','Map 9']:
        image=QImage('assets/maps/'+barbarossa_grids[board]['filename']); candidates={}
        for z in previous:
            if z['key'][0]!=board: continue
            for dc in [-4,-2,0,2,4]:
                for dr in [-4,-2,0,2,4]:
                    key=(board,z['key'][1],z['key'][2]+dc,z['key'][3]+dr)
                    if key in oldkeys or key in candidates:continue
                    region=region_for(key);cx,cy=hex_center(region['grid'],key[2],key[3])
                    if not (500<cx<image.width()-500 and 500<cy<image.height()-500):continue
                    if not QPolygonF([QPointF(x,y) for x,y in region['boundary']]).containsPoint(QPointF(cx,cy),Qt.FillRule.OddEvenFill):continue
                    if not is_playable_hex(*key):continue
                    cut,mask,geo=crop_hex(image,key)
                    if cut is None:continue
                    f,_=features(cut,mask)
                    if f[10]>.12:continue
                    candidates[key]=(np.array(f),geo)
        chosen=[]
        for target in ['Clear','Steppe','Swamp']:
            ranking=sorted(candidates,key=lambda k:min(np.mean(((candidates[k][0]-v)/scale)**2) for v in targets[target]))
            count=0
            for key in ranking:
                center=candidates[key][1]['center']
                if any(np.linalg.norm(np.array(center)-np.array(candidates[k][1]['center']))<190 for k in chosen):continue
                chosen.append(key);count+=1
                cut,mask,geo=crop_hex(image,key);path=OUT/'crops'/(identifier(key)+'.png');cut.save(str(path))
                cx,cy=geo['center'];x0=round(cx-240);y0=round(cy-240)
                context=image.copy(x0,y0,480,480).convertToFormat(QImage.Format.Format_RGB32)
                p=QPainter(context);p.setPen(QPen(QColor('magenta'),2));p.drawPolygon(QPolygonF([QPointF(x-x0,y-y0) for x,y in geo['vertices']]));p.end()
                cp=OUT/'crops'/(identifier(key)+'-context.png');context.save(str(cp))
                queue.append({'queue_id':f'N{len(queue)+1:03}','key':list(key),'hex_id':f'{key[1]}:{printed_hex_number(region_for(key),key[2],key[3])}', 'crop':str(path),'context':str(cp),'split':'evaluation' if board=='Map 9' else 'training','label':'','status':'unreviewed','features':candidates[key][0].tolist()})
                retrieval.append({'key':key,'retrieval_target':target,'not_a_label':True})
                if count==6:break
            print(board,target,count,flush=True)
        del image
    (OUT/'review_queue.json').write_text(json.dumps(queue,indent=2),encoding='utf-8')
    (OUT/'retrieval_provenance.json').write_text(json.dumps(retrieval,indent=2),encoding='utf-8')
    print('Prepared',len(queue),'unanswered crops in',OUT)
if __name__=='__main__':main()
