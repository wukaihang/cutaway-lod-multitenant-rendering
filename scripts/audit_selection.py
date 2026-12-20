"""CPU-only D1 ablation with fixed LOD meshes and previously measured REF masks."""
import argparse
import json
from pathlib import Path
import tempfile

import numpy as np

from scripts import native
from src.e3 import replay
from src.e3.spatial import paired_error


def count_terms(table):
    valid = table[:,1:,1] > 0
    return dict(valid=int(valid.sum()), pair_dominant=int(np.count_nonzero(
        valid & (table[:,1:,3] > table[:,1:,2]))))


def select(lib, arrays, matrices, planes, method):
    meta, table, samples, pairs = arrays
    if method == "surface":
        table = table.copy()
        table[:,:,3] = 0
    pick = np.empty((len(matrices),len(meta)),np.int8)
    result = np.empty(5)
    for i,(m,p) in enumerate(zip(matrices,planes,strict=True)):
        rc=lib.select_lod(len(meta),meta,table,samples,pairs,m,p,
                          replay.MODES["B32" if method=="sse" else "FLAT"],4,pick[i],result)
        if rc or result[1]>result[0]:
            raise ValueError(f"Budget failure at frame {i}")
    return pick


def audit(root, lib):
    folder=root/"packed/D1"
    desc=json.loads((folder/"scene.json").read_text())
    trace_dir=root/"e3-1/trajectories"
    traces=json.loads((trace_dir/"manifest.json").read_text())
    seeds=sorted(int(s) for s in traces if int(s)!=3001)
    if not seeds:
        raise ValueError("No measured trajectories")
    # None of the three selectors reads online visibility or raw build samples.
    arrays={k:replay.load_arrays(folder,desc,k,np.empty((0,2,3)),np.empty(0,dtype=int))
            for k in ("qem","fch")}
    result=dict(seeds=seeds,terms={},trajectories=[])
    n=len(np.load(folder/"Mi_10Trenton/meta.npy"))
    probes={}
    for kind in arrays:
        result["terms"][kind]=count_terms(arrays[kind][1][:n])
        with np.load(root/f"e3-0/{kind}/eval_error.npz") as f:
            probes[kind]=(f["blocks"],f["error"])
    for seed in seeds:
        path=trace_dir/f"{seed}.npz"
        sha=replay.digest(path)
        if traces[str(seed)]["sha256"]!=sha:
            raise ValueError(f"Changed trajectory {seed}")
        with np.load(path) as f:
            mm,pp=f["matrices"],f["planes"]
        trial=root/f"formal/D1/{seed}"
        ref=trial/"REF-1"
        if json.loads((ref/"run.json").read_text())["sha256"]!=sha:
            raise ValueError(f"Wrong REF {seed}")
        with np.load(root/"e3-0/ref/eval.npz") as f:
            points=f["xyz"]
        mask=np.unpackbits(np.load(ref/"visible.npy"),axis=1,count=len(points)).astype(bool)
        frame,idx=np.nonzero(mask)
        if len(mm)!=900 or mask.shape[0]!=len(mm) or not len(frame):
            raise ValueError("Incomplete trajectory or no observation")
        # A visible pair is not necessarily on the moving cutting plane.
        sweep=frame>=600
        center=points.mean(axis=1)
        dist=(center @ pp[600,:3])[idx[sweep]]+pp[frame[sweep],3]
        row=dict(seed=seed,visible=len(frame),sweep=len(dist),
                 sweep_within_1km=int((abs(dist)<=1000).sum()))
        for kind,sources in arrays.items():
            choices={m:select(lib,sources,mm,pp,m) for m in ("sse","surface","flat")}
            row[kind+"_pair_changes"]=int(np.any(choices["flat"]!=choices["surface"],axis=1).sum())
            for method,pick in choices.items():
                mode={("qem","sse"):"B32", ("fch","sse"):"FCH_SSE", ("fch","flat"):"FLAT"}.get((kind,method))
                if mode:
                    recorded=trial/(mode+"-4")
                    if not np.array_equal(pick,np.load(recorded/"levels.npy")):
                        raise ValueError(f"Selection drift {seed} {mode}")
                errors=paired_error(*probes[kind],pick,frame,idx)
                score=float(np.percentile(errors,95))
                if mode:
                    reference=json.loads((recorded/"metrics.json").read_text())["p95_m"]
                    if not np.isclose(score,reference,atol=1e-12,rtol=0):
                        raise ValueError(f"Metric drift {seed} {mode}")
                row[kind+"_"+method]=score
        result["trajectories"].append(row)
    result["median_m"]={k:float(np.median([r[k] for r in result["trajectories"]]))
                        for k in row if k.endswith(("_sse","_surface","_flat"))}
    return result


def section_budget(root, scene, seeds):
    """Price a conservative rule using only block bounds and the recorded active set."""
    folder=root/"packed"/scene
    names=json.loads((folder/"scene.json").read_text())["names"]
    bounds=np.vstack([np.load(folder/n/"meta.npy") for n in names])
    counts=np.concatenate([np.load(folder/n/(replay.kind_for(folder/n,"qem")+"-levels.npy"))
                           for n in names])[:,:,1]
    full=counts[:,0]
    coarse=np.min(np.where(counts>0,counts,np.inf),axis=1)
    half=(bounds[:,3:6]-bounds[:,:3])/2
    center=bounds[:,:3]+half
    ratios=[]
    for seed in seeds:
        traces=root/"e3-1/trajectories" if scene in ("D1","full") else folder/"trajectories"
        with np.load(traces/f"{seed}.npz") as f:
            p=f["planes"][600:]
        record=root/f"formal/{scene}/{seed}/B33-4"
        if replay.digest(traces/f"{seed}.npz")!=json.loads((record/"run.json").read_text())["sha256"]:
            raise ValueError(f"Different B33 trajectory {seed}")
        active=np.load(record/"levels.npy")[600:]>=0
        intersect=active & (abs(p[:,:3]@center.T+p[:,3:4])<=abs(p[:,:3])@half.T)
        cost=active@coarse+intersect@(full-coarse)
        ratios.extend(cost/(active@full))
    return dict(sweep_frames=len(ratios),exceed={str(d):int((np.asarray(ratios)>1/d).sum())
                                                 for d in (8,4,2)})


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run",type=Path,help="A completed chapter 3 run directory")
    parser.add_argument("--budget-scenes",nargs="+",choices=["D1","D2","D3","full"],default=[])
    args=parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        native.build("g++",base=Path(tmp))
        report=audit(args.run,replay.library(Path(tmp)/"packed"))
        report["budgets"]={s:section_budget(args.run,s,report["seeds"]) for s in args.budget_scenes}
        print(json.dumps(report,indent=2,allow_nan=False))
