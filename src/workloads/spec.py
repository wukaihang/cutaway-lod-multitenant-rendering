"""W1–W6 工作负载规范（顶层设计 §7.4 / DELEGATE-ENG-007）。

硬约束：
- 只定义外部输入（租户、任务类、逻辑到达序号、相对压力档、种子），不含任何实测耗时、
  显存数值或实验数值；
- 任务类绑定按本次任务书覆盖 ENG-003 的预留项：T2 固定 D4，T5 为多对象/多视图组合；
- D7 仅允许原裁剪，扩展裁剪按 DEC-001 / §4.2 冻结禁用；
- 所有绝对时间尺度与容量必须来自 E4-1 标定，本模块只给出待标定来源标记。
"""
from dataclasses import dataclass, field
from typing import Dict, Mapping, Optional, Sequence, Tuple

# ---------------------------------------------------------------------------
# 任务类 → 场景绑定（本次任务书要求，覆盖 configs/scenes/identifiers.json 的预留项）
# ---------------------------------------------------------------------------

D7_EXTENSION_DISABLED = True
D7_EXTENSION_DISABLE_REASON = (
    "DEC-001 / 顶层设计 §4.2：扩展裁剪 poseidon-near-z1501-y2048-x2048-v1 "
    "仅 3071/3072 分块，缺 12-22-0.blosc，且无 manifest.json、无 amplitude.npy、"
    "无成品哈希；T4 与 E3-5 的扩展压力条件冻结。本工作负载只绑定 D7 原裁剪。"
)


@dataclass(frozen=True)
class TaskBinding:
    """任务类到真实测区/视图布局的绑定。均为编号与结构参数，不含性能数值。"""
    code: str
    assets: Tuple[str, ...]
    layout: str
    view_set: Tuple[str, ...]
    field: str
    data_version: str
    note: str = ""

    def to_dict(self) -> dict:
        return {"code": self.code, "assets": list(self.assets),
                "layout": self.layout, "view_set": list(self.view_set),
                "field": self.field, "data_version": self.data_version,
                "note": self.note}


TASK_BINDINGS: Dict[str, TaskBinding] = {
    "T1": TaskBinding("T1", ("D5",), "L0", ("main",), "vp", "v1",
                      "小型双字段任务；zone_id 为类别量，不按连续量插值"),
    "T2": TaskBinding("T2", ("D4",), "L0", ("main",), "amplitude", "v1",
                      "本次任务书固定为 D4（中型、有标签、冷热驻留冲突）"),
    "T3": TaskBinding("T3", ("D6",), "L0", ("main",), "geology_class", "v1",
                      "大型多属性任务，压缩 NetCDF4 加载期解码"),
    "T4": TaskBinding("T4", ("D7-original",), "L0", ("main",), "amplitude", "v1",
                      "仅原裁剪；扩展裁剪禁用，见 D7_EXTENSION_DISABLE_REASON"),
    "T5": TaskBinding("T5", ("D4", "D5"), "L1", ("main", "aux1", "aux2"),
                      "multi", "v1",
                      "本次任务书固定为多对象/多视图组合（D4+D5，一主两副）"),
}

# 多视图组合布局只引用 L1/L2，禁止由 T5 隐式引入 D7 扩展。
MULTI_VIEW_LAYOUTS: Tuple[str, ...] = ("L1", "L2")

# ---------------------------------------------------------------------------
# 工作负载定义
# ---------------------------------------------------------------------------

# 设计 §7.4 给定：租户规模集合、参考容量压力档（C_ref 待 E4-1 标定）。
TENANT_SCALES: Tuple[int, ...] = (1, 2, 5, 10, 20, 30)
PRESSURE_LEVELS: Tuple[float, ...] = (0.50, 0.85, 1.15)

# 待标定来源标记：此处不是数值，只是“谁提供数值”的指针。
CAPACITY_SOURCE = "E4-1 measured per-GPU capacity (unresolved; do not substitute)"
CALIBRATION_SOURCE = "E3-1 / E4-1 measured service calibration (unresolved)"
RELOAD_SOURCE = "E4-1 measured reuse probability + reload time (unresolved)"
REF_CAPACITY_SOURCE = "E4-1 calibrated C_ref (unresolved; sweep 0.50/0.85/1.15)"


