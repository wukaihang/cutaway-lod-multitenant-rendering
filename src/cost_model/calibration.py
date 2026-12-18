"""实测标定导入与查表（设计 §7.1、§8.4）。

只接受带来源标签的实测样本；每个样本必须给出 sample_id 与 source，禁止无来源数值。
min_samples 是预注册的标定检查门槛（初始每卡每态至少 12 个有效帧，见 §8.4），
它不是执行耗时，也不参与任何调度数值。
"""
import json
import math
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple

from .errors import CalibrationError, UncalibratedError
from .state import HState


@dataclass(frozen=True)
class CalibrationScope:
    """设备、裁剪（含版本）、当前冻结批次和数据性质共同隔离查表。"""
    device_id: str
    crop_id: str
    revision: str
    synthetic: bool = False

    def __post_init__(self):
        _labels(self.device_id, self.crop_id, self.revision)
        if type(self.synthetic) is not bool:
            raise CalibrationError("synthetic 必须为布尔值")


def _labels(*values):
    if any(not isinstance(v, str) or not v.strip() for v in values):
        raise CalibrationError("身份和来源必须为非空字符串")


def _scope(scope):
    if not isinstance(scope, CalibrationScope):
        raise UncalibratedError("缺少设备、裁剪或当前标定批次")
    return scope


def _append(entries, key, entry, completed, expired):
    _labels(key[0], entry.sample_id, entry.source)
    if completed is not True or expired is not False:
        raise CalibrationError("拒绝未完成或过期观测")
    bucket = entries.setdefault(key, [])
    if any(e.sample_id == entry.sample_id for e in bucket):
        raise CalibrationError("重复标定样本: " + entry.sample_id)
    bucket.append(entry)


def _metadata(sample):
    if not isinstance(sample, Mapping):
        raise CalibrationError("拒绝无身份的裸数值")
    return dict(sample_id=sample.get("sample_id"), source=sample.get("source"),
                note=sample.get("note", ""), completed=sample.get("completed"),
                expired=sample.get("expired"),
                scope=CalibrationScope(sample.get("device_id"), sample.get("crop_id"),
                                       sample.get("revision"), sample.get("synthetic")))


Key3 = Tuple[str, str, str, CalibrationScope]


def _as_state(value: Any) -> str:
    try:
        return HState(value).value
    except (ValueError, TypeError):
        raise CalibrationError("未知 H 状态: %r" % (value,))


def _as_phase(value: Any) -> str:
    from .state import CostPhase
    try:
        return CostPhase(value).value
    except (ValueError, TypeError):
        raise CalibrationError("未知代价阶段: %r" % (value,))


