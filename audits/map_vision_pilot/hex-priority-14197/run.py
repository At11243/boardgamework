"""Fit a second field of view and measure complete six-side transport review units."""
import os
os.environ['OPENBLAS_NUM_THREADS']='1'
import sys
from pathlib import Path
from collections import defaultdict
import numpy as np
from PySide6.QtGui import QImage,QImageReader
from maps.campaign_grid_definitions import barbarossa_grids
from audit_tools.review_training import edge_id
from audit_tools.map_vision_pilot import edge_sample
from audit_tools.train_review_crossing import pixel_signature
from maps.hex_model import hex_center,hex_vertices
from audit_tools.terrain import region_for
OUT=Path(__file__).resolve().parent
OLD=OUT.parent/'crossing-challenger-14197'
sys.path.insert(0,str(OLD))
from corpus import read,save,pixels,digest
from screen import screen
import train
from evaluate import loader,margin

def context(image,key,side):
    p=edge_sample(image,key,side,depth=48,endpoint_margin=-31)
    return None if p is None else np.ascontiguousarray(p[::2,::2])

def main():
    split=read(OLD/'split.json')
    holds={r['i'] for r in read(OLD/'post-evaluation-holds.json')['rows']}
    samples=[]
    QImageReader.setAllocationLimit(2048)
    with (OUT/'pixels.bin').open('xb') as f:
        for board in sorted({r['key'][0] for r in split}):
            image=QImage(str(Path('assets/maps')/barbarossa_grids[board]['filename']))
            for r in split:
                if r['key'][0]!=board:continue
                s=dict(r,reasons=list(r['reasons']),shape=[])
                if r['i'] in holds:s['reasons'].append('prior post-evaluation artwork hold')
                if not s['reasons']:
                    p=context(image,r['key'],r['side'])
                    if p is None:s['reasons'].append('wide context clipped')
                    else:
                        s.update(shape=list(p.shape),offset=f.tell(),signature=pixel_signature(p))
                        f.write(p.tobytes())
                samples.append(s)
            del image
    samples.sort(key=lambda s:s['i'])
    crops=pixels(OUT,samples)
    screen(samples,crops,split)
    save(OUT/'split.json',samples)
    train.VARIANTS=[('context',7,16,True)]
    train.train(OUT,epochs=40)
    model=loader(OUT/'context.npz')
    # Candidate prioritization uses both views. Threshold and blend selected only on Map 9.
    lookup={edge_id(r['key'],r['side']):r['i'] for r in samples if not r['reasons']}
    def groups(role):
        pred={p['i']:p['challenger'] for p in read(OLD/(role+'.json'))['predictions']}
        scores={
            r['i']:(pred[r['i']],margin(model,crops[r['i']])) for r in samples if r['role']==role and not r['reasons']}
        result=[]
        for key in sorted({tuple(r['key']) for r in split if r['role']==role}):
            sides=[lookup.get(edge_id(key,j)) for j in range(6)]
            if not all(i in scores for i in sides):continue
            result.append((key,sides,np.array([scores[i] for i in sides]),any(split[i]['label']=='Crossing' for i in sides)))
        return result
    def summarize(rows,w,t):
        score=np.array([((1-w)*a[:,0]+w*a[:,1]).max() for _,_,a,_ in rows])
        y=np.array([v for *_,v in rows])
        if t is None:t=float(np.sort(score[y])[int(.02*y.sum())])
        p=score>=t
        return dict(weight=w,threshold=t,n=len(y),positive=int(y.sum()),review_first=int(p.sum()),miss=int((y&~p).sum()),false_alert=int((~y&p).sum()))
    cal=groups('calibration')
    options=[summarize(cal,w,None) for w in (0,.25,.5,.75,1)]
    selected=min(options,key=lambda r:(r['review_first'],r['miss'],r['weight']))
    save(OUT/'freeze.json',dict(selected=selected,options=options,narrow=digest(OLD/'wide/wide.npz'),context=digest(OUT/'context.npz')))
    ev=groups('evaluation')
    report={}
    for board in ('all','Map 8','Map 11'):
        rows=[r for r in ev if board=='all' or r[0][0]==board]
        report[board]={name:summarize(rows,v['weight'],v['threshold']) for name,v in [('narrow',options[0]),('selected',selected)]}
    save(OUT/'hex-results.json',report)
    save(OUT/'hex-scores.json',[dict(key=k,sides=s,scores=a.tolist(),positive=v) for k,s,a,v in ev])
    print(options,report)
if __name__=='__main__':main()

