"""Train a reject gate, retiring Map 12 to training and retaining Map 9 for development."""
import os,json,hashlib,math
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
from collections import Counter
import numpy as np
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QImage,QPainter,QColor,QFont,QFontDatabase
from PySide6.QtCore import Qt
from audit_tools.terrain import region_for,features
from audit_tools.terrain_symbols import symbol_features,classify
from audit_tools.terrain_rejection import fit_gate,gate_score,spatial_masks
from maps.hex_model import hex_center,hex_vertices

BASE=Path('audits/20261109/terrain');TARGET=Path('audits/20261112/terrain_targeted');FRESH=Path('audits/20261112/terrain_fresh_map12');OUT=TARGET/'rejection_model'
CLASSES=['Clear','Steppe','Swamp']

def local_mask(image,key):
    region=region_for(key);cx,cy=hex_center(region['grid'],key[2],key[3]);vertices=hex_vertices(region['grid'],cx,cy)
    x0=math.floor(min(x for x,y in vertices));y0=math.floor(min(y for x,y in vertices));yy,xx=np.mgrid[:image.height(),:image.width()];xx=xx+x0+.5;yy=yy+y0+.5;mask=np.ones(xx.shape,bool)
    for i,(x,y) in enumerate(vertices):
        x=cx+(x-cx)*.9;y=cy+(y-cy)*.9;nx,ny=vertices[(i+1)%6];nx=cx+(nx-cx)*.9;ny=cy+(ny-cy)*.9
        mask &= (nx-x)*(yy-y)-(ny-y)*(xx-x)>=-1e-7
    return mask,(cx,cy)

