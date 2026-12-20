"""Measure support and split held-out surface errors by horizon without re-running GL."""
import csv
import json
from collections import Counter
import numpy as np
from .review_data import PLAN, STORE, TABLES, OUT, CONFIG
from .metrics import csv_write, percentile
from .prepare import require
from .replay import digest, hierarchy
from .statistics import RESULTS, SEEDS
from .device import matches, evidence_device


def layer_stats(layer, idx, residual):
    groups = []
    for j in range(1, 5):
        keep = layer[idx] == j
        groups.append(dict(layer=j, n=int(keep.sum()), unique=len(np.unique(idx[keep])),
                           p95_m=percentile(residual[keep])))
    return groups


def layers():
    with (TABLES/"review.csv").open() as f:
        summary = {(r["scene"],int(r["seed"]),r["method"]):r for r in csv.DictReader(f)}
    rows = []
    gpu = json.loads((STORE/"gpu.json").read_text())
    require(gpu["config"]==digest(CONFIG) and matches(gpu["device"], evidence_device()),"Wrong collection")
    for scene in PLAN["scenes"]:
        d = STORE/scene
        with np.load(d/"probes.npz") as f:
            block,layer = f["block"],f["layer"]
            kinds = {hierarchy(scene,m) for m in PLAN["methods"]}
            tables = {k:f[k] for k in kinds}
        seen = np.zeros(len(block),bool)
        for seed in PLAN["seeds"]:
            with np.load(d/f"visibility-{seed}.npz") as f:
                frames = f["frames"]
                require(np.array_equal(frames,np.arange(PLAN["frame_start"],900,PLAN["frame_stride"])),"Frames")
                frame,idx = np.nonzero(np.unpackbits(f["visible"],axis=1,count=len(block)))
                seen[idx] = True
            with np.load(d/f"picks-{seed}.npz") as f:
                require(np.array_equal(frames,f["frames"]),"Frame drift")
                for m in PLAN["methods"]:
                    r = summary[scene,seed,m]
                    sel = f[m][frame,block[idx]]
                    require((sel>=0).all(),"Invisible block")
                    err = tables[hierarchy(scene,m)][idx,sel]
                    require(percentile(err)==float(r["visible_surface_p95_m"]),"Surface drift")
                    for g in layer_stats(layer,idx,err):
                        require(g["n"]==int(r[f'layer{g["layer"]}_n']),"Count drift")
                        rows.append(dict(scene=scene,seed=seed,method=m,**g))
        print(scene,"distinct probes per layer",np.bincount(layer[seen].astype(int))[1:])
    csv_write(TABLES/"review_layers.csv",rows)


def coverage():
    with np.load(OUT/"ref/eval.npz") as f:
        n = len(f["xyz"])
    count = np.zeros(n,int)
    rows = []
    for seed in SEEDS:
        d = RESULTS/"D1"/str(seed)/"REF-1"
        mask = np.unpackbits(np.load(d/"visible.npy"),axis=1,count=n)
        stats = json.loads((d/"metrics.json").read_text())
        distinct = mask.any(axis=0)
        require(distinct.sum()==stats["distinct_pairs"] and mask.sum()==stats["observations"],"Pair count")
        count += distinct
        rows.append(dict(seed=seed,unique=int(distinct.sum()),observations=int(mask.sum()),
                         median_per_frame=float(np.median(mask.sum(axis=1))),
                         frame450=int(mask[450].sum())))
    (TABLES/"coverage.json").write_text(json.dumps(dict(pairs=n,unique=int(np.count_nonzero(count)),
        seeds_per_pair=dict(sorted(Counter(count.tolist()).items())),trajectories=rows),indent=2)+"\n")


def ledger():
    paths = [CONFIG,*[TABLES/name for name in ("review.csv","review_layers.csv","coverage.json","spatial.csv")],
             *[CONFIG.parents[2]/"src/e3"/name for name in ("review.py","review_data.py","review_detail.py","spatial.py")],
             STORE/"gpu.json"]
    for s in PLAN["scenes"]:
        paths += [STORE/s/"manifest.json",STORE/s/"probes.npz"]
        paths.extend(STORE/s/f"{prefix}{seed}.npz" for seed in PLAN["seeds"]
                     for prefix in ("","visibility-","picks-"))
    root = CONFIG.parents[2]
    records = {str(p.relative_to(root) if p.is_relative_to(root) else p.relative_to(OUT.parent)):
               digest(p) for p in paths}
    (TABLES/"review_evidence.json").write_text(json.dumps(records,indent=2)+"\n")


if __name__=="__main__":
    coverage()
    layers()
    ledger()
