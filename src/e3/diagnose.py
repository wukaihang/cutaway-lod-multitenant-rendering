"""Account for the largest block-level contributions to whole-surface RMS."""
import json
import numpy as np
from .metrics import geometry, csv_write
from .replay import load_arrays, states, probes
from .statistics import SEEDS, TAB, RESULTS
from .pack import CACHE


def account(scene):
    folder=CACHE/scene
    desc=json.loads((folder/"scene.json").read_text())
    kind="fch" if scene=="D1" else "qem"
    build,ids,_=probes(scene,folder)
    meta,table,samples,_=load_arrays(folder,desc,kind,build,ids)
    _,ends,_,sq=geometry(scene,kind)
    sq=sq.reshape(-1,5)
    layers=[name for name in desc["names"] for _ in np.load(folder/name/"meta.npy")]
    rows=[]
    for seed in SEEDS:
        _,matrices,planes=states(scene,seed)
        d=RESULTS/scene/str(seed)
        pick=np.load(d/"FCH_CAFE-4/levels.npy")
        base=np.load(d/"FLAT-4/levels.npy")
        used=np.where(pick>=0,sq[np.arange(len(meta)),pick],0)
        contribution=used.sum(axis=0)
        top=contribution.argsort()[::-1][:20]
        for j,k in enumerate(top):
            start,end=meta[k,6:8].astype(int)
            pts=np.column_stack((samples[start:end],np.ones(end-start)))
            active=pick[:,k]>=0
            if len(pts):
                clip=matrices[active]@pts.T
                keep=(planes[active]@pts.T>=0)
                view=(abs(clip[:,:3])<=clip[:,3:]).all(axis=1)
                retained=(view&keep).mean(axis=1)
            else:
                retained=np.zeros(active.sum())
            loss=used[active,k]
            full=sq[k,base[active,k]]
            rows.append(dict(scene=scene,seed=seed,rank=j+1,layer=layers[k],block=k,
                        submitted=int(active.sum()),samples=end-start,zero=int((retained==0).sum()),
                        mean_weight=float(retained.mean()) if len(retained) else None,
                        squared_error=float(loss.sum()),flat_squared_error=float(full.sum()),
                        share=float(loss.sum()/contribution.sum()),
                        zero_share=float(loss[retained==0].sum()/contribution.sum()),
                        max_ez=float(table[k,pick[active,k],2].max(initial=0))))
    print(scene, 'top 20 share / zero-weight share',*[np.median(np.array([r[k] for r in rows]).reshape(10,20).sum(1)) for k in ("share","zero_share")])
    return rows


if __name__=="__main__":
    rows=[]
    for scene in ("D2","D3","D1"):
        rows+=account(scene)
        geometry.cache_clear()
    csv_write(TAB/"rms_diagnostics.csv",rows)
