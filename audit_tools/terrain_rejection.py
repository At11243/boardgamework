"""NumPy gate: classify target textures only when appearance is in scope."""
import numpy as np

def fit_gate(x,y,kind):
    x=np.asarray(x,float);y=np.asarray(y,float)
    if x.ndim!=2 or len(x)!=len(y) or set(y.tolist())!={-1.,1.}:
        raise ValueError('Gate requires aligned features and both target (+1) and Other (-1) examples.')
    if not np.isfinite(x).all():raise ValueError('Non-finite gate features.')
    mean=x.mean(axis=0);scale=np.maximum(x.std(axis=0),.05);z=(x-mean)/scale
    model={'mean':mean,'scale':scale,'x':z,'y':np.asarray(y,float),'kind':kind}
    if kind.startswith('ridge'):
        design=np.c_[np.ones(len(z)),z];weights=np.array([len(y)/(2*sum(y==v)) for v in y])
        penalty=np.eye(design.shape[1])*float(kind[5:]);penalty[0,0]=0
        model['coef']=np.linalg.solve(design.T@(design*weights[:,None])+penalty,design.T@(weights*y))
    return model

def gate_score(x,model):
    z=(x-model['mean'])/model['scale']
    if model['kind'].startswith('ridge'):return np.c_[np.ones(len(z)),z]@model['coef']
    distances=((z[:,None,:]-model['x'][None,:,:])**2).mean(axis=2);nearest=np.argsort(distances,axis=1)[:,:int(model['kind'][3:])]
    return np.array([np.sum(model['y'][ns]/(distances[i,ns]+.05))/np.sum(1/(distances[i,ns]+.05)) for i,ns in enumerate(nearest)])

def spatial_masks(groups,eligible,group):
    validation=np.array([eligible[i] and g==group for i,g in enumerate(groups)])
    training=np.array([eligible[i] and not(g[0]==group[0] and abs(g[1]-group[1])<=1 and abs(g[2]-group[2])<=1) for i,g in enumerate(groups)])
    return training,validation
