"""Standalone conditional subtype specialists for adjudicated transport crossings."""
import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
import numpy as np
from PySide6.QtGui import QImage,QImageReader
from audit_tools.map_vision_pilot import edge_sample,transport_features
from audit_tools.rail_subtypes import TYPES,parallel_rail_score,palette_gauge
from audit_tools.review_training import edge_id,role
from audit_tools.train_review_crossing import pixel_signature
from maps.campaign_grid_definitions import barbarossa_grids

HERE=Path(__file__).resolve().parent
BASE=HERE.parent
PREV=BASE/'crossing-challenger-14197'
sys.path.insert(0,str(PREV))
from screen import screen
from corpus import read,save,digest
RAILS=set(TYPES.values())
ROADS={'Track','Gravel Road','Tarmac Road'}
TASKS={'gauge':{v:('Broad' if g else 'Standard') for (g,c),v in TYPES.items()},
       'capacity':{v:('High' if c else 'Low') for (g,c),v in TYPES.items()},
       'road':{v:v for v in ROADS},
       'family':{**{v:'Rail' for v in RAILS|{'Rail'}},**{v:'Road/track' for v in ROADS|{'Road/track'}}}}

def features(p):
    # Keep ink color absolute. Local contrast alone discards gauge information.
    approaches=np.concatenate((p[4:20],p[-20:-4]))
    colors=[np.mean(np.all(approaches==rgb,axis=2)) for rgb in ((29,31,28),(75,75,64))]
    return np.r_[colors,[parallel_rail_score(p,g) for g in (0,1)],transport_features(p)]

def predict(x,model):
    dist=np.mean(((model['x']-x)/model['scale'])**2,axis=1)
    # Each class has equal prior influence despite unequal corridor sizes.
    ds=np.array([np.mean(np.sort(dist[model['y']==c])[:3]) for c in model['classes']])
    a,b=np.argsort(ds)[:2]
    return str(model['classes'][a]),float((ds[b]-ds[a])/(ds[b]+1e-8))

