"""DELEGATE-ENG-008 统计基元：分位数、配对差、独立运行块 bootstrap、公平指数、截尾恢复。

仅依赖 Python 标准库；所有数值都由调用方输入推导，本模块不生成、不填补任何性能数据。
零分母一律返回 None（登记为未定义），不写 0，不静默吞掉。
"""
import math
import random


def percentile(values, p):
    """线性插值分位数；空输入返回 None。"""
    xs = sorted(float(v) for v in values if v is not None)
    if not xs:
        return None
    if p <= 0.0:
        return xs[0]
    if p >= 1.0:
        return xs[-1]
    pos = (len(xs) - 1) * float(p)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return xs[lo]
    return xs[lo] + (xs[hi] - xs[lo]) * (pos - lo)


def quantile_table(values, quantile_spec):
    """按预注册分位数规格生成 estimable / descriptive_only / undefined 判定。"""
    usable = [v for v in values if v is not None]
    n = len(usable)
    table = {}
    for name, cfg in quantile_spec.items():
        p = float(cfg["p"])
        min_n = int(cfg.get("min_samples", 1))
        value = percentile(usable, p)
        if value is None:
            status = "undefined"
        elif n >= min_n:
            status = "estimable"
        else:
            status = "descriptive_only"
        table[name] = {
            "p": p, "value": value, "n": n,
            "min_samples": min_n, "status": status,
        }
    return table


def paired_diffs(pairs):
    """pairs: [(treatment_value, baseline_value), ...]；返回 treatment - baseline。"""
    result = []
    for t, b in pairs:
        if t is None or b is None:
            continue
        result.append(float(t) - float(b))
    return result


def aggregate(values, method="mean"):
    usable = [float(v) for v in values if v is not None]
    if not usable:
        return None
    if method == "median":
        return percentile(usable, 0.5)
    return sum(usable) / len(usable)


def block_bootstrap_ci(diffs, n_boot=2000, alpha=0.05, seed=0, method="mean"):
    """对独立运行块重采样，绝不重采样运行内连续帧。"""
    if not diffs:
        return None
    rng = random.Random(seed)
    n = len(diffs)
    point = aggregate(diffs, method)
    boots = []
    for _ in range(int(n_boot)):
        sample = [diffs[rng.randrange(n)] for _ in range(n)]
        val = aggregate(sample, method)
        if val is not None:
            boots.append(val)
    lo = percentile(boots, float(alpha) / 2.0)
    hi = percentile(boots, 1.0 - float(alpha) / 2.0)
    return {
        "point": point, "ci_low": lo, "ci_high": hi,
        "alpha": float(alpha), "n_blocks": n,
        "n_boot": int(n_boot), "aggregation": method,
    }


def safe_ratio(numerator, denominator):
    """零分母返回 None；登记责任在调用方。"""
    if denominator is None or float(denominator) == 0.0:
        return None
    return float(numerator) / float(denominator)


def jain_index(values):
    """x_i 的 Jain 公平指数；全零或未定义时返回 None。"""
    xs = [float(v) for v in values if v is not None]
    if not xs:
        return None
    s = sum(xs)
    sq = sum(x * x for x in xs)
    if sq == 0.0:
        return None
    return (s * s) / (len(xs) * sq)


def recovery_stats(points, window_end, miss_states):
    """points: [(time, state), ...]。返回最长连续失约与右截尾恢复判定。"""
    seq = sorted((float(t), s) for t, s in points if t is not None)
    misses = set(miss_states)
    longest = 0
    longest_start = None
    cur = 0
    cur_start = None
    recovery_at = None
    recovery_duration = None
    for t, state in seq:
        if state in misses:
            if cur == 0:
                cur_start = t
            cur += 1
            if cur > longest:
                longest = cur
                longest_start = cur_start
                recovery_at = None
                recovery_duration = None
        else:
            if cur > 0 and cur == longest and recovery_at is None:
                recovery_at = t
                recovery_duration = t - cur_start
            cur = 0
            cur_start = None
    return {
        "longest_miss_streak": longest,
        "streak_start": longest_start,
        "recovery_at": recovery_at,
        "recovery_duration": recovery_duration,
        "censored": cur > 0,  # 窗口结束仍处于失约段：按右截尾记录
        "window_end": window_end,
        "n_points": len(seq),
    }
