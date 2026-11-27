"""Freeze detector and prepare a blind, class-stratified new-board challenge."""
import os,json,random,hashlib,shutil
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
import numpy as np
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QImage,QImageReader,QPolygonF,QPainter,QPen,QColor,QFont,QFontDatabase
from PySide6.QtCore import Qt,QPointF
from maps.campaign_grid_definitions import barbarossa_grids
from maps.hex_model import hex_center,is_playable_hex,printed_hex_number
from audit_tools.terrain import crop_hex,identifier,features,region_for
from audit_tools.terrain_symbols import symbol_features,classify

OUT=Path('audits/20261112/terrain_fresh_map12')
MODEL=Path('audits/20261112/terrain_targeted/symbol_model/model.npz')

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def main():
    app=QApplication.instance() or QApplication([]);QImageReader.setAllocationLimit(2048)
    if (OUT/'review_queue.json').exists():raise SystemExit('Batch exists: preserving queue and answers.')
    protected=[Path('map_terrain.json'),Path('audits/20261109/terrain/human_labels.json'),Path('audits/20261112/terrain_targeted/human_labels.json')]
    before={str(p):sha(p) for p in protected}
    for p in protected[1:]:assert all(z['key'][0]!='Map 12' for z in json.loads(p.read_text()).values())
    OUT.mkdir(parents=True,exist_ok=True);(OUT/'crops').mkdir(exist_ok=True)
    shutil.copyfile(MODEL,OUT/'frozen_model.npz')
    model=dict(np.load(MODEL));model['kind']=str(model['kind'])
    for file in ['terrain_symbols.py','terrain.py']:
        shutil.copyfile(Path('audit_tools')/file,OUT/('frozen_'+file))
    board='Map 12';source=Path('assets/maps')/barbarossa_grids[board]['filename'];image=QImage(str(source));possible=[];positions=set()
    for region in barbarossa_grids[board]['regions']:
        poly=QPolygonF([QPointF(x,y) for x,y in region['boundary']])
        for col in range(1,110,3):
            for row in range(1,130,3):
                key=(board,region['name'],col,row);cx,cy=hex_center(region['grid'],col,row)
                if not(500<cx<image.width()-500 and 500<cy<image.height()-500):continue
                if not poly.containsPoint(QPointF(cx,cy),Qt.FillRule.OddEvenFill) or not is_playable_hex(*key):continue
                pos=(round(cx/40),round(cy/40))
                if pos in positions:continue
                positions.add(pos);possible.append(key)
    rng=random.Random(20261112);rng.shuffle(possible);possible=possible[:750];candidates=[]
    for i,key in enumerate(possible):
        cut,mask,geo=crop_hex(image,key)
        if cut is None:continue
        symbol,names,_=symbol_features(cut,mask);broad,_=features(cut,mask)
        standardized=(symbol-model['mean'])/model['scale'];centers=np.array([model['x'][model['y']==c].mean(axis=0) for c in ['Clear','Steppe','Swamp']])
        distance=np.mean((centers-standardized)**2,axis=1);order=np.argsort(distance)
        candidates.append({'key':key,'geometry':geo,'symbol_features':symbol.tolist(),'broad':broad,'prediction':str(classify(symbol[None,:],model)[0]),'margin':float(distance[order[1]]-distance[order[0]]),'distance':float(distance[order[0]])})
        if i%150==0:print('Candidate crops processed',i,flush=True)
    selected=[];selection=[]
    def separated(z):return all(np.linalg.norm(np.array(z['geometry']['center'])-np.array(k['geometry']['center']))>=450 for k in selected)
    for target in ['Clear','Steppe','Swamp']:
        ranked=sorted([z for z in candidates if z['prediction']==target and z['broad'][10]<.12],key=lambda z:-z['margin'])
        n=0
        for z in ranked:
            if separated(z):selected.append(z);selection.append({'key':z['key'],'retrieval_bucket':target});n+=1
            if n==10:break
        print('Retrieval bucket',target,n,flush=True)
    # Six diverse challenge crops can include woodland, relief, mixed or water.
    scale=np.maximum(np.array([z['broad'] for z in candidates]).std(axis=0),.01)
    while len(selected)<36:
        eligible=[z for z in candidates if separated(z)]
        if not eligible:break
        z=max(eligible,key=lambda z:min(np.mean(((np.array(z['broad'])-np.array(s['broad']))/scale)**2) for s in selected))
        selected.append(z);selection.append({'key':z['key'],'retrieval_bucket':'diversity challenge'})
    assert len(selected)==36,'Not enough spatially separated candidates'
    rng.shuffle(selected);queue=[];predictions=[]
    for z in selected:
        key=z['key'];cut,mask,geo=crop_hex(image,key);cp=OUT/'crops'/(identifier(key)+'.png');cut.save(str(cp))
        cx,cy=geo['center'];x0=round(cx-240);y0=round(cy-240);context=image.copy(x0,y0,480,480).convertToFormat(QImage.Format.Format_RGB32)
        p=QPainter(context);p.setPen(QPen(QColor('magenta'),2));p.drawPolygon(QPolygonF([QPointF(x-x0,y-y0) for x,y in geo['vertices']]));p.end()
        context_path=OUT/'crops'/(identifier(key)+'-context.png');context.save(str(context_path))
        queue.append({'queue_id':f'F{len(queue)+1:03}','key':key,'hex_id':f'{key[1]}:{printed_hex_number(region_for(key),key[2],key[3])}','crop':str(cp),'context':str(context_path),'split':'evaluation','status':'unreviewed','label':''})
        predictions.append({'key':key,'prediction':z['prediction'],'distance':z['distance'],'uncalibrated_margin':z['margin'],'symbol_features':z['symbol_features']})
    (OUT/'review_queue.json').write_text(json.dumps(queue,indent=2),encoding='utf-8')
    (OUT/'frozen_predictions.json').write_text(json.dumps(predictions,indent=2),encoding='utf-8')
    (OUT/'selection_provenance.json').write_text(json.dumps({'board':board,'seed':20261112,'candidate_count':len(candidates),'selected':selection,'minimum_center_spacing_pixels':450,'model_sha256':sha(MODEL),'extractor_sha256':sha('audit_tools/terrain_symbols.py'),'board_sha256':sha(source),'calibration_sha256':sha('maps/campaign_grid_definitions.py'),'source_snapshot_sha256':before,'predictions_hidden_from_labeler':True},indent=2),encoding='utf-8')
    ref=Path('audits/20261109/references/UICFB-4.png')
    if ref.exists():shutil.copyfile(ref,OUT/'terrain-reference.png')
    QFontDatabase.addApplicationFont('C:/Windows/Fonts/arial.ttf')
    # First six shuffled contexts for alignment QA only; no new labels assigned.
    sheet=QImage(1500,1100,QImage.Format.Format_RGB32);sheet.fill(QColor('white'));p=QPainter(sheet);p.setFont(QFont('Arial',12))
    for i,z in enumerate(queue[:6]):
        x=i%3*500;y=i//3*550;p.drawText(x+4,y+24,z['queue_id']+' '+z['hex_id']);p.drawImage(x+4,y+40,QImage(z['context']).scaled(470,470))
    p.end();sheet.save(str(OUT/'alignment-preview.png'))
    assert all(sha(p)==h for p,h in before.items())
    print('Prepared',len(queue),'fresh-board evaluation crops in',OUT)
if __name__=='__main__':main()
