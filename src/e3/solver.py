"""One local level per independent block. Minimize the maximum proxy error."""
from bisect import bisect_left
from itertools import product, combinations_with_replacement
from math import inf


def choose(groups, budget):
    """Groups contain (error, triangle count) pairs, excluding absent levels."""
    if not groups:
        return (0., [], 0) if budget >= 0 else None
    values = sorted({q for group in groups for q, _ in group})

    def selection(eps):
        ids = []
        total = 0
        for group in groups:
            best = None
            for index, (q, cost) in enumerate(group):
                if q <= eps and (best is None or (cost, q, index) < best):
                    best = (cost, q, index)
            if best is None:
                return None
            total += best[0]
            if total > budget:
                return None
            ids.append(best[2])
        return eps, ids, total

    i = bisect_left(values, True, key=lambda e: selection(e) is not None)
    return selection(values[i]) if i < len(values) else None


def exhaustive():
    groups = list(combinations_with_replacement(product(range(3), (1, 2, 3)), 2))
    n = 0
    for case in combinations_with_replacement(groups, 3):
        brute = [(max(e for e, _ in combo), sum(c for _, c in combo))
                 for combo in product(*case)]
        for budget in range(2, 10):
            exact = min((e for e, cost in brute if cost <= budget), default=inf)
            result = choose(case, budget)
            if result is None:
                if exact != inf:
                    raise AssertionError((case, budget, result))
            else:
                e, levels, total = result
                picks = [g[k] for g, k in zip(case, levels, strict=True)]
                if not (e == exact == max(q for q, _ in picks)
                        and total == sum(c for _, c in picks) <= budget):
                    raise AssertionError((case, budget, result))
            n += 1
    return n


if __name__ == "__main__":
    print(exhaustive())
