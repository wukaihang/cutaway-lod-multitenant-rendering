"""CPU diagnosis of moving sections. Requires only NumPy and exported probes."""
import argparse
import json
from pathlib import Path

import numpy as np


def min_cost(count, allowed):
    cost = np.where((count > 0) & allowed, count, np.inf)
    pick = cost.argmin(axis=-1)
    chosen = np.take_along_axis(cost, pick[..., None], axis=-1)[..., 0]
    if not np.isfinite(chosen).all():
        raise ValueError("No feasible level, check REF")
    return chosen, pick


def analyze(data, limit, background, tolerances):
    seeds, frames = data["seeds"][:limit], data["frames"]
    n, k = len(seeds), len(frames)
    count, surface, bounds = data["count"], data["surface"], data["bounds"]
    planes, levels = data["planes"][:n], data["levels"][:n]
    half = (bounds[:, 3:6] - bounds[:, :3]) / 2
    center = bounds[:, :3] + half
    full = count[:, 0]
    coarse, _ = min_cost(count, True)
    excess = {d: 0 for d in (8, 4, 2)}
    churn = []
    for p, selected in zip(planes, levels):
        active = selected >= 0
        cut = active & (abs(p[:, :3] @ center.T + p[:, 3:]) <= abs(p[:, :3]) @ half.T)
        cost = active @ coarse + cut @ (full - coarse)
        total = active @ full.astype(float)
        for d in excess:
            excess[d] += int(np.sum(d * cost > total))
        churn.extend(np.count_nonzero(cut[1:] != cut[:-1], axis=1).tolist())

    # Each row of height has one station on one layer, at all QEM levels.
    index = data["frame"]
    keep = index < n*k
    f, b, height = index[keep], data["block"][keep], data["height"][keep]
    selected = levels[:, frames-600].reshape(n*k, len(count))
    pick = selected[f, b]
    error = abs(height - height[:, :1])
    residual = error[np.arange(len(f)), pick]
    if (pick < 0).any() or not np.isfinite(residual).all() or len(np.unique(f)) != n*k:
        raise ValueError("Incomplete B32 samples")
    p95 = [float(np.percentile(residual[f//k == i], 95)) for i in range(n)]

    # Both rules get the very same sampled blocks and background constraint.
    # The second uses measurements from the evaluation points, never an online policy.
    row, inverse = np.unique(f*len(count)+b, return_inverse=True)
    t, block = np.divmod(row, len(count))
    worst = np.zeros((len(row), count.shape[1]))
    np.maximum.at(worst, inverse, np.where(np.isfinite(error), error, np.inf))
    bg = surface <= background
    base, _ = min_cost(count, bg)
    other = (selected >= 0) @ base - np.bincount(t, weights=base[block], minlength=n*k)
    results = []
    for tol in tolerances:
        whole, level = min_cost(count[block], bg[block] & (surface[block] <= tol))
        ideal, _ = min_cost(count[block], bg[block] & (worst <= tol))
        missed = worst[np.arange(len(row)), level] > tol
        def totals(cost):
            per_frame = other + np.bincount(t, weights=cost, minlength=n*k)
            return per_frame.reshape(n, k).sum(axis=1)
        a, z = totals(whole), totals(ideal)
        results.append(dict(tolerance_m=tol, whole_failed_blocks=int(missed.sum()),
                            whole_triangles=int(a.sum()), oracle_triangles=int(z.sum()),
                            median_gap_pct=round(float(np.median(100*(a-z)/a)), 4)))
    return dict(scene=str(data["scene"]), seeds=seeds.tolist(), stations=len(f),
                b32_p95_m=p95, b32_median_p95_m=float(np.median(p95)),
                sweep_frames=n*levels.shape[1], cut_ref_over_budget=excess,
                median_changed_cut_blocks=float(np.median(churn)),
                sampled_frames=n*k, sampled_blocks=len(row), background_m=background,
                diagnostics=results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--limit", type=int, choices=range(1, 11), default=10)
    parser.add_argument("--background", type=float, default=1.0, help="Grid residual cap in m")
    parser.add_argument("--tolerances", type=float, nargs="+", default=[0.01, 0.1, 0.5])
    args = parser.parse_args()
    if not all(np.isfinite(x) and x >= 0 for x in [args.background, *args.tolerances]):
        parser.error("Expected finite nonnegative thresholds")
    with np.load(args.input, allow_pickle=False) as data:
        print(json.dumps(analyze(data, args.limit, args.background, args.tolerances),
                         indent=2, allow_nan=False))
