"""Read-only transport priority for one hex with the frozen two-view experiment."""
import argparse
import numpy as np
from run import OUT,OLD,read,digest,loader,margin,context,edge_sample,edge_id,QImageReader,QImage,Path,barbarossa_grids

def priority(key,two_view=False):
    cfg=read(OUT/'freeze.json')
    paths=[OLD/'wide/wide.npz',OUT/'context.npz']
    if [digest(p) for p in paths]!=[cfg['narrow'],cfg['context']]:
        raise ValueError('Checkpoint checksum mismatch')
    models=[loader(p) for p in paths]
    refs={edge_id(r['key'],r['side']):(r['key'],r['side']) for r in read(OLD/'split.json')}
    QImageReader.setAllocationLimit(2048)
    art=QImage(str(Path('assets/maps')/barbarossa_grids[key[0]]['filename']))
    if art.isNull():raise ValueError('Missing board artwork')
    operating=cfg['selected'] if two_view else cfg['options'][0]
    w=operating['weight']
    scores=[]
    for side in range(6):
        k,j=refs.get(edge_id(key,side),(key,side))
        a,b=edge_sample(art,k,j),context(art,k,j)
        if a is None or b is None:return 'manual review (clipped side)',None
        scores.append((1-w)*margin(models[0],a)+w*margin(models[1],b))
    score=max(scores)
    return ('review first' if score>=operating['threshold'] else 'later review'),score

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('board')
    p.add_argument('region')
    p.add_argument('col',type=int)
    p.add_argument('row',type=int)
    p.add_argument('--two-view',action='store_true')
    a=p.parse_args()
    print(priority((a.board,a.region,a.col,a.row),a.two_view))

