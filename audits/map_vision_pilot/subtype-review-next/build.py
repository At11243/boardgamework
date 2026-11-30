"""Build blind edge panels from native artwork. Retrieval variables stay outside the review manifest."""
from pathlib import Path
from collections import defaultdict,Counter
import sys,json,hashlib
import numpy as np
import pymupdf
from PySide6.QtGui import QImage,QImageReader
from audit_tools.review_training import edge_id
from audit_tools.map_vision_pilot import edge_sample
from maps.campaign_grid_definitions import barbarossa_grids
D=Path(__file__).resolve().parent
BASE=D.parent
sys.path.insert(0,str(BASE/'route-specialist-14197'))
from specialist import features
def read(p):return json.loads(p.read_bytes())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    labels=read(BASE/'route-specialist-14197/expanded/membership.json')
    binary=read(BASE/'crossing-challenger-14197/split.json')
    held={edge_id(r['key'],r['side']) for r in read(BASE/'crossing-challenger-14197/post-evaluation-holds.json')['rows']}
    blind={tuple(r['key']) for r in read(BASE/'hex-priority-14197/unscored-artwork-sample.json')['rows']}
    known={edge_id(r['key'],r['side']) for r in labels}|held
    prohibited={edge_id(r['key'],r['side']) for r in binary if r['reasons'] or r['label']=='No crossing'}
    targets=['Tarmac Road','Gravel Road','High Capacity Railway']
    refs=defaultdict(list)
    pool={}
    artinfo={}
    QImageReader.setAllocationLimit(2048)
    for board in ('Map 2','Map 3','Map 6','Map 12','Map 9'):
        path=Path('assets/maps')/barbarossa_grids[board]['filename']
        image=QImage(str(path))
        artinfo[board]=dict(path=str(path),sha256=sha(path))
        keys={tuple(r['key']) for r in binary if r['key'][0]==board and r['label']=='Crossing'}
        for r in labels:
            if r['key'][0]!=board or r['label'] not in targets or r['reasons']:continue
            k=r['key']
            if r['role']=='training':refs[r['label']].append(features(edge_sample(image,k,r['side'])))
            for dx in (-1,0,1):
                for dy in (-1,0,1):keys.add((*k[:2],k[2]+dx,k[3]+dy))
        from audit_tools.campaign_review import campaign_cells
        if not artinfo or board=='Map 2':playable=set(campaign_cells(Path('assets/maps')))
        for k in sorted((keys & playable)-blind):
            for s in range(6):
                eid=edge_id(k,s)
                if eid in known or eid in prohibited or eid in pool:continue
                p=edge_sample(image,k,s)
                if p is not None:pool[eid]=(list(k),s,features(p))
        del image
    ids=list(pool)
    X=np.stack([pool[i][2] for i in ids])
    scale=np.vstack(list(refs.values())).std(0).clip(.002)
    dist={t:np.min([np.mean(((X-v)/scale)**2,axis=1) for v in refs[t]],axis=0) for t in targets}
    picks=[]
    used=set()
    blocks=Counter()
    for role,quota in [('training',16),('calibration',8)]:
        for j in range(quota):
            for t in targets:
                for n in np.argsort(dist[t],kind='stable'):
                    i=ids[n];k,s,_=pool[i]
                    cell=(k[0],int(i[1][0]//400),int(i[1][1]//400))
                    if i in used or (k[0]=='Map 9')!=(role=='calibration') or blocks[cell]>=3:continue
                    used.add(i);blocks[cell]+=1;picks.append((i,k,s,role,t));break
    picks.sort(key=lambda row:hashlib.sha256(str(row[0]).encode()).digest())
    doc=pymupdf.open()
    records=[];ledger=[]
    for board in artinfo:
        image=QImage(artinfo[board]['path'])
        for j,(eid,k,s,role,t) in enumerate(picks):
            if k[0]!=board:continue
            center=np.rint(np.mean(eid[1:],axis=0)).astype(int)
            x,y=(center-112).tolist()
            crop=image.copy(x,y,224,224).convertToFormat(QImage.Format.Format_RGB888)
            pix=pymupdf.Pixmap(pymupdf.csRGB,224,224,bytes(crop.constBits()),False)
            page_index=j//9
            while len(doc)<=page_index:doc.new_page(width=720,height=747)
            page=doc[page_index];cx=(j%3)*240+8;cy=((j%9)//3)*249+4
            page.insert_image((cx,cy,cx+224,cy+224),pixmap=pix)
            for ex,ey in eid[1:]:page.draw_circle((cx+ex-x,cy+ey-y),3,color=(1,0,1),width=.8)
            page.insert_text((cx,cy+238),f"{j+1:03}  {board} {k[1]} ({k[2]}, {k[3]}) side {s}",fontsize=9)
            records.append(dict(id=j+1,key=k,side=s,physical_edge=eid,role=role,page=page_index+1))
            ledger.append(dict(id=j+1,retrieval_target=t))
    doc.save(D/'artwork.pdf')
    for name,data in [('blind-edges',dict(artwork=artinfo,edges=sorted(records,key=lambda r:r['id']))),('retrieval-after-freeze',ledger)]:
        (D/(name+'.json')).write_text(json.dumps(data,indent=1))
    print(len(records),Counter((r,t) for _,_,_,r,t in picks))
if __name__=='__main__':main()
