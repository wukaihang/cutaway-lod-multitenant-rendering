"""多级体代理生成：连续量用块均值/抽取，类别量用保持合法类别的块内众数。

禁止把类别字段按连续量插值。ProxySpec 记录代理体素到源半开区间的映射，
任何代理体素都可追溯回源数据块。空值（fill）不参与有效聚合；类别合法
仅表示不产生新类别，不等同于稀有薄层/少数类别已经保真。
"""
import math
from dataclasses import dataclass, field
from itertools import product
from typing import Dict, Iterable, Optional, Tuple

from .errors import DataSpecError, MissingDependencyError
from .fields import FieldKind, FieldSpec, validate_field_spec

try:
    import numpy as np
except ImportError:  # pragma: no cover - 仅当本机无 numpy
    np = None


@dataclass(frozen=True)
class ProxySpec:
    proxy_id: str
    source_asset_id: str
    field_name: str
    field_kind: FieldKind
    source_shape_zyx: Tuple[int, int, int]
    proxy_shape_zyx: Tuple[int, int, int]
    downsample_zyx: Tuple[int, int, int]
    aggregation: str
    origin_zyx: Tuple[int, int, int] = (0, 0, 0)
    fill_value: Optional[object] = None
    notes: str = ""

    def to_dict(self):
        return {
            "proxy_id": self.proxy_id,
            "source_asset_id": self.source_asset_id,
            "field_name": self.field_name,
            "field_kind": self.field_kind.value,
            "source_shape_zyx": list(self.source_shape_zyx),
            "proxy_shape_zyx": list(self.proxy_shape_zyx),
            "downsample_zyx": list(self.downsample_zyx),
            "aggregation": self.aggregation,
            "origin_zyx": list(self.origin_zyx),
            "fill_value": self.fill_value,
            "notes": self.notes,
        }

    def source_slab(self, proxy_index: Tuple[int, int, int]):
        """代理体素 -> 源半开区间（z,y,x），用于空间可追溯。"""
        slabs = []
        for i, n, f, o in zip(proxy_index, self.source_shape_zyx,
                              self.downsample_zyx, self.origin_zyx):
            lo = o + i * f
            hi = min(lo + f, o + n)
            slabs.append(slice(lo, hi))
        return tuple(slabs)


def _require_numpy():
    if np is None:
        raise MissingDependencyError("代理生成需要本机 numpy；禁止联网安装")