def run(out):
    files={}
    def source(p):
        files[str(p)]=digest(p)
        return read(p)
    rows=defaultdict(list)
    def add(k,s,label,path):
        rows[edge_id(k,s)].append(dict(key=k,side=s,label=label,source=path.name))
    names = ("agreement_map9_enriched_labels agreement_map9_labels agreement_training_labels "
             "cnn_map5_challenge_labels coastal_map11_labels frozen_followup_transport_labels "
             "high_capacity_rail_visual_labels low_capacity_rail_visual_labels map11_alignment_pilot_labels "
             "map11_visual_labels map12_training_labels rail_detail_followup_labels rail_subtype_visual_labels visual_labels")
    for name in names.split():
        p=BASE/(name+'.json')
        for r in source(p)['labels']:
            if r.get('kind')=='transport' and (r['label']=='Ferry' or any(r['label'] in mapping for mapping in TASKS.values())):
                add(r['key'],r['side'],r['label'],p)
    links={}
    removed=set()
    for name in source(BASE/'target14197/integrity-report.json')['replayed_batches']:
        p=Path(f'map_batches/campaign-review-20261127-target14197-{name}.json')
        b=source(p)
        for c in b.get('removed_connections',[]):
            ident=edge_id(c['source_key'],c['source_side'])
            links.pop(ident,None)
            removed.add(ident)
        for c in b.get('added_connections',[]):
            ident=edge_id(c['source_key'],c['source_side'])
            links[ident]=(c,p)
        for change in b.get('connection_changes',[]):
            c=change['after']
            ident=edge_id(c['source_key'],c['source_side'])
            if ident in links:links[ident]=(c,p)
    fresh={edge_id(r['key'],r['side']) for r in source(BASE/'target14197/new-transport-labels.json')['labels'] if r['label']=='Crossing'}
    for ident,(c,p) in links.items():
        if ident in fresh:add(c['source_key'],c['source_side'],c['type'],p)
    prior={edge_id(r['key'],r['side']):r for r in source(PREV/'split.json')}
    holds={edge_id(r['key'],r['side']) for r in source(PREV/'post-evaluation-holds.json')['rows']}
    manifest=[]
    patches=[]
    QImageReader.setAllocationLimit(2048)
    for board in sorted({k[0] for k in rows}):
        art=Path('assets/maps')/barbarossa_grids[board]['filename']
        files[str(art)]=digest(art)
        assert files[str(art)]==read(PREV/'inputs.json')['boards'][board]['sha256']
        image=QImage(str(art))
        for ident,obs in sorted(rows.items()):
            if ident[0]!=board:continue
            labels={o['label'] for o in obs}
            if labels & RAILS:labels.discard('Rail')
            if labels & ROADS:labels.discard('Road/track')
            r=next(o for o in reversed(obs) if o['label'] in labels)
            old=prior.get(ident,{})
            reasons=list(old.get('reasons',[]))
            if ident in removed|holds or old.get('label')=='No crossing':reasons.append('removed, disputed or corrected binary edge')
            if len(labels)>1:reasons.append('conflicting explicit subtype')
            p=edge_sample(image,r['key'],r['side'])
            if p is None:reasons.append('clipped artwork')
            manifest.append(dict(**r,i=len(patches),sources=obs,reasons=reasons,
                role='validation' if board=='Map 5' else role(board),signature=pixel_signature(p) if p is not None else None))
            patches.append(p)
        del image
    screen(manifest,patches,manifest)
    save(out/'membership.json',manifest)
    good=[r for r in manifest if not r['reasons']]
    counts={k:dict(Counter(r['label'] for r in good if r['role']==k)) for k in ('training','validation','calibration','evaluation')}
    X={r['i']:features(patches[r['i']]) for r in good}
    palette={}
    for r in good:
        if r['label'] not in RAILS:continue
        vote=palette_gauge(patches[r['i']])
        guess=('Standard','Broad')[vote] if vote is not None else 'Defer'
        pair=TASKS['gauge'][r['label']]+' -> '+guess
        palette.setdefault(r['role'],Counter())[pair]+=1
    report={}
    models={}
    for task,mapping in TASKS.items():
        def subset(role):
            return [r for r in good if r['role']==role and r['label'] in mapping]
        tr=subset('training')
        x=np.stack([X[r['i']] for r in tr])
        y=np.array([mapping[r['label']] for r in tr])
        classes=np.unique(y)
        if set(classes)!=set(mapping.values()) or min(Counter(y).values())<5:
            report[task]={'deferred':'Insufficient fitting support','training':dict(Counter(y))}
            continue
        model=dict(x=x,y=y,classes=classes,scale=x.std(0).clip(.002))
        def predictions(rows):
            return [(mapping[r['label']],*predict(X[r['i']],model),r['key'][0]) for r in rows]
        cal=predictions(subset('calibration'))
        thresholds=[t for t in (0,.15,.3,.5,.7,.85) if sum(c>=t for _,_,c,_ in cal)>=15 and
                    sum(a==b and c>=t for a,b,c,_ in cal)>=.95*sum(c>=t for _,_,c,_ in cal)]
        threshold=min(thresholds,default=2.)
        np.savez_compressed(out/(task+'.npz'),**model,threshold=threshold)
        models[task]=(model,threshold)
        report[task]={'threshold':threshold,'calibration_n':len(cal)}
    for task,(model,t) in models.items():
        mapping=TASKS[task]
        for role_name in ('validation','calibration','evaluation'):
            preds=[(r,mapping[r['label']],*predict(X[r['i']],model)) for r in good if r['role']==role_name and r['label'] in mapping]
            report[task][role_name]={board:dict(n=len(group),correct=sum(a==b for _,a,b,c in group),
                suggested=sum(c>=t for _,a,b,c in group),correct_suggested=sum(a==b and c>=t for _,a,b,c in group),
                confusion=dict(Counter(f'{a} -> {b}' for _,a,b,c in group))) for board,group in
                [('all',preds)]+[(board,[p for p in preds if p[0]['key'][0]==board]) for board in sorted({p[0]['key'][0] for p in preds})]}
    save(out/'results.json',dict(counts=counts,models=report,palette_gauge=palette,files=files))
    print(counts)
    for task,v in report.items():print(task,v.get('evaluation',{}).get('all',v))

if __name__=='__main__':
    cli=argparse.ArgumentParser()
    cli.add_argument('--fit',type=Path)
    cli.add_argument('--score',nargs=5,metavar=('TASK','BOARD','REGION','COL','ROW'))
    cli.add_argument('--experimental',action='store_true',help='Use the experimental learned classifier')
    cli.add_argument('--side',type=int,choices=range(6))
    args=cli.parse_args()
    if args.fit:
        if any(args.fit.glob('*.npz')) or (args.fit/'membership.json').exists():raise ValueError('Use fresh output')
        args.fit.mkdir(parents=True,exist_ok=True)
        run(args.fit)
    else:
        if not args.score or args.side is None:cli.error('Supply --score and --side or --fit')
        task,board,region,col,row=args.score
        if task not in TASKS or not (HERE/'expanded'/(task+'.npz')).exists():cli.error('Unavailable specialist')
        QImageReader.setAllocationLimit(2048)
        image=QImage(str(Path('assets/maps')/barbarossa_grids[board]['filename']))
        p=edge_sample(image,[board,region,int(col),int(row)],args.side)
        if p is None:print('Review clipped artwork')
        elif task=='gauge' and not args.experimental:
            vote=palette_gauge(p)
            print('Defer for artwork review' if vote is None else ('Standard','Broad')[vote])
        elif not args.experimental:
            cli.error('This task requires --experimental')
        else:
            with np.load(HERE/'expanded'/(task+'.npz'),allow_pickle=False) as m:
                label,confidence=predict(features(p),m)
                print(label if confidence>=m['threshold'] else 'Defer for artwork review')


