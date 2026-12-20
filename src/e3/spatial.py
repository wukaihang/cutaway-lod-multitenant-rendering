"""Exploratory spatial sensitivity of the primary D1 observation, on the same masks."""
import json
import numpy as np
from .gdb import OUT
from .metrics import csv_write, percentile
from .prepare import require
from .replay import hierarchy
from .review_data import PLAN, STORE, TABLES
from .statistics import RESULTS, SEEDS
from .trajectories import FOLDER

METHODS = ("B32","B33","FCH_CAFE")
FRAME = 450


def in_window(offset_m):
    return (abs(offset_m)<=32000).all(axis=1)


def paired_error(block,e,pick,frame,idx):
    error = []
    for side in range(2):
        level = pick[frame,block[idx,side]]
        require((level>=0).all(),"Visible pair in culled block")
        error.append(e[idx,side,level])
    return abs(error[0]-error[1])


def observations(seed,n):
    if seed in SEEDS:
        folder = RESULTS/"D1"/str(seed)
        mask = np.unpackbits(np.load(folder/"REF-1/visible.npy"),axis=1,count=n)
        picks = {m:np.load(folder/(m+"-4")/"levels.npy") for m in METHODS}
        trace = FOLDER/f"{seed}.npz"
    else:
        folder = STORE/"D1"
        with np.load(folder/"probes.npz") as f:
            start = len(f["block"])
        with np.load(folder/f"visibility-{seed}.npz") as f, np.load(folder/f"picks-{seed}.npz") as p:
            require(np.array_equal(f["frames"],p["frames"]),"Different frame ids")
            endpoints = np.unpackbits(f["visible"],axis=1)[:,start:start+2*n]
            mask = endpoints.reshape(len(endpoints),n,2).all(2)
            picks = {m:p[m] for m in METHODS}
        trace = folder/f"{seed}.npz"
    with np.load(trace) as f:
        target = f["target"]
    return target[:2],mask,picks


def tables():
    for m in METHODS:
        with np.load(OUT/hierarchy("D1",m)/"eval_error.npz") as f:
            yield m,(f["blocks"],f["error"])


def run():
    with np.load(OUT/"ref/eval.npz") as f:
        points = f["xyz"][:,:,:2].mean(1)
    errors = dict(tables())
    rows = []
    for seed in (*SEEDS,*PLAN["seeds"]):
        target,mask,picks = observations(seed,len(points))
        frame,idx = np.nonzero(mask)
        inside = in_window(points-target)[idx]
        sets = {"all":np.ones(len(idx),bool),"inside":inside,"outside":~inside}
        if seed in SEEDS:
            sets["inside450"] = inside & (frame==FRAME)
        require(int(inside.sum()+(~inside).sum())==len(idx),"Partition")
        values = {key:dict(seed=seed,region=key,n=int(sel.sum()),unique=len(np.unique(idx[sel])))
                  for key,sel in sets.items()}
        for m,pick in picks.items():
            error = paired_error(*errors[m],pick,frame,idx)
            if seed in SEEDS:
                stats = RESULTS/"D1"/str(seed)/(m+"-4")/"metrics.json"
                require(percentile(error)==json.loads(stats.read_text())["p95_m"],"P95 drift")
            for key,sel in sets.items():
                values[key][m] = percentile(error[sel])
        rows.extend(values.values())
    csv_write(TABLES/"spatial.csv",rows)
    for group in (SEEDS,PLAN["seeds"]):
        for key in ("all","inside","outside","inside450"):
            rec = [r for r in rows if r["seed"] in group and r["region"]==key and r["n"]]
            if not rec:
                continue
            vals = np.array([[r[m] for m in METHODS] for r in rec])
            print(group[0],key,len(rec),sum(r["n"] for r in rec),np.median(vals,0),
                  (vals[:,2,None]<vals).sum(0),(vals[:,2,None]==vals).sum(0))


if __name__=="__main__":
    run()
