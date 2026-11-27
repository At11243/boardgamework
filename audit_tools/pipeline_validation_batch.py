"""Freeze both stages and build an untouched-board blind validation queue."""
import os,json,random,hashlib,shutil,argparse
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
import numpy as np
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QImage,QImageReader,QPolygonF,QPainter,QPen,QColor,QFont,QFontDatabase
from PySide6.QtCore import Qt,QPointF
from maps.campaign_grid_definitions import barbarossa_grids
from maps.hex_model import hex_center,is_playable_hex,printed_hex_number
from audit_tools.terrain import crop_hex,features,identifier,region_for
from audit_tools.terrain_symbols import symbol_features,classify
from audit_tools.terrain_rejection import gate_score

OUT=Path('audits/20261112/terrain_pipeline_map8')
MODEL=Path('audits/20261112/terrain_targeted/symbol_model/model.npz')
GATE=Path('audits/20261112/terrain_targeted/rejection_model/gate.npz')
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def load(p):
    m=dict(np.load(p));m['kind']=str(m['kind']);return m

def prepare():
    app=QApplication.instance() or QApplication([]);QImageReader.setAllocationLimit(2048)
    if (OUT/'review_queue.json').exists():raise SystemExit('Queue exists; preserving it and all answers.')
    OUT.mkdir(exist_ok=True,parents=True);(OUT/'crops').mkdir(exist_ok=True)
    protected=[Path('map_terrain.json')]+[Path(p)/'human_labels.json' for p in ['audits/20261109/terrain','audits/20261112/terrain_targeted','audits/20261112/terrain_fresh_map12']]
    before={str(p):sha(p) for p in protected};board='Map 8'
    for p in protected[1:]:assert all(z['key'][0]!=board for z in json.loads(p.read_text()).values())
    frozen={}
    for source,name in [(MODEL,'frozen_symbol_model.npz'),(GATE,'frozen_gate.npz')]+[(Path('audit_tools')/p,'frozen_'+p) for p in ['terrain.py','terrain_symbols.py','terrain_rejection.py','pipeline_validation_batch.py']]:
        shutil.copyfile(source,OUT/name);frozen[name]=sha(OUT/name)
    model=load(OUT/'frozen_symbol_model.npz');gate=load(OUT/'frozen_gate.npz')
    assert all(json.loads(k)[0]!=board for k in np.load(GATE)['training_keys'])
    assert all(json.loads(k)[0]!=board for k in np.load(MODEL)['training_keys'])
    source=Path('assets/maps')/barbarossa_grids[board]['filename'];image=QImage(str(source));possible=[];positions=set()
    for region in barbarossa_grids[board]['regions']:
        polygon=QPolygonF([QPointF(x,y) for x,y in region['boundary']])
        for col in range(1,150,3):
            for row in range(1,140,3):
                key=(board,region['name'],col,row);cx,cy=hex_center(region['grid'],col,row)
                if not(400<cx<image.width()-400 and 400<cy<image.height()-400):continue
                if not polygon.containsPoint(QPointF(cx,cy),Qt.FillRule.OddEvenFill) or not is_playable_hex(*key):continue
                position=(round(cx/40),round(cy/40))
                if position in positions:continue
                positions.add(position);possible.append(key)
    rng=random.Random(2026111208);rng.shuffle(possible);pool=[]
    for key in possible[:650]:
        cut,mask,geo=crop_hex(image,key)
        if cut is None:continue
        broad,_=features(cut,mask)
        if broad[9]<.002:continue # exclude unprinted blank board panels
        symbol,_,_=symbol_features(cut,mask);gx=np.array(broad) if str(gate['feature_family'])=='broad' else np.r_[broad,symbol]
        score=float(gate_score(gx[None,:],gate)[0]);texture=str(classify(symbol[None,:],model)[0])
        pool.append({'key':key,'geometry':geo,'gate_score':score,'texture':texture,'suggestion':texture if score>0 else None})
    selected=[];frames={}
    def separated(z):return all(np.linalg.norm(np.array(z['geometry']['center'])-np.array(s['geometry']['center']))>=450 for s in selected)
    # Random-frame subset is selected without consulting scores or predicted classes.
    for z in pool:
        if separated(z):selected.append(z);frames[z['key']]='random frame'
        if len(selected)==24:break
    assert len(selected)==24
    # Three per predicted outcome, if present; remaining slots random, never guessed labels.
    for outcome in ['Clear','Steppe','Swamp',None]:
        count=0
        for z in pool:
            if z['suggestion']==outcome and separated(z):selected.append(z);frames[z['key']]='challenge stratum';count+=1
            if count==3:break
    for z in pool:
        if len(selected)==36:break
        if separated(z):selected.append(z);frames[z['key']]='challenge fallback'
    assert len(selected)==36
    rng.shuffle(selected);queue=[];predictions=[]
    for z in selected:
        key=z['key'];cut,mask,geo=crop_hex(image,key);cp=OUT/'crops'/(identifier(key)+'.png');assert cut.save(str(cp))
        cx,cy=geo['center'];x0=round(cx-240);y0=round(cy-240);context=image.copy(x0,y0,480,480).convertToFormat(QImage.Format.Format_RGB32)
        p=QPainter(context);p.setPen(QPen(QColor('magenta'),2));p.drawPolygon(QPolygonF([QPointF(x-x0,y-y0) for x,y in geo['vertices']]));p.end()
        context_path=OUT/'crops'/(identifier(key)+'-context.png');assert context.save(str(context_path))
        queue.append({'queue_id':f'V{len(queue)+1:03}','key':list(key),'hex_id':f'{key[1]}:{printed_hex_number(region_for(key),key[2],key[3])}','crop':str(cp),'context':str(context_path),'split':'evaluation','label':'','status':'unreviewed'})
        predictions.append({'key':list(key),'raw_texture':z['texture'],'suggested_terrain':z['suggestion'],'gate_score':z['gate_score'],'sampling_frame':frames[key],'review_required':True})
    (OUT/'review_queue.json').write_text(json.dumps(queue,indent=2),encoding='utf-8')
    (OUT/'frozen_predictions.json').write_text(json.dumps(predictions,indent=2),encoding='utf-8');frozen['frozen_predictions.json']=sha(OUT/'frozen_predictions.json')
    protocol={'board':board,'seed':2026111208,'candidate_count':len(pool),'random_frame_count':24,'challenge_count':12,'minimum_center_spacing':450,'frozen_sha256':frozen,'protected_sha256':before,'board_sha256':sha(source),'calibration_sha256':sha('maps/campaign_grid_definitions.py'),'labels_hidden':True,'rules':'Score frozen random and challenge subsets separately before any model fitting/tuning; Other should be rejected, Mixed/Unsure reported separately. Salt Marsh is not Swamp. This is a spatially thinned eligible-grid sample, not uniform all-hex coverage.'}
    (OUT/'protocol.json').write_text(json.dumps(protocol,indent=2),encoding='utf-8')
    ref=Path('audits/20261109/references/UICFB-4.png')
    if ref.exists():shutil.copyfile(ref,OUT/'terrain-reference.png')
    QFontDatabase.addApplicationFont('C:/Windows/Fonts/arial.ttf');sheet=QImage(1500,1100,QImage.Format.Format_RGB32);sheet.fill(QColor('white'));p=QPainter(sheet);p.setFont(QFont('Arial',12))
    for i,z in enumerate(queue[:6]):
        x=i%3*500;y=i//3*550;p.drawText(x+4,y+22,z['queue_id']+' '+z['hex_id']);p.drawImage(x+4,y+40,QImage(z['context']).scaled(470,470))
    p.end();sheet.save(str(OUT/'alignment-preview.png'))
    assert all(sha(p)==h for p,h in before.items())
    print('Prepared 36 unanswered validation hexes; 24 random-frame + 12 challenge; candidate pool',len(pool))

