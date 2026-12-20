"""Replay the CPU section selector on development traces. Requires only NumPy."""
import argparse
import hashlib
import json
from pathlib import Path
from time import perf_counter_ns

import numpy as np

from src.e3.section import SectionIndex, load_index


def cost(count, levels):
    active = np.flatnonzero(levels >= 0)
    chosen = count[active, levels[active]]
    if np.any(chosen <= 0):
        raise ValueError("Selected an absent level")
    return int(chosen.sum()), int(count[active, 0].sum())


def measure(method, planes, masks):
    choices = np.empty(masks.shape, dtype=np.int8)
    elapsed = np.empty(len(planes))
    for i, (plane, mask) in enumerate(zip(planes, masks, strict=True)):
        start = perf_counter_ns()
        choices[i] = method(plane, mask)
        elapsed[i] = (perf_counter_ns()-start)/1e6
    return choices, dict(select_p95_ms=float(np.percentile(elapsed, 95)),
                         select_mean_ms=float(elapsed.mean()), first_ms=float(elapsed[0]))


def over_budget(submitted, reference):
    return {str(d): int(np.count_nonzero(d*submitted > reference)) for d in (8, 4, 2)}


def station_errors(levels, z):
    error = abs(z[np.arange(len(z)), levels] - z[:, 0])
    if (levels < 0).any() or not np.isfinite(error).all():
        raise ValueError("Missing predicted height at REF station")
    return error


def metrics(count, choices, samples, tolerance):
    totals, ref = np.array([cost(count, row) for row in choices]).T
    f, b, z = samples
    error = station_errors(choices[f, b], z)
    over = error > tolerance
    changes = (choices[:-1] != choices[1:]) & (choices[:-1] >= 0) & (choices[1:] >= 0)
    return dict(triangles=int(totals.sum()), over_budget=over_budget(totals, ref),
                switches=int(changes.sum()), stations=len(z), over_stations=int(over.sum()),
                over_frames=int(np.unique(f[over]).size), p95_m=float(np.percentile(error, 95)),
                max_m=float(error.max()))


def fixed_budget(index, planes, masks, frames, samples, background, tolerance):
    f, b, z = samples
    report = {}
    for divisor in (8, 4, 2):
        infeasible, errors, predicted = [], [], []
        for t in frames:
            result = index.budgeted(planes[t], masks[t], background, divisor)
            if result is None:
                infeasible.append(int(t)+600)
                continue
            eps, pick, total = result
            actual, ref = cost(index.count, pick)
            if actual != total or actual*divisor > ref:
                raise ValueError("Budget solver cost mismatch")
            hit = f == t
            errors.append(station_errors(pick[b[hit]], z[hit]))
            predicted.append(eps)
        error = np.concatenate(errors) if errors else np.empty(0)
        report[str(divisor)] = dict(infeasible_frames=infeasible, stations=len(error),
                                    max_predicted_m=max(predicted, default=None),
                                    p95_m=float(np.percentile(error, 95)) if len(error) else None,
                                    over_stations=int(np.count_nonzero(error > tolerance)))
    return report


def replay(data, index, background, tolerance, *, budgets=False):
    seeds, frames = data["seeds"], data["frames"] - 600
    planes, historical = data["planes"], data["levels"]
    n, steps, blocks = historical.shape
    if (not n or len(seeds) != n or len(set(seeds)) != n or not np.isin(seeds, range(3101,3111)).all()
            or planes.shape != (n, steps, 4) or not len(frames) or np.any(np.diff(frames) <= 0)
            or frames[0] < 0 or frames[-1] >= steps):
        raise ValueError("Expected development sweep starting at frame 600")
    frame, block, height = data["frame"], data["block"], data["height"]
    if (not np.array_equal(np.unique(frame), np.arange(n*len(frames)))
            or np.any((block < 0) | (block >= blocks)) or len(block) != len(frame)
            or height.shape != (len(block), data["count"].shape[1])):
        raise ValueError("Incomplete station data")

    local = index is not None
    if not local:
        index = SectionIndex.from_blocks(data["count"], data["surface"], data["bounds"])
    start = perf_counter_ns()
    selector = index.selector(background, tolerance)
    setup = (perf_counter_ns()-start)/1e6
    base = index.whole() if local else index
    whole = base.selector(background, tolerance) if local else None
    traces = []
    for i, seed in enumerate(seeds):
        masks = historical[i] >= 0
        full, timing = measure(selector.full, planes[i], masks)
        sweep = selector.sweep()
        inc, inc_timing = measure(sweep.step, planes[i], masks)
        mismatch = np.argwhere(full != inc)
        if mismatch.size:
            t, b = mismatch[0]
            raise ValueError(f"Incremental mismatch at seed {seed}, frame {600+t}, block {b}")
        if local:
            baseline, whole_timing = measure(whole.full, planes[i], masks)

        # The selection phase never receives sampled block IDs or heights.
        keep = frame // len(frames) == i
        samples = frames[frame[keep] % len(frames)], block[keep], height[keep]
        def score(choices):
            return metrics(index.count, choices, samples, tolerance)
        floor = masks @ selector.costs.min(axis=1)
        ref = masks @ index.count[:, 0].astype(float)
        row = dict(seed=int(seed), verified_frames=steps, rebuilds=sweep.rebuilds,
                   background_over_budget=over_budget(floor, ref),
                   b32=score(historical[i]), full=timing, incremental=score(inc) | inc_timing)
        if local:
            row["whole"] = score(baseline) | whole_timing
            row["saved_pct"] = 100*(1-row["incremental"]["triangles"]/row["whole"]["triangles"])
        if budgets:
            policies = {"whole": base}
            if local:
                policies["subregions"] = index
            row["fixed_budget"] = {
                name: fixed_budget(policy, planes[i], masks, frames, samples, background, tolerance)
                for name, policy in policies.items()}
        traces.append(row)
    result = dict(scene=str(data["scene"]), scope="subregions" if local else "whole_block_only",
                  background_m=background, tolerance_m=tolerance, tiles=len(index.owner),
                  sampled_frames_per_trace=len(frames), verified_frames=n*steps,
                  selector_setup_ms=setup, traces=traces)
    if local:
        result["median_saved_pct"] = float(np.median([r["saved_pct"] for r in traces]))
    return result


def digest(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--index", type=Path, help="Omit for whole-block replay only")
    parser.add_argument("--background", type=float, default=1.)
    parser.add_argument("--tolerance", type=float, default=.1)
    parser.add_argument("--budgets", action="store_true", help="Solve reverse problem on sampled frames")
    args = parser.parse_args()
    with np.load(args.input, allow_pickle=False) as archive:
        data = dict(archive)
    index = load_index(args.index, data) if args.index else None
    result = replay(data, index, args.background, args.tolerance, budgets=args.budgets)
    result["pilot_sha256"] = digest(args.input)
    if args.index:
        result["index_sha256"] = digest(args.index)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
