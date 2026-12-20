"""CPU handoff: verify paired development runs and generate shared session tasks."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from src.workload import trace, coverage, render_task


def summarize(path, scene, seed, mode, divisor):
    meta = json.loads((path/"run.json").read_text())
    if (meta["scene"], meta["seed"], meta["mode"], meta["divisor"]) != (scene,seed,mode,divisor):
        raise ValueError(f"Mismatched run {path}")
    with (path/"frames.csv").open() as f:
        rows = list(csv.DictReader(f))
    if len(rows) != 900 or meta["frames"] != 900:
        raise ValueError(f"Incomplete run {path}")
    groups = {}
    refs = []
    for i, r in enumerate(rows):
        ref, budget, submitted = (int(r[k]) for k in ("ref","budget","triangles"))
        if int(r["frame"]) != i or budget != ref//divisor or not 0 <= submitted <= budget:
            raise ValueError(f"Bad frame {i} in {path}")
        task = render_task(scene, seed, i, mode, divisor)
        refs.append(ref)
        g = groups.setdefault(task["action"], dict(triangles=[], failed=0))
        if int(r["infeasible"]):
            g["failed"] += 1
        else:
            g["triangles"].append(submitted)
    if sum(g["failed"] for g in groups.values()) != meta["infeasible"]:
        raise ValueError(f"Inconsistent feasibility {path}")
    for g in groups.values():
        values = g.pop("triangles")
        g["valid"] = len(values)
        g["median_triangles"] = float(np.median(values)) if values else None
    metrics = json.loads((path/"metrics.json").read_text())
    if any(metrics[k] != meta[k] for k in ("scene","seed","mode","divisor","sha256","frames","infeasible")):
        raise ValueError(f"Unpaired measurements {path}")
    if metrics["triangles"] != sum(int(r["triangles"]) for r in rows):
        raise ValueError(f"Submission mismatch {path}")
    keys = ("p95_m","wide_p95_m","surface_p95_m","rms_m","observations","coverage")
    return (meta["sha256"], refs), dict(actions=groups,quality={k:metrics.get(k) for k in keys})


def audit(root):
    results = {}
    for scene in ("D1","D2","D3","full"):
        for seed in range(3101,3111):
            directory = root/scene/str(seed)
            reference = None
            for mode in ("B32","B33","FCH_SSE","QEM_CAFE","FCH_CAFE","FLAT"):
                for d in (2,4,8):
                    name = f"{scene}/{seed}/{mode}-{d}"
                    p = directory/f"{mode}-{d}"
                    if not p.exists():
                        results[name] = None
                        continue
                    key, groups = summarize(p,scene,seed,mode,d)
                    if reference is not None and key != reference:
                        raise ValueError(f"Unpaired camera or REF totals {name}")
                    reference = key
                    results[name] = groups
    if not any(results.values()):
        raise ValueError("No development records found")
    return results


def contrasts(results):
    pairs = [("B32-4","FCH_SSE-4"), ("FCH_SSE-4","FCH_CAFE-4"),
             ("FCH_CAFE-4","FLAT-4"), ("QEM_CAFE-4","FCH_CAFE-4"),
             ("B32-4","B32-2"), ("B32-4","B32-8")]
    out = {}
    for base, candidate in pairs:
        for metric in ("p95_m","wide_p95_m","surface_p95_m","rms_m"):
            deltas = []
            for seed in range(3101,3111):
                a, b = [results.get(f"D1/{seed}/{name}") for name in (base,candidate)]
                if a and b and all(x["quality"][metric] is not None for x in (a,b)):
                    deltas.append(b["quality"][metric]-a["quality"][metric])
            out[f"{candidate} minus {base}/{metric}"] = dict(
                n=len(deltas), median_delta_m=float(np.median(deltas)) if deltas else None,
                improved=sum(x<0 for x in deltas))
    return out


def inventory(results):
    """Report each trajectory once. Empty cells stay missing."""
    rows = []
    groups = {}
    for key, record in results.items():
        scene, _, method = key.split("/")
        groups.setdefault((scene,method),[])
        if record:
            groups[scene,method].append(record)
    for (scene,method), records in sorted(groups.items()):
        row = dict(scene=scene,method=method,trajectories=len(records))
        for metric in ("p95_m","wide_p95_m","surface_p95_m","rms_m"):
            values = [r["quality"][metric] for r in records if r["quality"][metric] is not None]
            row[metric+"_n"] = len(values)
            row[metric] = float(np.median(values)) if values else None
        for action in ("orbit","zoom","sweep"):
            stats = [r["actions"][action] for r in records]
            values = [a["median_triangles"] for a in stats if a["valid"]]
            row[action+"_triangles"] = float(np.median(values)) if values else None
            row[action+"_failed"] = sum(a["failed"] for a in stats) if stats else None
        rows.append(row)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--formal", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=True)
    rows = trace(SimpleNamespace(scene="six",seed=3101,mode="B32",rate=120,seconds=10,sessions=6))
    data = "".join(json.dumps(r,sort_keys=True)+"\n" for r in rows).encode()
    report = dict(coverage=coverage(rows), requests=len(rows), sha256=hashlib.sha256(data).hexdigest())
    if args.formal:
        results = audit(args.formal)
        (args.output/"paired.json").write_text(json.dumps(contrasts(results),indent=2,allow_nan=False))
        entries = inventory(results)
        with (args.output/"inventory.csv").open("w",newline="") as out:
            writer = csv.DictWriter(out,fieldnames=entries[0].keys())
            writer.writeheader()
            writer.writerows(entries)
        report["available"] = sum(x is not None for x in results.values())
        report["missing"] = len(results)-report["available"]
        (args.output/"costs.json").write_text(json.dumps(results,indent=2,allow_nan=False))
    (args.output/"requests.jsonl").write_bytes(data)
    (args.output/"report.json").write_text(json.dumps(report,indent=2))
    print(json.dumps(report,indent=2))


if __name__ == "__main__":
    main()
