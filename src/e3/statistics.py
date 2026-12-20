"""One statistical unit per seed. Report paired deltas before any cross-chapter test."""
from itertools import combinations
import json
from pathlib import Path
import numpy as np
from scipy.stats import binomtest

from .batch import RESULTS, matrix
from .design import CORE, SEEDS, STEPS
from .metrics import csv_write
from .prepare import require

from .environment import REPORT
from .device import evidence_device
TAB=REPORT/"tables"
def read(scene,seed,mode,div=4):
    return json.loads((RESULTS/scene/str(seed)/f"{mode}-{div}"/"metrics.json").read_text())


def series(scene,mode,div=4):
    return [read(scene,s,mode,div) for s in SEEDS]


def stats(x):
    x=np.asarray(x,dtype=float)
    require(np.isfinite(x).all(),"Missing paired trajectory")
    keep=x[x!=0]
    n=len(keep)
    rng=np.random.default_rng(3400)
    boot=np.median(rng.choice(x,size=(10000,len(x))),axis=1)
    lo,hi=np.percentile(boot,[2.5,97.5])
    q1,med,q3=np.percentile(x,[25,50,75])
    return dict(n=len(x), effective=n, negative=int((x<0).sum()), positive=int((x>0).sum()),
                q1=q1,median=med,q3=q3,iqr=q3-q1,ci_low=lo,ci_high=hi,
                sign_p=binomtest(int((keep<0).sum()),n).pvalue if n else None)


def aggregate(rows):
    require(len(rows)==10 and {r["seed"] for r in rows}==set(SEEDS),"Incomplete comparison")
    out={k:rows[0][k] for k in ("scene","mode","divisor")}
    out.update(frames=sum(r["frames"] for r in rows),infeasible=sum(r["infeasible"] for r in rows),
               max_mib=max(r["max_used_mib"] for r in rows),rss_max_mib=max(r["rss_kib"] for r in rows)/1024,
               triangles_frame=np.median([r["triangles"]/r["frames"] for r in rows]),
               budget_use=sum(r["triangles"] for r in rows)/sum(r["budget"] for r in rows),
               missed=sum(r["over_33ms"] for r in rows))
    for k in ("p95_m","low_m","high_m","wide_p95_m","rms_m","surface_p95_m","p50_ms","p95_ms",
              "p99_ms","select_p95_ms","coverage","changed_rate","occluded_rate","first_frame_s","load_s"):
        values=[r[k] for r in rows if r.get(k) is not None]
        out[k]=float(np.median(values)) if len(values)==10 else None
    for k in ("zero_frames","empty_frustum","observations"):
        out[k]=sum(r.get(k,0) for r in rows)
    for i,angle in enumerate([0,45,90]):
        values=[r["angle_p95_m"][i] for r in rows if r.get("angle_p95_m")]
        out[f"angle_{angle}_m"]=float(np.median(values)) if len(values)==10 and None not in values else None
    return out


def reversals():
    rows=[]
    for div in (8,4,2):
        for seed in SEEDS:
            values={}
            for mode in CORE:
                path=RESULTS/"D1"/str(seed)/f"{mode}-{div}"/"metrics.csv"
                data=np.genfromtxt(path,delimiter=",",names=True,usecols=("sse_px","p95_m","visible"))
                values[mode]=data
            for left,right in combinations(CORE,2):
                a,b=values[left],values[right]
                require(np.array_equal(a["visible"],b["visible"]),"Different denominators")
                score=(a["sse_px"]-b["sse_px"])*(a["p95_m"]-b["p95_m"])
                valid=int(np.isfinite(score).sum())
                count=int((score<0).sum())
                rows.append(dict(seed=seed,divisor=div,left=left,right=right,
                            valid=valid,missing=len(score)-valid,reverse=count,
                            tie=int((score==0).sum()),same=int((score>0).sum()),
                            reverse_fraction=count/valid if valid else None))
    csv_write(TAB/"reversals.csv",rows)
    return rows


def primary():
    rows=[]
    for seed in SEEDS:
        b=read("D1",seed,"B32")
        a=read("D1",seed,"FLAT")
        require(a["sha256"]==b["sha256"] and a["observations"]==b["observations"] and
                a["budget"]==b["budget"] and not (a["infeasible"] or b["infeasible"]),"Primary pairing")
        require(a["observations"] > 0, "No visible geological pairs")
        rows.append(dict(seed=seed, observations=a["observations"], b32_m=b["p95_m"],flat_m=a["p95_m"],
                         delta_m=a["p95_m"]-b["p95_m"],
                         reduction=1-a["p95_m"]/b["p95_m"] if b["p95_m"] else None,
                         rms_delta_m=a["rms_m"]-b["rms_m"],
                         low_gain_m=b["low_m"]-a["low_m"], high_gain_m=b["high_m"]-a["high_m"],
                         b32_ms=b["p95_ms"],flat_ms=a["p95_ms"],delta_ms=a["p95_ms"]-b["p95_ms"],
                         select_delta_ms=a["select_p95_ms"]-b["select_p95_ms"]))
    tests={k:stats([r[k] for r in rows]) for k in ("delta_m","rms_delta_m","delta_ms","select_delta_ms")}
    reductions=[r["reduction"] for r in rows if r["reduction"] is not None]
    tests.update(candidate="FLAT",baseline="B32",divisor=4,relative_n=len(reductions),
                 median_relative_reduction=float(np.median(reductions)) if reductions else None)
    csv_write(TAB/"paired.csv",rows)
    (TAB/"primary.json").write_text(json.dumps(tests,indent=2, allow_nan=False)+"\n")
    return tests


def factorial():
    rows=[]
    for seed in SEEDS:
        a,b,c,d=[read("D1",seed,k)["p95_m"] for k in ("B32","QEM_CAFE","FCH_SSE","FCH_CAFE")]
        rows.append(dict(seed=seed,qem_sse=a,qem_cafe=b,fch_sse=c,fch_cafe=d,
                         fch_at_sse=c-a,fch_at_cafe=d-b,cafe_at_qem=b-a,cafe_at_fch=d-c,
                         interaction=(d-c)-(b-a)))
    csv_write(TAB/"factorial.csv",rows)
    return rows


def complete(core_only=False):
    TAB.mkdir(parents=True,exist_ok=True)
    schedule=matrix(["core"]) if core_only else matrix()
    prefix="core_" if core_only else ""
    records=[]
    groups={}
    devices=set()
    for scene,seed,mode,div in schedule:
        path=RESULTS/scene/str(seed)/f"{mode}-{div}"
        data=read(scene,seed,mode,div)
        run=json.loads((path/"run.json").read_text())
        devices.add((run["gpu"]["uuid"],run["gpu"]["index"]))
        require(run["frames"]==900 and run["infeasible"]==0,"Report failures explicitly")
        records.append(data)
        groups.setdefault((scene,mode,div),[]).append(data)
    card=evidence_device()
    require(devices=={(card["uuid"],card["index"])},"GPU mismatch")
    keys=sorted(set().union(*(r.keys() for r in records)))
    csv_write(TAB/(prefix+"trajectories.csv"),[{k:r.get(k) for k in keys} for r in records])
    csv_write(TAB/(prefix+"summary.csv"),[aggregate(rows) for rows in groups.values()])
    print(primary())
    if not core_only:
        factorial()
        reversals()
    print(len(records),sum(r["frames"] for r in records),devices)


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("--core",action="store_true")
    complete(parser.parse_args().core)
