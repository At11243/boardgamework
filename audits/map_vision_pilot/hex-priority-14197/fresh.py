"""Freeze unscored, spatially buffered transport work for independent artwork review."""
from collections import defaultdict
from hashlib import sha256
from run import Path,OUT,OLD,read,save,digest,hex_center,region_for
from audit_tools.campaign_review import campaign_cells

def main():
    old=read(OLD/'split.json')
    known=defaultdict(set)
    def block(k):
        x,y=hex_center(region_for(k)['grid'],*k[2:])
        return int(x//256),int(y//256)
    for r in old:
        bx,by=block(r['key'])
        known[r['key'][0]].update((bx+i,by+j) for i in (-1,0,1) for j in (-1,0,1))
    terrain=Path('map_terrain.json')
    records={tuple(r['key']):r['properties'] for r in read(terrain)['hexes']}
    pool=defaultdict(list)
    for k in campaign_cells(Path('assets/maps')):
        if k[0] not in ('Map 8','Map 11') or records.get(k,{}).get('transport_review_status')=='Verified':continue
        b=block(k)
        if b not in known[k[0]]:pool[k[0]].append((k,b))
    rows=[]
    for board,group in sorted(pool.items()):
        used=set()
        for k,b in sorted(group,key=lambda item:sha256(str(('hex-review-14197',item[0])).encode()).digest()):
            if b in used:continue
            rows.append(dict(key=k,source_block=b))
            used.add(b)
            if len(used)==60:break
    save(OUT/'unscored-artwork-sample.json',dict(terrain_sha256=digest(terrain),rows=rows,
        scope='Six transport sides per hex. Label from original artwork and UICFB PDF p4 before reading predictions. Record ambiguity per side. This is a spatially buffered, board-capped sample of pending transport. Historical human inspection outside the known corpus is unknown. Keep independent of future training.'))
    print(len(rows))
if __name__=='__main__':main()


