"""Offline sampling of the moving plane's intersection with layered meshes.

Use the actual submitted triangle lists. Include all REF horizons in the frustum
on the selected transect, without a frontmost-pixel test. No GPU is accessed.
"""
import argparse
import ctypes as ct
import json
from pathlib import Path
import tempfile

import numpy as np

from src.e3.build_lod import native
from src.e3.prepare import ORIGIN, BLOCK, require
from src.e3.replay import digest, hierarchy, kind_for

FRAMES = np.r_[np.arange(600,900,30),899]
STATIONS = np.arange(-31937.5,32000.,125)


def stations(planes, target):
    normal = planes[0,:2]
    require(np.allclose(planes[:,:2],normal) and np.allclose(planes[:,2],0)
            and np.isclose(np.linalg.norm(normal),1), "Expected parallel vertical planes")
    tangent = np.array([-normal[1],normal[0]])
    offsets = -(planes[:,3] + normal@target[:2])
    return target[:2]+normal[None,None,:]*offsets[:,None,None]+STATIONS[None,:,None]*tangent


def load_trial(root, scene, seed, folder, sha):
    path=folder/f"{seed}.npz"
    require(digest(path)==sha, "Trajectory drift")
    with np.load(path) as trace:
        xy=stations(trace["planes"][FRAMES],trace["target"])
        matrices=trace["matrices"][FRAMES]
    levels=[]
    for mode in ("B32","FLAT"):
        trial=root/f"formal/{scene}/{seed}/{mode}-4"
        run=json.loads((trial/"run.json").read_text())
        require(run["sha256"]==sha and run["mode"]==mode and run["divisor"]==4
                and run["frames"]==900 and not run["infeasible"]
                and run["resolution"]==[1920,1080], "Unpaired trial")
        levels.append(np.load(trial/"levels.npy")[FRAMES])
    return xy,matrices,levels


def block_ids(ref, xy):
    with np.load(ref) as f:
        grid,blocks,tr=f["index"],f["blocks"],f["transform"]
    x,y=np.floor((xy+ORIGIN-tr[[0,3]])/tr[[1,5]]-.5).astype(int).T
    valid=np.flatnonzero((x>=0)&(y>=0)&(x<grid.shape[1]-1)&(y<grid.shape[0]-1))
    valid=valid[np.logical_and.reduce([grid[y[valid]+i,x[valid]+j]>=0 for i in (0,1) for j in (0,1)])]
    lookup=np.full((grid.shape[0]//BLOCK+1,grid.shape[1]//BLOCK+1),-1)
    lookup[blocks[:,0]//BLOCK,blocks[:,1]//BLOCK]=np.arange(len(blocks))
    ids=lookup[y[valid]//BLOCK,x[valid]//BLOCK]
    require((ids>=0).all(),"Missing block")
    return valid,ids,len(blocks)


def section_errors(lib, layer, ref, scene, xy, matrices, picks, offset):
    valid,ids,n=block_ids(ref,xy)
    pts=np.load(layer/"vertices.npy").astype("f8")
    window=np.column_stack([xy,np.zeros(len(xy))])
    heights=np.full((3,len(xy)),np.nan)
    for k,mode in enumerate(("REF","B32","FLAT")):
        kind=kind_for(layer,hierarchy(scene,mode))
        faces=np.load(layer/(kind+"-faces.npy"),mmap_mode="r")
        table=np.load(layer/(kind+"-levels.npy"))
        require(n==len(table),"Inconsistent block count")
        for b in np.unique(ids):
            q=valid[ids==b]
            levels=np.zeros(len(q),dtype=int) if k==0 else picks[k-1,q//len(STATIONS),offset+b]
            for level in np.unique(levels):
                if level<0:
                    continue
                sel=q[levels==level]
                start,count=map(int,table[b,level,:2])
                out=np.empty(len(sel))
                rc=lib.probe(pts,faces[start:start+count],count,window[sel],len(sel),out)
                require(not rc, f"Uncovered sample in {layer.name}, {mode}, block {b}")
                heights[k,sel]=out
    points=np.column_stack([xy[valid],heights[0,valid],np.ones(len(valid))])
    projected=(matrices[valid//len(STATIONS)]@points[:,:,None])[:,:,0]
    view=(abs(projected[:,:3])<=projected[:,3:]).all(axis=1)&(projected[:,3]>0)
    vid=valid[view]
    require(np.isfinite(heights[:,vid]).all(),"Missing in-frustum sample")
    errors=[abs(heights[0,vid]-h[vid]) for h in heights[1:]]
    for k in (1,2):
        test=points[view].copy()
        test[:,2]=heights[k,vid]
        a=projected[view]
        b=(matrices[vid//len(STATIONS)]@test[:,:,None])[:,:,0]
        errors.append(np.linalg.norm((a[:,:2]/a[:,3:]-b[:,:2]/b[:,3:])*[960,540],axis=1))
    return n,vid//(len(STATIONS)*len(FRAMES)),np.column_stack(errors)


def audit(lib,root,scene):
    folder=root/"packed"/scene
    names=json.loads((folder/"scene.json").read_text())["names"]
    traces=root/"e3-1/trajectories" if scene=="D1" else folder/"trajectories"
    manifest=json.loads((traces/"manifest.json").read_text())
    seeds=sorted(int(s) for s in manifest if int(s)!=3001)
    trials=[load_trial(root,scene,s,traces,manifest[str(s)]["sha256"]) for s in seeds]
    xy=np.vstack([t[0] for t in trials]).reshape(-1,2)
    matrices=np.vstack([t[1] for t in trials])
    picks=np.concatenate([t[2] for t in trials],axis=1)
    sums=[[] for _ in seeds]
    offset=0
    for name in names:
        ref=(root/"e3-0" if scene=="D1" else root/"expanded"/scene)/"ref"/(name+".npz")
        count,group,errors=section_errors(lib,folder/name,ref,scene,xy,matrices,picks,offset)
        offset+=count
        for i in range(len(seeds)):
            sums[i].append(errors[group==i])
    require(offset==picks.shape[2],"Unexpected level layout")
    rows=[np.vstack(part) for part in sums]
    require(all(len(r) for r in rows),"No supported observations on a trajectory")
    scores=np.array([np.percentile(r,95,axis=0) for r in rows])
    return dict(seeds=seeds,observations=[len(r) for r in rows],p95=scores.tolist(),
                median=np.median(scores,axis=0).tolist(),
                flat_lower=int((scores[:,1]<scores[:,0]).sum()),
                ties=int((scores[:,1]==scores[:,0]).sum()))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run",type=Path)
    parser.add_argument("--scenes",choices=["D1","D2","D3"],nargs="+",default=["D1"])
    args=parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        lib=native(workdir=Path(tmp))
        f64=np.ctypeslib.ndpointer(np.float64,flags="C_CONTIGUOUS")
        i32=np.ctypeslib.ndpointer(np.int32,flags="C_CONTIGUOUS")
        lib.probe.argtypes=[f64,i32,ct.c_int,f64,ct.c_int,f64]
        print(json.dumps(dict(columns=["B32_m","FLAT_m","B32_px","FLAT_px"],
                              frames=FRAMES.tolist(),scenes={s:audit(lib,args.run,s) for s in args.scenes}),
                         indent=2,allow_nan=False))