def _as_seconds(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise CalibrationError("%s 必须是数值秒: %r" % (label, value))
    v = float(value)
    if not math.isfinite(v) or v < 0.0:
        raise CalibrationError("%s 必须为非负有限秒: %r" % (label, value))
    return v


@dataclass(frozen=True)
class CalibrationEntry:
    """一条实测样本。value 为实测秒数，source/sample_id 给出可追溯来源。"""
    value: float
    sample_id: str
    source: str
    note: str = ""

    def to_dict(self) -> dict:
        return {"value": self.value, "sample_id": self.sample_id,
                "source": self.source, "note": self.note}


@dataclass
class CalibrationStore:
    """按 (gpu, 状态, 阶段) 保存实测样本；缺失或样本不足即拒绝预测。"""
    min_samples: int = 12
    _entries: Dict[Key3, List[CalibrationEntry]] = field(default_factory=dict)

    def __post_init__(self):
        if isinstance(self.min_samples, bool) or not isinstance(self.min_samples, int) \
                or self.min_samples < 1:
            raise CalibrationError("min_samples 必须为正整数: %r" % (self.min_samples,))

    @staticmethod
    def key(gpu_id: str, h_state: Any, phase: Any, scope=None) -> Key3:
        _labels(gpu_id)
        return (gpu_id, _as_state(h_state), _as_phase(phase), _scope(scope))

    def add(self, gpu_id: str, h_state: Any, phase: Any, value: float,
            sample_id: str, source: str, note: str = "", *, scope=None,
            completed=False, expired=None) -> None:
        entry = CalibrationEntry(_as_seconds(value, "value"), sample_id, source, note)
        _append(self._entries, self.key(gpu_id, h_state, phase, scope), entry,
                completed, expired)

    def import_mapping(self, data: Mapping[str, Any]) -> None:
        """只导入带完整来源与完成标记的样本，失败时不留下部分批次。"""
        staged = CalibrationStore(self.min_samples, {k: list(v) for k, v in self._entries.items()})
        if not isinstance(data, Mapping):
            raise CalibrationError("标定映射必须是字典")
        for gpu_id, by_state in data.items():
            if not isinstance(by_state, Mapping):
                raise CalibrationError("GPU %s 的标定必须是字典" % gpu_id)
            for state, by_phase in by_state.items():
                if not isinstance(by_phase, Mapping):
                    raise CalibrationError("%s/%s 的标定必须是字典" % (gpu_id, state))
                for phase, samples in by_phase.items():
                    if not isinstance(samples, Iterable) or isinstance(samples, (str, bytes)):
                        raise CalibrationError("%s/%s/%s 的样本必须是列表" %
                                               (gpu_id, state, phase))
                    for sample in samples:
                        meta = _metadata(sample)
                        staged.add(gpu_id, state, phase, sample.get("value"), **meta)
        self._entries = staged._entries

    def import_json(self, path: str) -> None:
        """仅读取本机标定 JSON 文件，不联网、不写文件。"""
        with open(path, "r", encoding="utf-8") as fh:
            self.import_mapping(json.load(fh))

    def entries(self, gpu_id: str, h_state: Any, phase: Any, scope=None) -> Tuple[CalibrationEntry, ...]:
        return tuple(self._entries.get(self.key(gpu_id, h_state, phase, scope), ()))

    def is_calibrated(self, gpu_id: str, h_state: Any, phase: Any, scope=None) -> bool:
        return len(self.entries(gpu_id, h_state, phase, scope)) >= self.min_samples

    def require(self, gpu_id: str, h_state: Any, phase: Any, scope=None) -> Tuple[CalibrationEntry, ...]:
        key = self.key(gpu_id, h_state, phase, scope)
        items = self._entries.get(key, ())
        if len(items) < self.min_samples:
            raise UncalibratedError(
                "未标定：gpu=%s state=%s phase=%s 仅 %d 个有效样本，需 >=%d；拒绝预测" %
                (key[0], key[1], key[2], len(items), self.min_samples))
        return tuple(items)

    def mean(self, gpu_id: str, h_state: Any, phase: Any, scope=None) -> float:
        items = self.require(gpu_id, h_state, phase, scope)
        return sum(e.value for e in items) / len(items)

    def summary(self) -> Dict[str, Any]:
        rows = []
        for (gpu, state, phase, scope), items in self._entries.items():
            rows.append({
                **vars(scope), "gpu_id": gpu, "h_state": state, "phase": phase,
                "n": len(items), "calibrated": len(items) >= self.min_samples,
                "sources": sorted({e.source for e in items}),
            })
        return {"min_samples": self.min_samples, "rows": rows}


@dataclass(frozen=True)
class ReloadEntry:
    """一条实测重载样本：reload_seconds 与 reuse_probability 均来自历史观测。"""
    reload_seconds: float
    reuse_probability: float
    sample_id: str
    source: str
    note: str = ""

    def to_dict(self) -> dict:
        return {"reload_seconds": self.reload_seconds,
                "reuse_probability": self.reuse_probability,
                "sample_id": self.sample_id, "source": self.source, "note": self.note}


@dataclass
class ReloadStore:
    """被驱逐对象的后续重载代价标定（设计 §7.2 的 Ê_reload）。"""
    min_samples: int = 3
    _entries: Dict[Tuple[str, str, CalibrationScope], List[ReloadEntry]] = field(default_factory=dict)

    def __post_init__(self):
        if isinstance(self.min_samples, bool) or not isinstance(self.min_samples, int) \
                or self.min_samples < 1:
            raise CalibrationError("min_samples 必须为正整数")

    def add(self, gpu_id: str, asset_key: str, reload_seconds: float,
            reuse_probability: float, sample_id: str, source: str,
            note: str = "", *, scope=None, completed=False, expired=None) -> None:
        _labels(gpu_id, asset_key)
        p = _as_seconds(reuse_probability, "reuse_probability")
        if p > 1.0:
            raise CalibrationError("reuse_probability 必须在 [0,1]: %r" % reuse_probability)
        entry = ReloadEntry(_as_seconds(reload_seconds, "reload_seconds"), p,
                            sample_id, source, note)
        _append(self._entries, (gpu_id, asset_key, _scope(scope)), entry, completed, expired)

    def import_mapping(self, data: Mapping[str, Any]) -> None:
        staged = ReloadStore(self.min_samples, {k: list(v) for k, v in self._entries.items()})
        for gpu, assets in data.items():
            for asset, samples in assets.items():
                for sample in samples:
                    meta = _metadata(sample)
                    staged.add(gpu, asset, sample.get("reload_seconds"),
                               sample.get("reuse_probability"), **meta)
        self._entries = staged._entries

    def require(self, gpu_id: str, asset_key: str, scope=None) -> Tuple[ReloadEntry, ...]:
        items = self._entries.get((gpu_id, asset_key, _scope(scope)), ())
        if len(items) < self.min_samples:
            raise UncalibratedError(
                "未标定重载代价：gpu=%s asset=%s 仅 %d 样本，需 >=%d" %
                (gpu_id, asset_key, len(items), self.min_samples))
        return tuple(items)

    def expected(self, gpu_id: str, asset_key: str, scope=None) -> float:
        """Ê_reload = 实测复用概率均值 × 实测重载时间均值。"""
        items = self.require(gpu_id, asset_key, scope)
        t = sum(e.reload_seconds for e in items) / len(items)
        p = sum(e.reuse_probability for e in items) / len(items)
        return p * t

    def summary(self) -> Dict[str, Any]:
        rows = []
        for (gpu, asset, scope), items in self._entries.items():
            rows.append({**vars(scope), "gpu_id": gpu, "asset_key": asset, "n": len(items),
                         "calibrated": len(items) >= self.min_samples,
                         "sources": sorted({e.source for e in items})})
        return {"min_samples": self.min_samples, "rows": rows}


__all__ = ["CalibrationScope", "CalibrationEntry", "CalibrationStore", "ReloadEntry", "ReloadStore"]