def main():
    app=QApplication.instance() or QApplication([]);QFontDatabase.addApplicationFont('C:/Windows/Fonts/arial.ttf');OUT.mkdir(exist_ok=True)
    paths=[r/'human_labels.json' for r in [BASE,TARGET,FRESH]]+[Path('map_terrain.json'),FRESH/'frozen_score.json',FRESH/'frozen_predictions.json']
    before={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    manifest=json.loads((BASE/'manifest.json').read_text());extra=json.loads((BASE/'extra_crops.json').read_text());rows={tuple(z['key']):z for z in manifest['rows']+extra}
    labels={tuple(z['key']):z for z in json.loads((BASE/'seed_labels_pending_swamp.json').read_text())}
    labels.update({tuple(z['key']):{'key':z['key'],'label':'Swamp','status':'confirmed'} for z in extra if z.get('seed_candidate')})
    for root in [BASE,TARGET,FRESH]:
        rows.update({tuple(z['key']):z for z in json.loads((root/'review_queue.json').read_text())})
        labels.update({tuple(z['key']):z for z in json.loads((root/'human_labels.json').read_text()).values()})
    # Other is an explicit out-of-scope answer even without a named subtype.
    # Mixed/Unsure remain excluded; do not infer a target from notes or filenames.
    excluded=[{'key':k,'label':z['label']} for k,z in labels.items() if z['label'] not in CLASSES+['Other']]
    labels={k:z for k,z in labels.items() if z['label']=='Other' or (z['label'] in CLASSES and z.get('status')=='confirmed')}
    keys=list(labels);broad=[];symbols=[];groups=[]
    for key in keys:
        image=QImage(rows[key]['crop']);assert not image.isNull(),key
        mask,(cx,cy)=local_mask(image,key);f,_=features(image,mask);s,_,_=symbol_features(image,mask)
        broad.append(f);symbols.append(s);groups.append((key[0],int(cx)//600,int(cy)//600))
    broad=np.array(broad);symbols=np.array(symbols);combined=np.c_[broad,symbols]
    y=np.array([1 if labels[k]['label'] in CLASSES else -1 for k in keys]);training=np.array([k[0]!='Map 9' for k in keys]);evaluation=~training
    candidates=[]
    for family,x in [('broad',broad),('combined',combined)]:
        for kind in ['ridge1','ridge10','knn3','knn5']:
            truth=[];predictions=[]
            for group in sorted(set(g for i,g in enumerate(groups) if training[i])):
                fit,validation=spatial_masks(groups,training,group)
                if min(sum(y[fit]==v) for v in [-1,1])<3:continue
                model=fit_gate(x[fit],y[fit],kind);truth.extend(y[validation]);predictions.extend(np.where(gate_score(x[validation],model)>0,1,-1))
            truth=np.array(truth);predictions=np.array(predictions)
            recalls=[float(np.mean(predictions[truth==v]==v)) for v in [-1,1] if np.any(truth==v)]
            candidates.append({'family':family,'kind':kind,'spatial_validation_count':len(truth),'balanced_recall':float(np.mean(recalls))})
    best=max(candidates,key=lambda z:z['balanced_recall']);x=broad if best['family']=='broad' else combined
    gate=fit_gate(x[training],y[training],best['kind']);scores=gate_score(x[evaluation],gate)
    symbol_model=dict(np.load(TARGET/'symbol_model/model.npz'));symbol_model['kind']=str(symbol_model['kind'])
    texture=classify(symbols[evaluation],symbol_model)
    testkeys=[k for i,k in enumerate(keys) if evaluation[i]];records=[]
    for key,score,pred in zip(testkeys,scores,texture):
        actual=labels[key]['label'];suggestion=str(pred) if score>0 else None
        records.append({'key':list(key),'actual':actual,'previous_forced_prediction':str(pred),'suggested_terrain':suggestion,'rejected':bool(score<=0),'gate_score':float(score),'score_meaning':'uncalibrated signed gate score, not a probability','review_required':True,'terrain_details':labels[key].get('terrain_details',[]),'crop':rows[key]['crop']})
    others=[z for z in records if z['actual']=='Other'];targets=[z for z in records if z['actual'] in CLASSES]
    result={'selected_gate':best,'candidate_validation':candidates,'training_target':int(sum(training&(y==1))),'training_other':int(sum(training&(y==-1))),
        'evaluation_target':len(targets),'evaluation_other':len(others),'other_rejected':sum(z['rejected'] for z in others),'other_false_accepts':sum(not z['rejected'] for z in others),
        'target_rejected':sum(z['rejected'] for z in targets),'target_correct_suggestions':sum(z['suggested_terrain']==z['actual'] for z in targets),
        'per_class':{c:{'count':sum(z['actual']==c for z in records),'rejected':sum(z['actual']==c and z['rejected'] for z in records),'correct_suggestions':sum(z['actual']==c and z['suggested_terrain']==c for z in records)} for c in CLASSES},
        'map12_retired_to_training':True,'evaluation_board':'Map 9 (previously observed development set)','excluded':excluded,'records':records,'source_hashes':before,
        'limits':'Gate is binary target-vs-other, not a Salt Marsh/Hills/etc classifier. Map 12 annotations now fit the gate and cannot be its independent evaluation. No fresh final benchmark or calibrated confidence; all suggestions require review. Notes/city/roads do not imply underlying terrain.'}
    np.savez_compressed(OUT/'gate.npz',**gate,feature_family=np.array(best['family']),training_keys=np.array([json.dumps(k) for i,k in enumerate(keys) if training[i]]))
    (OUT/'metrics.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    (OUT/'suggestions.json').write_text(json.dumps(records,indent=2),encoding='utf-8')
    errors=[z for z in records if (z['actual']=='Other' and not z['rejected']) or (z['actual']!='Other' and z['suggested_terrain']!=z['actual'])]
    for start in range(0,len(errors),8):
        sheet=QImage(1600,950,QImage.Format.Format_RGB32);sheet.fill(QColor('white'));p=QPainter(sheet);p.setFont(QFont('Arial',11))
        for j,z in enumerate(errors[start:start+8]):
            xx=j%4*400;yy=j//4*475;p.drawText(xx+4,yy+22,str(z['key']));p.drawText(xx+4,yy+45,f"Human {z['actual']} / {'REJECT' if z['rejected'] else z['suggested_terrain']}");p.drawImage(xx+4,yy+60,QImage(z['crop']).scaled(300,350,Qt.AspectRatioMode.KeepAspectRatio))
        p.end();sheet.save(str(OUT/f'errors-{start//8+1:02}.png'))
    assert all(hashlib.sha256(Path(p).read_bytes()).hexdigest()==v for p,v in before.items())
    print(json.dumps({k:v for k,v in result.items() if k not in ['records','excluded','source_hashes']},indent=2))
if __name__=='__main__':main()
