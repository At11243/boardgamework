"""Local olive-ink components: fine symbols rather than whole-crop color."""
import numpy as np
from audit_tools.terrain import rgb_array

def components(mask):
    remaining=set(map(tuple,np.argwhere(mask))); result=[]
    while remaining:
        start=remaining.pop(); stack=[start]; points=[]
        while stack:
            y,x=stack.pop(); points.append((y,x))
            for dy,dx in [(-1,0),(1,0),(0,-1),(0,1)]:
                q=(y+dy,x+dx)
                if q in remaining:remaining.remove(q);stack.append(q)
        result.append(np.array(points))
    return result

def symbol_features(image, mask):
    a=rgb_array(image).astype(float)/255; gray=a.mean(axis=2)
    background=float(np.median(gray[mask]))
    # Olive printed vegetation differs from neutral black text/roads and blue water.
    ink=mask & (a[:,:,1]-a[:,:,2]>.08) & (a[:,:,0]-a[:,:,2]>.055) & (gray>.25) & (gray<background-.06)
    # Antialiasing blends black roads/text with olive paper, creating false green
    # edge pixels. Exclude a two-pixel halo around the genuinely dark core.
    black=(gray<.38)&mask; padded_black=np.pad(black,2);halo=np.zeros_like(black)
    for dy in range(5):
        for dx in range(5):halo |= padded_black[dy:dy+black.shape[0],dx:dx+black.shape[1]]
    ink &= ~halo
    # Join anti-aliased fragments within one native pixel; never rescale the image.
    padded=np.pad(ink,1); joined=np.zeros_like(ink)
    for dy in range(3):
        for dx in range(3):joined |= padded[dy:dy+ink.shape[0],dx:dx+ink.shape[1]]
    joined &= mask
    patches=[]
    for points in components(joined):
        yy,xx=points[:,0],points[:,1];height=int(yy.max()-yy.min()+1);width=int(xx.max()-xx.min()+1)
        count=int(ink[yy,xx].sum())
        # Large forest patches/background are outside this three-texture prototype.
        if count>=2 and max(height,width)<=30 and len(points)<=400:patches.append((width,height,count))
    area=max(int(mask.sum()),1);f=[];names=[]
    for field,index,bins in [('width',0,[0,5,8,12,18,31]),('height',1,[0,5,8,12,18,31]),('ink_area',2,[0,5,12,25,60,401])]:
        hist=np.histogram([p[index] for p in patches],bins)[0]/area*1000
        f.extend(hist.tolist());names.extend(f'olive_{field}_bin{i}' for i in range(len(hist)))
    f.extend([float(ink.sum()/area),len(patches)/area*1000])
    names.extend(['olive_coverage','olive_component_density'])
    return np.array(f),names,ink

def fit_model(x,y,kind):
    mean=x.mean(axis=0);scale=np.maximum(x.std(axis=0),.05)
    return {'mean':mean,'scale':scale,'x':(x-mean)/scale,'y':np.array(y),'kind':kind}

def classify(x, model):
    from audit_tools.terrain_baseline import CLASSES
    z=(x-model['mean'])/model['scale']; distance=((z[:,None,:]-model['x'][None,:,:])**2).mean(axis=2)
    if model['kind']=='centroid':
        centers=np.array([model['x'][model['y']==c].mean(axis=0) for c in CLASSES])
        d=((z[:,None,:]-centers[None,:,:])**2).mean(axis=2)
        return np.array(CLASSES)[d.argmin(axis=1)]
    k=int(model['kind'][3:]); nearest=np.argsort(distance,axis=1)[:,:k]
    votes=np.array([[sum(1/(distance[i,j]+.05) for j in ns if model['y'][j]==c) for c in CLASSES] for i,ns in enumerate(nearest)])
    return np.array(CLASSES)[votes.argmax(axis=1)]
