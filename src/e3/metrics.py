"""Audit per-frame selections and compute paired and surface metrics offline."""
import argparse
import ctypes as ct
import csv
from functools import lru_cache
import json
from pathlib import Path
import numpy as np

from .batch import RESULTS
from .design import SEEDS
from .gdb import OUT
from .pack import CACHE
from .prepare import require
from .replay import hierarchy,kind_for,states

def csv_write(path, rows):
    with path.open("w",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


@lru_cache(maxsize=3)
def geometry(scene,kind):
    folder=CACHE/scene
    tables,counts,errors=[],[],[]
    for name in json.loads((folder/"scene.json").read_text())["names"]:
        d=folder/name
        prefix=kind_for(d,kind)
        tables.append(np.load(d/(prefix+"-levels.npy")))
        if scene!="full":
            counts.append(np.load(d/(prefix+"-lengths.npy")))
            errors.append(np.load(d/(prefix+"-errors.npy")))
    table=np.concatenate(tables)
    if not counts:
        return table,None,None,None
    ends=np.r_[0,np.cumsum(np.concatenate(counts))]
    z=np.concatenate(errors)
    require(ends[-1]==len(z) and np.isfinite(z).all(),"Vertical residuals")
    sq=np.array([np.sum(np.square(z[i:j])) for i,j in zip(ends,ends[1:])])
    return table,ends,z,sq


def surface(pick,ends,z,sq):
    n=pick.shape[1]
    visits=np.stack([(pick==j).sum(axis=0) for j in range(5)],axis=1).ravel()
    lib=ct.CDLL(str(CACHE/"quality.so"))
    lib.p95.restype=ct.c_double
    lib.p95.argtypes=[ct.c_int,ct.c_void_p,ct.c_void_p,ct.c_void_p]
    p95=lib.p95(n*5,z.ctypes.data,ends.ctypes.data,visits.ctypes.data)
    total=int(visits@np.diff(ends))
    return dict(vertex_observations=total,surface_p95_m=p95 if total else None,
                rms_m=float(np.sqrt((visits@sq)/total)) if total else None)


def mask(path,n):
    return np.unpackbits(np.load(path),axis=1,count=n).astype(bool)


def percentile(values):
    return float(np.percentile(values,95)) if len(values) else None


def paired(dest,scene,kind,pick,refdir,rows,summary):
    files=[OUT/kind/(k+"_error.npz") for k in ("eval","wide")] if scene=="D1" else [CACHE/scene/(kind+"-eval.npz")]
    sets=[]
    for path in files:
        with np.load(path) as f:
            sets.append((f["blocks"],f["error"]))
    n=sum(len(block) for block,_ in sets)
    refs=mask(refdir/"visible.npy",n)
    frust=mask(refdir/"frustum.npy",n)
    kept=mask(refdir/"kept.npy",n)
    actual=mask(dest/"visible.npy",n)
    require((refs<=kept).all() and (kept<=frust).all(),"REF visibility")
    for start,(block,error) in zip((0,len(sets[0][0])),sets):
        sl=slice(start,start+len(block))
        vis=refs[:,sl]
        frame,idx=np.nonzero(vis)
        residual=[]
        for side in range(2):
            levels=pick[frame,block[idx,side]]
            require((levels>=0).all(),"Culled reference")
            residual.append(error[idx,side,levels])
        diff=abs(residual[0]-residual[1])
        require(np.isfinite(diff).all(),"Nonfinite residual")
        if start:
            summary.update(wide_p95_m=percentile(diff),wide_observations=len(diff))
            continue
        cnt=vis.sum(axis=1)
        pre=frust[:,sl].sum(axis=1)
        retained=kept[:,sl].sum(axis=1)
        changed=(vis!=actual[:,sl]).sum(axis=1)
        exposure=cnt/np.where(pre,pre,1)
        ordered=np.argsort(exposure,kind="stable")
        positive=ordered[cnt[ordered]>0]
        third=len(positive)//3
        low,high=positive[:third],positive[len(positive)-third:]
        groups=np.zeros(len(cnt),dtype=int)
        groups[low]=-1
        groups[high]=1
        angle_scores=[]
        if scene.startswith("step"):
            angle_scores=[percentile(diff[frame//300==i]) for i in range(3)]
        summary.update(p95_m=percentile(diff),observations=len(diff),distinct_pairs=int(vis.any(0).sum()),
            low_m=percentile(diff[groups[frame]==-1]),high_m=percentile(diff[groups[frame]==1]),
            zero_frames=int((cnt==0).sum()),empty_frustum=int((pre==0).sum()),
            coverage=float(cnt.sum()/pre.sum()) if pre.sum() else None,
            changed_rate=float(changed.sum()/vis.size),
            occluded_rate=float(1-cnt.sum()/retained.sum()) if retained.sum() else None,
            angle_p95_m=angle_scores)
        ends=np.r_[0,np.cumsum(cnt)]
        for i,r in enumerate(rows):
            r.update(visible=int(cnt[i]),frustum=int(pre[i]),kept=int(retained[i]),
                     exposure=float(exposure[i]) if pre[i] else None,third=int(groups[i]),
                     changed=int(changed[i]),p95_m=percentile(diff[ends[i]:ends[i+1]]))
        if summary["mode"]=="REF":
            require(not diff.any(),"REF self-comparison")
        if len(diff):
            np.savez(dest/"distribution.npz",q=np.linspace(0,1,101),errors=np.percentile(diff,np.arange(101)))


def evaluate(dest):
    run=json.loads((dest/"run.json").read_text())
    scene,seed,mode,div=[run[k] for k in ("scene","seed","mode","divisor")]
    kind=hierarchy(scene,mode)
    refdir=dest.parent/"REF-1"
    with (dest/"frames.csv").open() as f:
        rows=list(csv.DictReader(f))
    pick=np.load(dest/"levels.npy")
    sha,m,p=states(scene,seed)
    require(sha==run["sha256"] and len(pick)==len(rows)==len(m)==900,"Frozen inputs")
    table,ends,z,sq=geometry(scene,kind)
    active=pick>=0
    ref=(active*table[:,0,1]).sum(axis=1).astype(int)
    idx=np.arange(len(table))
    actual=np.where(active,table[idx,pick,1],0)
    require((actual[active]>0).all(),"Absent snapshot")
    total=actual.sum(axis=1).astype(int)
    require((total<=ref//div).all(),"Over budget")
    require(all(int(r["triangles"])==t and int(r["ref"])==n and int(r["budget"])==n//div
                for r,t,n in zip(rows,total,ref)),"Draw ledger mismatch")
    if scene=="D1" or scene.startswith("step"):
        require(np.array_equal(np.load(refdir/"levels.npy")>=0,active),"Culling mismatch")
    ms=[float(r["ms"]) for r in rows]
    select=[float(r["select_ms"]) for r in rows]
    summary={k:run[k] for k in ("seed","mode","divisor","scene","frames","infeasible","rss_kib",
                                "max_used_mib","load_s","first_frame_s","pid","sha256")}
    summary.update(triangles=int(total.sum()),budget=int((ref//div).sum()),
                   select_p95_ms=percentile(select),p95_ms=percentile(ms),
                   p50_ms=float(np.median(ms)),p99_ms=float(np.percentile(ms,99)),
                   over_33ms=int((np.array(ms)>33.33).sum()))
    if ends is not None:
        summary.update(surface(pick,ends,z,sq))
    if scene=="D1" or scene.startswith("step"):
        paired(dest,scene,kind,pick,refdir,rows,summary)
    csv_write(dest/"metrics.csv",rows)
    tmp=dest/"metrics.tmp"
    tmp.write_text(json.dumps(summary,indent=2,allow_nan=False)+"\n")
    tmp.replace(dest/"metrics.json")
    print(scene,seed,mode,div,summary.get("p95_m"),flush=True)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("scene")
    parser.add_argument("--force",action="store_true")
    args=parser.parse_args()
    for path in sorted((RESULTS/args.scene).glob("*/*/run.json")):
        if path.parents[1].name not in {str(seed) for seed in SEEDS}:
            continue
        if "failed-" not in path.parent.name and (args.force or not (path.parent/"metrics.json").exists()):
            evaluate(path.parent)


if __name__=="__main__":
    main()
