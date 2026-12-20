"""Recompute costs and pooled errors independently from the per-block replay."""
import csv
import json

import numpy as np

from .gdb import OUT
from .prepare import EXPECTED, require


def audit(folder):
    run = json.loads((folder/"run.json").read_text())
    with (folder/"frames.csv").open() as f:
        rows = list(csv.DictReader(f))
    with np.load(folder/"replay.npz") as f:
        masks, levels = f["visible"], f["levels"]
    n = len(masks)
    require(len(rows) == len(levels) == n*len(run["summary"]), "Incomplete frame table")
    methods = run["methods"]
    table, probes = {}, {}
    for kind in set(methods.values()):
        costs = []
        for name in EXPECTED:
            with np.load(OUT/kind/f"{name}.npz") as f:
                costs.append(f["table"][:,:,1].astype(int))
        table[kind] = np.concatenate(costs)
        with np.load(OUT/kind/"eval_error.npz") as f:
            probes[kind] = f["blocks"], f["error"]
    selected = levels.reshape(n, -1, levels.shape[-1])
    require(((selected>=0) == (selected[:,0:1]>=0)).all(), "Inconsistent culling")
    report = {"frames": n, "zero_visible": int((~masks.any(axis=1)).sum()),
              "observations": int(masks.sum()), "unique_pairs": int(masks.any(axis=0).sum()),
              "methods": {}}
    for i, (name, summary) in enumerate(run["summary"].items()):
        mode, div = run["jobs"][name] if "jobs" in run else (name, 1 if name=="REF" else 4)
        kind = methods[mode]
        method_rows = rows[i::selected.shape[1]]
        choices = selected[:, i].astype(int)
        cost = table[kind]
        active = choices>=0
        counts = cost[np.arange(len(cost)), choices]
        require((counts[active]>0).all(), "Unavailable level")
        actual = np.where(active, counts, 0).sum(axis=1)
        budget = (active*cost[:,0]).sum(axis=1)//div
        require((actual<=budget).all(), "Over budget")
        block, err = probes[kind]
        all_errors = []
        for j, r in enumerate(method_rows):
            require(r["method"] == name and int(r["frame"]) == j, "Row alignment")
            require(int(r["triangles"]) == actual[j] and int(r["budget"]) == budget[j], "Cost mismatch")
            ids = np.flatnonzero(masks[j])
            require(len(ids)==int(r["visible"]), "Visible count mismatch")
            if len(ids):
                left, right = block[ids].T
                diff = abs(err[ids,0,choices[j,left]] - err[ids,1,choices[j,right]])
                require(np.isfinite(diff).all(), "Invalid errors")
                all_errors.append(diff)
            else:
                require(not r["p95_m"], "Empty frame has a score")
        p95 = float(np.percentile(np.concatenate(all_errors),95)) if all_errors else None
        require(p95==summary["p95_m"] and actual.sum()==summary["triangles"], "Summary mismatch")
        report["methods"][name] = dict(p95_m=p95, total=int(actual.sum()),
            used_fraction=float(actual.sum()/budget.sum()) if budget.sum() else None,
            p95_ms=float(np.percentile([float(r["ms"]) for r in method_rows],95)))
    (folder/"audit.json").write_text(json.dumps(report,indent=2)+"\n")
    print(folder, n, report["observations"], report["unique_pairs"], report["zero_visible"])


if __name__ == "__main__":
    for directory in ("pilot-full", "calibration"):
        audit(OUT/directory)