def plan_proxy(shape_zyx, factors_zyx, spec: FieldSpec,
               proxy_id: str, source_asset_id: str,
               origin_zyx=(0, 0, 0), notes: str = "") -> ProxySpec:
    validate_field_spec(spec)
    if len(shape_zyx) != 3 or len(factors_zyx) != 3:
        raise DataSpecError("shape_zyx 与 factors_zyx 必须各为 3 维")
    if any(int(f) < 1 for f in factors_zyx):
        raise DataSpecError("降采样因子必须 >=1")
    proxy_shape = tuple(int((n + int(f) - 1) // int(f))
                        for n, f in zip(shape_zyx, factors_zyx))
    if spec.kind == FieldKind.CATEGORICAL:
        aggregation = "mode_ignore_fill"
        fill = spec.fill_value
    elif spec.kind == FieldKind.CONTINUOUS:
        aggregation = "block_mean"
        fill = spec.fill_value
    else:
        raise DataSpecError("字段 %s 不能生成体代理 (kind=%s)" %
                            (spec.name, spec.kind.value))
    return ProxySpec(
        proxy_id=proxy_id, source_asset_id=source_asset_id,
        field_name=spec.name, field_kind=spec.kind,
        source_shape_zyx=tuple(int(n) for n in shape_zyx),
        proxy_shape_zyx=proxy_shape,
        downsample_zyx=tuple(int(f) for f in factors_zyx),
        aggregation=aggregation,
        origin_zyx=tuple(int(o) for o in origin_zyx),
        fill_value=fill,
        notes=notes,
    )


def _block_slices(shape_zyx, factors_zyx):
    axes = []
    for n, f in zip(shape_zyx, factors_zyx):
        axes.append([slice(i * f, min((i + 1) * f, n))
                     for i in range((n + f - 1) // f)])
    return product(*axes)


def _ndindex(shape):
    return product(*[range(int(n)) for n in shape])


def _shape_of(obj):
    if hasattr(obj, "shape"):
        try:
            return tuple(int(v) for v in obj.shape)
        except TypeError:
            pass
    if isinstance(obj, (list, tuple)):
        if len(obj) == 0:
            return (0,)
        shape = []
        cur = obj
        while isinstance(cur, (list, tuple)):
            shape.append(len(cur))
            if len(cur) == 0:
                break
            cur = cur[0]
        return tuple(shape)
    raise DataSpecError("不支持的数组类型: %s" % type(obj).__name__)


def _flatten(obj):
    if isinstance(obj, (list, tuple)):
        for item in obj:
            yield from _flatten(item)
    else:
        yield obj


def _values(obj):
    if np is not None and isinstance(obj, np.ndarray):
        return np.ma.asarray(obj).compressed().tolist()
    return list(_flatten(obj))


def _at(obj, idx):
    if np is not None and isinstance(obj, np.ndarray):
        return obj[idx]
    cur = obj
    for i in idx:
        cur = cur[i]
    return cur


def _block_values(obj, slices):
    if np is not None and isinstance(obj, np.ndarray):
        return _values(obj[slices])
    zs, ys, xs = slices
    out = []
    for z in range(zs.start, zs.stop):
        for y in range(ys.start, ys.stop):
            for x in range(xs.start, xs.stop):
                out.append(obj[z][y][x])
    return out


def _empty_nested(shape):
    if len(shape) == 1:
        return [0] * shape[0]
    return [_empty_nested(shape[1:]) for _ in range(shape[0])]


def _set_nested(obj, idx, value):
    cur = obj
    for i in idx[:-1]:
        cur = cur[i]
    cur[idx[-1]] = value


def _valid_values(values, fill_value):
    return [v for v in values if math.isfinite(v) and v != fill_value]


def _mode_values(values, fill_value):
    valid = _valid_values(values, fill_value)
    if not valid:
        if fill_value is None:
            raise DataSpecError("全空类别块缺少已登记的 fill")
        return fill_value
    counts = {}
    for value in valid:
        counts[value] = counts.get(value, 0) + 1
    # 并列时取最小的类别值，结果确定。
    return sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]


def _mean_values(values, fill_value):
    valid = _valid_values(values, fill_value)
    if not valid:
        return fill_value if fill_value is not None else float("nan")
    return sum(float(v) for v in valid) / len(valid)


def _mode(block, fill_value):
    valid = _valid_block(block, fill_value)
    if valid.size == 0:
        return _mode_values([], fill_value)
    values, counts = np.unique(valid, return_counts=True)
    # np.unique 已排序，argmax 取首个最大 => 类别值最小者决胜，结果确定。
    return values[int(np.argmax(counts))]


def _valid_block(block, fill_value):
    values = np.ma.asarray(block).compressed()
    keep = np.isfinite(values)
    if fill_value is not None:
        keep &= values != fill_value
    return values[keep]


def _mean(block, fill_value):
    valid = _valid_block(block, fill_value)
    if valid.size == 0:
        return fill_value if fill_value is not None else float("nan")
    return np.asarray(valid, dtype=np.float64).mean()


def _close(actual, expected):
    if isinstance(expected, float) and math.isnan(expected):
        return math.isnan(actual)
    return math.isclose(float(actual), float(expected), rel_tol=1e-5, abs_tol=1e-4)


def build_proxy(array, spec: ProxySpec):
    shape = _shape_of(array)
    if shape != tuple(spec.source_shape_zyx):
        raise DataSpecError("源数组形状 %r 与 ProxySpec %r 不符" %
                            (shape, spec.source_shape_zyx))
    categorical = spec.field_kind == FieldKind.CATEGORICAL
    if np is not None:
        arr = np.ma.asarray(array)
        dtype = arr.dtype if categorical else np.float32
        out = np.empty(tuple(spec.proxy_shape_zyx), dtype=dtype)
        for idx, sl in zip(np.ndindex(*spec.proxy_shape_zyx),
                           _block_slices(spec.source_shape_zyx, spec.downsample_zyx)):
            block = arr[sl]
            out[idx] = _mode(block, spec.fill_value) if categorical else _mean(block, spec.fill_value)
        return out
    out = _empty_nested(tuple(spec.proxy_shape_zyx))
    for idx, sl in zip(_ndindex(spec.proxy_shape_zyx),
                       _block_slices(spec.source_shape_zyx, spec.downsample_zyx)):
        values = _block_values(array, sl)
        value = _mode_values(values, spec.fill_value) if categorical \
            else _mean_values(values, spec.fill_value)
        _set_nested(out, idx, value)
    return out


def verify_proxy(array, proxy, spec: ProxySpec) -> Dict:
    src_shape = _shape_of(array)
    if src_shape != tuple(spec.source_shape_zyx):
        raise DataSpecError("源数组形状 %r 与 ProxySpec %r 不符" %
                            (src_shape, spec.source_shape_zyx))
    px_shape = _shape_of(proxy)
    result = {
        "shape_ok": px_shape == tuple(spec.proxy_shape_zyx),
        "kind": spec.field_kind.value,
        "aggregation": spec.aggregation,
    }
    if not result["shape_ok"]:
        raise DataSpecError("代理形状 %r 期望 %r" %
                            (px_shape, spec.proxy_shape_zyx))
    if np is not None and np.ma.is_masked(proxy):
        raise DataSpecError("代理输出含掩码，空块须写入约定的空值")
    if spec.field_kind == FieldKind.CATEGORICAL:
        src_vals = set(_valid_values(_values(array), spec.fill_value))
        px_vals = set(_values(proxy))
        allowed = set(src_vals)
        if spec.fill_value is not None:
            allowed.add(spec.fill_value)
        result["source_categories"] = sorted(src_vals)
        result["proxy_categories"] = sorted(px_vals)
        result["no_new_category"] = px_vals.issubset(allowed)
        if not result["no_new_category"]:
            raise DataSpecError("代理出现源中不存在的类别（疑似插值）: %r" %
                                sorted(px_vals - allowed))
        # 逐块核对剔除无效样本后的确定性众数。
        bad = []
        for idx, sl in zip(_ndindex(spec.proxy_shape_zyx),
                           _block_slices(spec.source_shape_zyx, spec.downsample_zyx)):
            block_vals = _block_values(array, sl)
            px_val = _at(proxy, idx)
            if px_val != _mode_values(block_vals, spec.fill_value):
                bad.append(idx)
        result["all_values_from_source_blocks"] = (len(bad) == 0)
        result["fill_excluded"] = True
        if bad:
            raise DataSpecError("类别代理与对应块的有效众数或全空规则不符: %r" % bad[:5])
    else:
        # 连续量逐块核对：fill 不得参与有效均值；全空块输出 fill。
        bad = []
        for idx, sl in zip(_ndindex(spec.proxy_shape_zyx),
                           _block_slices(spec.source_shape_zyx, spec.downsample_zyx)):
            block_vals = _block_values(array, sl)
            expected = _mean_values(block_vals, spec.fill_value)
            actual = _at(proxy, idx)
            if not _close(actual, expected):
                bad.append(idx)
        if bad:
            raise DataSpecError("连续代理均值未排除空值或与块均值不符: %r" % bad[:5])
        result["dtype"] = str(getattr(proxy, "dtype", "python-list"))
        result["continuous_mean_only"] = (spec.aggregation == "block_mean")
        result["fill_excluded"] = True
    return result


def category_report(source, proxy, spec: ProxySpec) -> Dict:
    if spec.field_kind != FieldKind.CATEGORICAL:
        raise DataSpecError("category_report 仅用于类别字段")
    src_counts = {}
    for value in _valid_values(_values(source), spec.fill_value):
        key = int(value)
        src_counts[key] = src_counts.get(key, 0) + 1
    px_counts = {}
    for value in _valid_values(_values(proxy), spec.fill_value):
        key = int(value)
        px_counts[key] = px_counts.get(key, 0) + 1
    return {
        "source_counts": dict(sorted(src_counts.items())),
        "proxy_counts": dict(sorted(px_counts.items())),
        "note": "少数类别保留率需在正式口径下按任务定义计算；此处仅提供计数，"
                "类别合法不等于稀有薄层已保真",
    }
