"""Verify the compiled selector against enumeration and the archived CPU pilot."""
from itertools import product, combinations_with_replacement
from math import inf
import json
import numpy as np
from .gdb import OUT
from .pack import CACHE
from .prepare import require
from .replay import MODES, library, load_arrays, probes, states


def exhaustive():
    groups=list(combinations_with_replacement(product(range(3),(1,2,3)),2))
    lib=library()
    meta=np.zeros((4,10))
    table=np.zeros((4,5,4))
    empty=np.empty((0,3))
    pick=np.empty(4,dtype=np.int8)
    result=np.empty(5)
    matrix=np.eye(4)
    plane=np.zeros(4)
    n=0
    for case in combinations_with_replacement(groups,3):
        # Like a stored LOD table, present snapshots in descending cost order.
        for i,g in enumerate(case):
            for j,(q,c) in enumerate(sorted(g,key=lambda x:-x[1])):
                table[i,j,1:3]=c,q
        brute=[(max(e for e,_ in combo),sum(c for _,c in combo)) for combo in product(*case)]
        for budget in range(2,10):
            # A zero-error padding block with minimum cost 1 encodes an arbitrary
            # integer budget using the renderer's floor(total REF / divisor).
            table[3,0,1]=10*(budget+1)-table[:3,0,1].sum()
            table[3,1,1]=1
            rc=lib.select_lod(4,meta,table,empty,empty,matrix,plane,4,10,pick,result)
            best=min((e for e,c in brute if c<=budget),default=inf)
            require((rc==1 and best==inf) or (rc==0 and result[2]==best and
                   result[1]<=budget+1 and table[np.arange(4),pick,2].max()==best),"Native optimum")
            n+=1
    return n


def calibration():
    lib=library()
    folder=CACHE/"D1"
    desc=json.loads((folder/"scene.json").read_text())
    build,ids,_=probes("D1",folder)
    archive=OUT/"calibration"
    run=json.loads((archive/"run.json").read_text())
    jobs=list(run["jobs"].values())
    with np.load(archive/"replay.npz") as f:
        ref=f["levels"].reshape(900,len(jobs),-1)
    sha,matrices,planes=states("D1",3001)
    require(sha==run["trajectory_sha256"],"Calibration input")
    pick=np.empty(ref.shape[-1],dtype=np.int8)
    result=np.empty(5)
    count=0
    for kind in ("qem","b33","fch"):
        args=load_arrays(folder,desc,kind,build,ids)
        for j,(mode,div) in enumerate(jobs):
            if run["methods"][mode]!=kind:
                continue
            for i,(m,p) in enumerate(zip(matrices,planes)):
                code=lib.select_lod(len(pick),*args,m,p,MODES[mode],div,pick,result)
                require(not code and np.array_equal(ref[i,j],pick),
                        (i,mode,div,np.flatnonzero(ref[i,j]!=pick)))
                count+=1
    return count


if __name__=="__main__":
    print("exhaustive",exhaustive(),flush=True)
    print("archived selections",calibration(),flush=True)
