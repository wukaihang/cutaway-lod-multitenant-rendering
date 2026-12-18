"""驻留状态机与共驻可行性矩阵（设计 §4.2、§7.1、§7.2）。

按合法更新/驱逐后的 R' 分类 H0–H3；特征与显存均来自调用方实测/诊断输入，
本模块不生成显存数值、不读取未来请求、不假定耗时。
"""
from dataclasses import dataclass, field
from typing import Iterable, List, Optional, Sequence, Tuple

from src.cost_model import HState

from .errors import PoolError
from .resources import (GpuCapacity, ResourceKind, ResourceObject,
                        ResourceSet, Workspace, check_capacity)


@dataclass(frozen=True)
class ResourceRequirement:
    """任务对某个常驻资源的要求：key、类型、字节、版本、来源与已知访问序号。"""
    key: str
    kind: ResourceKind
    bytes: int
    version: str = ""
    source: str = ""
    last_used_seq: int = 0

    def as_object(self) -> ResourceObject:
        return ResourceObject(self.key, self.kind, self.bytes, self.version,
                              self.source, self.last_used_seq)


@dataclass(frozen=True)
class TaskResourceSpec:
    """任务的真实资源画像（来自 ENG-003 场景/数据规范与 E4-1 实测）。"""
    asset_key: str
    required: Tuple[ResourceRequirement, ...]
    workspace: Tuple[Workspace, ...] = ()
    reusable_asset_keys: Tuple[str, ...] = ()  # 历史上会被复用的对象，用于后续重载估计
    calibration_revision: str = ""

    def to_dict(self) -> dict:
        return {"asset_key": self.asset_key,
                "calibration_revision": self.calibration_revision,
                "required": [{"key": r.key, "kind": r.kind.value,
                              "bytes": r.bytes, "version": r.version,
                              "source": r.source} for r in self.required],
                "workspace": [w.to_dict() for w in self.workspace],
                "reusable_asset_keys": list(self.reusable_asset_keys)}


@dataclass
class ResidencyPlan:
    """合法更新/驱逐后的驻留规划 R'。"""
    gpu_id: str
    post_set: ResourceSet
    evicted_keys: Tuple[str, ...]
    added_keys: Tuple[str, ...]
    updated_keys: Tuple[str, ...]
    feasible: bool
    check: object
    h_state: HState
    reason: str

    def to_dict(self) -> dict:
        return {"gpu_id": self.gpu_id, "feasible": self.feasible,
                "evicted_keys": list(self.evicted_keys),
                "added_keys": list(self.added_keys),
                "updated_keys": list(self.updated_keys),
                "h_state": self.h_state.value, "reason": self.reason,
                "resident_bytes": self.post_set.bytes(),
                "check": self.check.to_dict()}


def plan_residency(current: ResourceSet, required: Sequence[ResourceRequirement],
                   workspace: Iterable[Workspace],
                   capacity: GpuCapacity, protected: Iterable[str] = ()) -> ResidencyPlan:
    """先在 R 上做合法更新/补齐，再按 LRU 驱逐非必需对象直到真实容量可行。"""
    post = current.copy()
    added: List[str] = []
    updated: List[str] = []
    pinned = set(protected)
    required_keys = {}
    blocked = False

    for req in required:
        identity = (req.kind, req.version, req.bytes)
        if required_keys.setdefault(req.key, identity) != identity:
            raise PoolError("同一任务对共享资源的要求冲突: " + req.key)
        obj = post.get(req.key)
        if obj is None:
            post.add(req.as_object())
            added.append(req.key)
        elif req.version and obj.version != req.version:
            blocked |= req.key in pinned
            post.add(req.as_object())
            updated.append(req.key)
        elif obj.kind != req.kind or obj.bytes != req.bytes:
            raise PoolError("驻留资源类型或大小冲突: " + req.key)

    work = tuple(workspace)
    evicted: List[str] = []

    def fits() -> bool:
        return check_capacity(capacity, post, work).feasible

    if not fits():
        # 仅驱逐已记录历史访问的对象，按 last_used_seq 升序（LRU），不含未来信息。
        candidates = sorted(
            (o for o in post.objects() if o.key not in required_keys and o.key not in pinned),
            key=lambda o: (o.last_used_seq, o.key))
        for obj in candidates:
            if fits():
                break
            post.discard(obj.key)
            evicted.append(obj.key)

    check = check_capacity(capacity, post, work)
    if blocked:
        state, reason = HState.H3, "在用资源不可替换"
    elif not check.feasible:
        state, reason = HState.H3, "合法驱逐后仍无法容纳，需替换或拒绝"
    elif evicted:
        state, reason = HState.H3, "合法驱逐后容量可行"
    elif not added and not updated:
        state, reason = HState.H0, "全部资源已驻留且为所需版本"
    elif any(r.kind == ResourceKind.VOLUME_FIELD and r.key in added for r in required):
        state, reason = HState.H2, "体数据未驻留，合法加载/上传后容量可行"
    else:
        state, reason = HState.H1, "体数据驻留，部分字段/绘制状态需更新"

    return ResidencyPlan(capacity.gpu_id, post, tuple(evicted), tuple(added),
                         tuple(updated), check.feasible and not blocked, check, state, reason)


def classify_state(current: ResourceSet, required: Sequence[ResourceRequirement],
                   workspace: Iterable[Workspace],
                   capacity: GpuCapacity) -> HState:
    """ convenience：仅返回 H 状态，内部仍走完整容量规划。"""
    return plan_residency(current, required, workspace, capacity).h_state


@dataclass(frozen=True)
class CoResidencyRow:
    """共驻可行性矩阵的一行：候选资源集合 + 单卡容量结论。"""
    gpu_id: str
    label: str
    h_state: HState
    feasible: bool
    resident_bytes: int
    workspace_bytes: int
    extra_peak_bytes: int
    evicted_keys: Tuple[str, ...]
    reason: str

    def to_dict(self) -> dict:
        return {"gpu_id": self.gpu_id, "label": self.label,
                "h_state": self.h_state.value, "feasible": self.feasible,
                "resident_bytes": self.resident_bytes,
                "workspace_bytes": self.workspace_bytes,
                "extra_peak_bytes": self.extra_peak_bytes,
                "evicted_keys": list(self.evicted_keys), "reason": self.reason}


def build_co_residency_matrix(items: Sequence[Tuple[str, TaskResourceSpec]],
                              initial: ResourceSet,
                              capacity: GpuCapacity) -> List[CoResidencyRow]:
    """对每个候选集合登记单卡驻留结论；共享对象只计一次，不产生耗时。"""
    rows: List[CoResidencyRow] = []
    for label, spec in items:
        plan = plan_residency(initial, spec.required, spec.workspace, capacity)
        rows.append(CoResidencyRow(
            capacity.gpu_id, label, plan.h_state, plan.feasible,
            plan.post_set.bytes(), plan.check.workspace_bytes,
            plan.post_set.bytes() + plan.check.workspace_bytes,
            plan.evicted_keys, plan.reason))
    return rows


__all__ = ["ResourceRequirement", "TaskResourceSpec", "ResidencyPlan",
           "plan_residency", "classify_state", "CoResidencyRow",
           "build_co_residency_matrix"]