@dataclass(frozen=True)
class WorkloadSpec:
    """一个工作负载的冻结输入描述。arrival_pattern 只描述到达结构，不描述耗时。"""
    code: str
    label: str
    goal: str
    task_classes: Tuple[str, ...]
    arrival_pattern: str  # homogeneous/heterogeneous/burst/qos/hotspot_shift/closed_loop
    tenant_weights: Mapping[str, float] = field(default_factory=dict)
    tenant_scale: int = 5
    pressure_levels: Tuple[float, ...] = PRESSURE_LEVELS
    hotspot_assets: Tuple[str, ...] = ()
    seed: int = 20261217
    base_interarrival_ticks: int = 4
    burst_size: int = 6
    burst_gap_ticks: int = 12
    horizon_ticks: int = 240
    deadline_slack_ticks: Optional[int] = 24
    closed_loop: bool = False
    frozen: bool = True
    note: str = ""

    def to_dict(self) -> dict:
        return {
            "code": self.code, "label": self.label, "goal": self.goal,
            "task_classes": list(self.task_classes),
            "arrival_pattern": self.arrival_pattern,
            "tenant_weights": dict(self.tenant_weights),
            "tenant_scale": self.tenant_scale,
            "pressure_levels": list(self.pressure_levels),
            "hotspot_assets": list(self.hotspot_assets),
            "seed": self.seed,
            "base_interarrival_ticks": self.base_interarrival_ticks,
            "burst_size": self.burst_size, "burst_gap_ticks": self.burst_gap_ticks,
            "horizon_ticks": self.horizon_ticks,
            "deadline_slack_ticks": self.deadline_slack_ticks,
            "closed_loop": self.closed_loop, "frozen": self.frozen,
            "note": self.note,
            "capacity_source": CAPACITY_SOURCE,
            "calibration_source": CALIBRATION_SOURCE,
            "reload_source": RELOAD_SOURCE,
            "ref_capacity_source": REF_CAPACITY_SOURCE,
        }


def _weights(n: int, skew: bool = False) -> Dict[str, float]:
    """租户 SLA 权重。skew=True 给出差异化 QoS；均为设计参数，不是实测结果。"""
    out: Dict[str, float] = {}
    for i in range(1, n + 1):
        tid = "t%02d" % i
        out[tid] = 3.0 if (skew and i <= 2) else (1.0 if skew else 1.0)
    return out


WORKLOADS: Dict[str, WorkloadSpec] = {
    "W1": WorkloadSpec(
        code="W1", label="同构任务", goal="基础开销及无驻留优势条件",
        task_classes=("T2",), arrival_pattern="homogeneous",
        tenant_scale=5, seed=20261217,
        note="全同构：同一测区/同一任务类，驻留优势被有意消除"),
    "W2": WorkloadSpec(
        code="W2", label="异构任务", goal="服务代价和资源差异",
        task_classes=("T1", "T2", "T3", "T4"), arrival_pattern="heterogeneous",
        tenant_scale=5, seed=20261218,
        note="四类任务轮转；D7 仅原裁剪"),
    "W3": WorkloadSpec(
        code="W3", label="突发到达", goal="排队、准入、过载恢复",
        task_classes=("T2", "T3"), arrival_pattern="burst",
        tenant_scale=10, seed=20261219,
        note="突发间隔为逻辑 tick；压力档按 C_ref 倍数扫描，C_ref 待标定"),
    "W4": WorkloadSpec(
        code="W4", label="差异化 QoS", goal="权重满足、最差租户保护",
        task_classes=("T2", "T5"), arrival_pattern="qos",
        tenant_weights=_weights(10, skew=True), tenant_scale=10, seed=20261220,
        note="两个租户权重 3.0，其余 1.0；权重与截止期变化分别做控制实验"),
    "W5": WorkloadSpec(
        code="W5", label="驻留热点转移", goal="驻留收益与排队开销的交叉",
        task_classes=("T2", "T3", "T4"), arrival_pattern="hotspot_shift",
        tenant_scale=5, seed=20261221,
        hotspot_assets=("D4", "D6", "D7-original"),
        note="交替访问真实测区，不预设交叉位置；先热点复用后切换"),
    "W6": WorkloadSpec(
        code="W6", label="端云闭环请求", goal="自适应决策与服务反馈的联合效应",
        task_classes=("T5",), arrival_pattern="closed_loop",
        tenant_scale=5, seed=20261222, closed_loop=True,
        note="外部交互固定；内部请求流由第三章策略形成，本模块只提供外部事件与队列反馈挂钩"),
}


def get_workload(code: str) -> WorkloadSpec:
    try:
        return WORKLOADS[code]
    except KeyError:
        raise KeyError("未知工作负载: %r（可用 %s）" % (code, sorted(WORKLOADS)))


def validate_task_class(code: str) -> None:
    if code not in TASK_BINDINGS:
        raise ValueError("未知任务类: %r" % (code,))
    binding = TASK_BINDINGS[code]
    for asset in binding.assets:
        if asset == "D7-extension":
            raise ValueError("D7 扩展裁剪已冻结禁用：" + D7_EXTENSION_DISABLE_REASON)


__all__ = [
    "D7_EXTENSION_DISABLED", "D7_EXTENSION_DISABLE_REASON",
    "TaskBinding", "TASK_BINDINGS", "MULTI_VIEW_LAYOUTS",
    "TENANT_SCALES", "PRESSURE_LEVELS",
    "CAPACITY_SOURCE", "CALIBRATION_SOURCE", "RELOAD_SOURCE", REF_CAPACITY_SOURCE,
    "WorkloadSpec", "WORKLOADS", "get_workload", "validate_task_class",
]