def score():
    protocol=json.loads((OUT/'protocol.json').read_text())
    assert all(sha(OUT/p)==h for p,h in protocol['frozen_sha256'].items()),'Frozen artifact changed'
    answers=json.loads((OUT/'human_labels.json').read_text());queue=json.loads((OUT/'review_queue.json').read_text());predictions=json.loads((OUT/'frozen_predictions.json').read_text())
    assert set(answers)=={z['queue_id'] for z in queue},'Batch incomplete'
    bykey={tuple(z['key']):z for z in predictions};records=[]
    for z in queue:
        a=answers[z['queue_id']];assert a['key']==z['key'];records.append({**bykey[tuple(z['key'])],'human':a['label'],'details':a.get('terrain_details',[]),'notes':a.get('notes','')})
    def summary(rows):
        targets=[z for z in rows if z['human'] in ['Clear','Steppe','Swamp']];other=[z for z in rows if z['human']=='Other']
        return {'count':len(rows),'target_count':len(targets),'correct_target_suggestions':sum(z['human']==z['suggested_terrain'] for z in targets),'target_rejections':sum(z['suggested_terrain'] is None for z in targets),'other_count':len(other),'other_rejected':sum(z['suggested_terrain'] is None for z in other),'mixed_unsure':sum(z['human'] in ['Mixed','Unsure'] for z in rows)}
    result={'random_frame':summary([z for z in records if z['sampling_frame']=='random frame']),'challenge':summary([z for z in records if z['sampling_frame']!='random frame']),'all':summary(records),'records':records,'limits':protocol['rules']}
    (OUT/'frozen_results.json').write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps({k:v for k,v in result.items() if k!='records'},indent=2))

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('command',choices=['prepare','score']);args=parser.parse_args();prepare() if args.command=='prepare' else score()
