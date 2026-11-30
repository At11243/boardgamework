"""Select texture features/model using spatial training folds, then benchmark Map 9."""
import os,json,hashlib
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
from collections import Counter
import numpy as np
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QImage,QPainter,QColor,QFont,QFontDatabase
from PySide6.QtCore import Qt
from audit_tools.terrain import region_for
from maps.hex_model import hex_center
from audit_tools.terrain_symbols import symbol_features,fit_model,classify
from audit_tools.terrain_baseline import CLASSES,fit,predict

ROOT=Path('audits/20261109/terrain'); BATCH=Path('audits/20261112/terrain_targeted');OUT=BATCH/'symbol_model'

def main():
    app=QApplication.instance() or QApplication([]);QFontDatabase.addApplicationFont('C:/Windows/Fonts/arial.ttf');OUT.mkdir(exist_ok=True)
    protected=[ROOT/'human_labels.json',BATCH/'human_labels.json',Path('map_terrain.json')]
    hashes={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in protected}
    manifest=json.loads((ROOT/'manifest.json').read_text()); extras=json.loads((ROOT/'extra_crops.json').read_text()); oldq=json.loads((ROOT/'review_queue.json').read_text());newq=json.loads((BATCH/'review_queue.json').read_text())
    rows={tuple(z['key']):z for z in manifest['rows']+extras+oldq+newq}
    x=np.load(ROOT/'features.npz')['X']; oldfeatures={tuple(z['key']):x[z['features_index']] for z in manifest['rows']}
    oldfeatures.update({tuple(z['key']):np.array(z['features']) for z in extras+newq})
    seeds=json.loads((ROOT/'seed_labels_pending_swamp.json').read_text())+[{'key':z['key'],'label':'Swamp','status':'confirmed'} for z in extras if z.get('seed_candidate')]
    labels={tuple(z['key']):z for z in seeds}
    for p in protected[:2]:labels.update({tuple(z['key']):z for z in json.loads(p.read_text()).values()})
    labels={k:z for k,z in labels.items() if z.get('status')=='confirmed' and z['label'] in CLASSES}
    keys=list(labels); features=[]; masks=[]; groups=[]
    for key in keys:
        image=QImage(rows[key]['crop']);region=region_for(key);cx,cy=hex_center(region['grid'],key[2],key[3])
        # Reconstruct the same native polygon mask in crop coordinates.
        from maps.hex_model import hex_vertices
        import math
        vertices=hex_vertices(region['grid'],cx,cy);x0=math.floor(min(v[0] for v in vertices));y0=math.floor(min(v[1] for v in vertices))
        yy,xx=np.mgrid[:image.height(),:image.width()];xx=xx+x0+.5;yy=yy+y0+.5;mask=np.ones(xx.shape,bool)
        for i,(vx,vy) in enumerate(vertices):
            ax=cx+(vx-cx)*.9;ay=cy+(vy-cy)*.9;nx,ny=vertices[(i+1)%6];bx=cx+(nx-cx)*.9;by=cy+(ny-cy)*.9
            mask &= (bx-ax)*(yy-ay)-(by-ay)*(xx-ax)>=-1e-7
        f,names,ink=symbol_features(image,mask);features.append(f);masks.append(ink)
        groups.append((key[0],int(cx)//600,int(cy)//600))
    features=np.array(features);y=np.array([labels[k]['label'] for k in keys]);training=np.array([k[0]!='Map 9' for k in keys]);test=~training
    # Do not let neighboring training hexes straddle spatial validation blocks:
    # hold a block out and exclude a full neighboring block in each direction.
    candidates=[]
    for kind in ['centroid','knn3','knn5']:
        truth=[];predicted=[]
        for group in sorted(set(g for i,g in enumerate(groups) if training[i])):
            val=np.array([training[i] and g==group for i,g in enumerate(groups)])
            train=np.array([training[i] and not(g[0]==group[0] and abs(g[1]-group[1])<=1 and abs(g[2]-group[2])<=1) for i,g in enumerate(groups)])
            if any(sum(y[train]==c)<2 for c in CLASSES):continue
            model=fit_model(features[train],y[train],kind);truth.extend(y[val]);predicted.extend(classify(features[val],model))
        truth=np.array(truth);predicted=np.array(predicted)
        recalls=[float(np.mean(predicted[truth==c]==c)) for c in CLASSES if np.any(truth==c)]
        candidates.append({'kind':kind,'spatial_validation_count':len(truth),'balanced_recall':float(np.mean(recalls)) if recalls else -1})
    selected=max(candidates,key=lambda z:z['balanced_recall'])['kind']
    model=fit_model(features[training],y[training],selected);predicted=classify(features[test],model)
    base=fit(np.array([oldfeatures[k] for i,k in enumerate(keys) if training[i]]),y[training].tolist())
    baseline=np.array(CLASSES)[predict(np.array([oldfeatures[k] for i,k in enumerate(keys) if test[i]]),base)[0].argmax(axis=1)]
    testkeys=[k for i,k in enumerate(keys) if test[i]];truth=y[test]
    perclass={c:{'count':int(sum(truth==c)),'correct':int(sum((truth==c)&(predicted==c))),'recall':float(np.mean(predicted[truth==c]==c)) if np.any(truth==c) else None} for c in CLASSES}
    results={'selected_using_training_only':selected,'spatial_validation':candidates,'training_count':int(training.sum()),'development_evaluation_count':int(test.sum()),'baseline_correct':int(sum(baseline==truth)),'symbol_correct':int(sum(predicted==truth)),'per_class':perclass,'confusion':{c:dict(Counter(predicted[truth==c].tolist())) for c in CLASSES},'records':[{'key':list(k),'actual':str(t),'baseline':str(b),'symbol':str(p)} for k,t,b,p in zip(testkeys,truth,baseline,predicted)],'limits':'Map 9 is a previously observed development benchmark, not a fresh final test. Only three confirmed target classes evaluated; Other/Mixed/Unsure and background excluded. No calibrated probabilities.'}
    (OUT/'metrics.json').write_text(json.dumps(results,indent=2),encoding='utf-8')
    np.savez_compressed(OUT/'model.npz',**model,feature_names=np.array(names),training_keys=np.array([json.dumps(k) for i,k in enumerate(keys) if training[i]]))
    # Visualize extracted olive ink and remaining class mistakes.
    chosen=[i for i in range(len(keys)) if test[i]]
    for start in range(0,len(chosen),8):
        sheet=QImage(1600,1100,QImage.Format.Format_RGB32);sheet.fill(QColor('white'));p=QPainter(sheet);p.setFont(QFont('Arial',11))
        for j,idx in enumerate(chosen[start:start+8]):
            key=keys[idx];loc=testkeys.index(key);px=j%4*400;py=j//4*550
            p.drawText(px+4,py+22,str(key));p.drawText(px+4,py+44,f'{y[idx]} -> {predicted[loc]}')
            p.drawImage(px+4,py+55,QImage(rows[key]['crop']).scaled(270,270,Qt.AspectRatioMode.KeepAspectRatio))
            ink=np.ascontiguousarray(np.where(masks[idx],0,255).astype(np.uint8));im=QImage(ink.data,ink.shape[1],ink.shape[0],ink.shape[1],QImage.Format.Format_Grayscale8).copy()
            p.drawImage(px+4,py+330,im.scaled(170,200,Qt.AspectRatioMode.KeepAspectRatio))
        p.end();sheet.save(str(OUT/f'diagnostics-{start//8+1:02}.png'))
    assert all(hashlib.sha256(Path(p).read_bytes()).hexdigest()==h for p,h in hashes.items())
    print(json.dumps({k:v for k,v in results.items() if k!='records'},indent=2))
if __name__=='__main__':main()
