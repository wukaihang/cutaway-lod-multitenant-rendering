"""Run from the checkout root with NumPy. Original inputs and results stay read-only."""
import json
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.section_pilot import analyze, min_cost


def check(scene):
    with np.load(f'data/mac-pilot/{scene}.npz', allow_pickle=False) as archive:
        data = dict(archive)
    results = {}
    for suffix, bg in [('', 1.), ('-bg-0.5', .5), ('-bg-1', 1.), ('-bg-2', 2.)]:
        file = Path(f'results/mac-pilot/{scene}{suffix}.json')
        row = analyze(data, 10, bg, [.01, .1, .5])
        if json.loads(json.dumps(row)) != json.loads(file.read_text()):
            raise ValueError(f'Cannot reproduce {file}')
        results[bg] = row

    count, surface, levels = data['count'], data['surface'], data['levels']
    n, k = len(data['seeds']), len(data['frames'])
    picks = levels[:, data['frames'] - 600].reshape(n*k, -1)
    f, b, z = data['frame'], data['block'], data['height']
    errors = abs(z - z[:, :1])
    residual = errors[np.arange(len(b)), picks[f, b]]
    ids, group = np.unique(f*len(count)+b, return_inverse=True)
    t, blocks = np.divmod(ids, len(count))
    worst = np.zeros((len(ids), count.shape[1]))
    np.maximum.at(worst, group, np.where(np.isfinite(errors), errors, np.inf))
    bounds = data['bounds']
    centers = (bounds[:, :3] + bounds[:, 3:6]) / 2
    half = centers - bounds[:, :3]
    churn = []
    for p, seq in zip(data['planes'], levels):
        cut = (seq >= 0) & (abs(p[:, :3] @ centers.T + p[:, 3:]) <= abs(p[:, :3]) @ half.T)
        churn.extend((cut[1:] != cut[:-1]).any(axis=1).tolist())

    def sums(x):
        return x.reshape(n,k).sum(axis=1)

    def by_frame(cost):
        return np.bincount(t, weights=cost, minlength=n*k)

    def excess(cost, reference):
        return {str(d): int(np.sum(d*cost > reference)) for d in (8,4,2)}

    def mid(x):
        return round(float(np.median(x)), 4)

    full = (picks >= 0) @ count[:, 0].astype(float)
    active = (levels >= 0).reshape(-1,len(count))
    all_full = active @ count[:, 0].astype(float)
    tol = .1
    out = dict(b32_p95_over_01m=sum(x > tol for x in results[1]['b32_p95_m']),
               b32_stations_over_01m=int(np.count_nonzero(residual > tol)),
               b32_frames_over_01m=int(np.unique(f[residual > tol]).size),
               station_count=len(f), sampled_frames=n*k, transitions=len(churn),
               same_cut_set=len(churn)-sum(churn), sweep_frames=len(active), background={})
    for bg, row in results.items():
        valid = surface <= bg
        base, _ = min_cost(count, valid)
        floor = (picks >= 0) @ base
        other = floor - by_frame(base[blocks])
        whole = other + by_frame(min_cost(count[blocks], valid[blocks] & (surface[blocks] <= tol))[0])
        ideal = other + by_frame(min_cost(count[blocks], valid[blocks] & (worst <= tol))[0])
        gap = 100*(1-sums(ideal)/sums(whole))
        ref = row['diagnostics'][1]
        if (whole.sum(), ideal.sum(), mid(gap)) != (ref['whole_triangles'], ref['oracle_triangles'], ref['median_gap_pct']):
            raise ValueError('Cost mismatch')
        floor_all = active @ base
        violations = (4*floor_all > all_full).reshape(n, -1).sum(axis=1)
        out['background'][bg] = dict(
            unsampled_share_of_whole_pct=mid(100*sums(other)/sums(whole)),
            bg_only_share_of_whole_pct=mid(100*sums(floor)/sums(whole)),
            bg_only_share_of_ref_pct=mid(100*sums(floor)/sums(full)),
            whole_share_of_ref_pct=mid(100*sums(whole)/sums(full)),
            oracle_share_of_ref_pct=mid(100*sums(ideal)/sums(full)),
            bg_only_over_budget_all_frames=excess(floor_all, all_full),
            bg_only_over_quarter_by_seed=dict(zip(map(str,data['seeds']),violations.tolist())),
            oracle_over_quarter_by_seed=dict(zip(map(str,data['seeds']),sums(4*ideal > full).tolist())),
            whole_over_quarter_by_seed=dict(zip(map(str,data['seeds']),sums(4*whole > full).tolist())),
            whole_over_budget_sampled=excess(whole, full),
            oracle_over_budget_sampled=excess(ideal, full),
            gap_at_01m_by_seed_pct=dict(zip(map(str,data['seeds']),gap.round(4).tolist())),
            gap_at_01m_median_pct=mid(gap),
            failed_blocks_by_tolerance={d['tolerance_m']:d['whole_failed_blocks'] for d in row['diagnostics']},
            gap_by_tolerance_pct={d['tolerance_m']:d['median_gap_pct'] for d in row['diagnostics']})
    return out


if __name__ == '__main__':
    print(json.dumps({s:check(s) for s in ('D1','D2','D3')}, indent=2, allow_nan=False))
