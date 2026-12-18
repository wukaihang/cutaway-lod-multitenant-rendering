"""分阶段服务代价、等待/服务分离与放置决策（设计 §7.1、§7.2）。

所有时长来自 CalibrationStore / ReloadStore 的实测查表；任一项未标定即失败关闭。
串行等待由队列内服务预测求和，编码重叠按资源可用时刻递推。
"""
import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from .calibration import CalibrationScope, CalibrationStore, ReloadStore
from .errors import UncalibratedError
from .state import CostPhase, HState, SERVICE_PHASES


@dataclass(frozen=True)
class PhaseCost:
    """Ŝ = T_setup + T_render + T_readback + T_encode；各分项均为实测均值。"""
    setup: float
    render: float
    readback: float
    encode: float

    @property
    def total(self) -> float:
        return self.setup + self.render + self.readback + self.encode

    def to_dict(self) -> dict:
        return {"setup": self.setup, "render": self.render,
                "readback": self.readback, "encode": self.encode,
                "total": self.total}


@dataclass(frozen=True)
class ServiceEstimate:
    """某卡某 H 状态下的服务预测，携带来源标记以区别于任何假定耗时。"""
    gpu_id: str
    h_state: HState
    phases: PhaseCost
    source: str = "measured_calibration"
    scope: Optional[CalibrationScope] = None

    @property
    def total(self) -> float:
        return self.phases.total

    def to_dict(self) -> dict:
        return {"gpu_id": self.gpu_id, "h_state": self.h_state.value,
                "phases": self.phases.to_dict(), "source": self.source,
                "scope": vars(self.scope).copy() if self.scope else None}


@dataclass(frozen=True)
class DecisionWeights:
    """J = Ŵ + Ŝ + λ·Ê_reload + μ·[F̂-d]^+ 的权重（设计参数，非耗时，待先导冻结）。"""
    lambda_reload: float = 1.0
    mu_deadline: float = 1.0

    def __post_init__(self):
        for name in ("lambda_reload", "mu_deadline"):
            v = getattr(self, name)
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0:
                raise ValueError("%s 必须为非负数值" % name)


@dataclass(frozen=True)
class ResourceAvailability:
    """独立编码器可与下一次 GPU 工作重叠。两项均为决策时刻起的剩余秒。"""
    gpu_ready: float
    encoder_ready: float
    source: str

    def __post_init__(self):
        if not isinstance(self.source, str) or not self.source.strip():
            raise UncalibratedError("缺少重叠依赖及资源时刻的来源")
        for value in (self.gpu_ready, self.encoder_ready):
            if (isinstance(value, bool) or not isinstance(value, (int, float))
                    or not math.isfinite(value) or value < 0):
                raise UncalibratedError("可用时刻必须为非负有限偏移")


@dataclass(frozen=True)
class PlacementCandidate:
    """一张候选卡的决策输入。deadline_offset 由实测时钟差给出，不可伪造。"""
    gpu_id: str
    h_state: HState
    queued_states: Tuple[HState, ...] = ()          # 该卡队列内本任务之前的任务状态
    deadline_offset: Optional[float] = None          # d - now（秒），None 表示无截止期
    evicted_asset_keys: Tuple[str, ...] = ()         # 本次为容纳任务而驱逐的对象
    feasible: bool = True                            # 真实容量检查是否通过
    infeasible_reason: str = ""
    scope: Optional[CalibrationScope] = None
    queued_scopes: Tuple[CalibrationScope, ...] = ()
    availability: Optional[ResourceAvailability] = None

    def __post_init__(self):
        if self.deadline_offset is not None:
            d = self.deadline_offset
            if isinstance(d, bool) or not isinstance(d, (int, float)) or not math.isfinite(d):
                raise ValueError("deadline_offset 必须为秒数或 None")


@dataclass(frozen=True)
class PlacementEstimate:
    """单卡估计；infeasible 或 uncalibrated 时不携带任何耗时数值。"""
    gpu_id: str
    h_state: HState
    feasible: bool
    eligible: bool
    reason: str
    wait: Optional[float] = None
    service: Optional[ServiceEstimate] = None
    reload: Optional[float] = None
    finish_offset: Optional[float] = None
    lateness: Optional[float] = None
    objective: Optional[float] = None

    def to_dict(self) -> dict:
        return {
            "gpu_id": self.gpu_id, "h_state": self.h_state.value,
            "feasible": self.feasible, "eligible": self.eligible,
            "reason": self.reason,
            "wait": self.wait,
            "service": self.service.to_dict() if self.service else None,
            "reload": self.reload, "finish_offset": self.finish_offset,
            "lateness": self.lateness, "objective": self.objective,
        }


@dataclass
class DecisionResult:
    selected_gpu_id: Optional[str]
    selected: Optional[PlacementEstimate]
    estimates: List[PlacementEstimate] = field(default_factory=list)
    ineligible: List[Tuple[str, str]] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"selected_gpu_id": self.selected_gpu_id,
                "selected": self.selected.to_dict() if self.selected else None,
                "estimates": [e.to_dict() for e in self.estimates],
                "ineligible": [list(x) for x in self.ineligible]}


class PhasedCostModel:
    """分阶段代价模型 + 放置决策接口。"""

    def __init__(self, calibration: CalibrationStore, reload: Optional[ReloadStore] = None):
        self.calibration = calibration
        self.reload = reload or ReloadStore()

    def service(self, gpu_id: str, h_state: HState, scope=None) -> ServiceEstimate:
        """逐阶段查实测均值；任一段未标定即抛 UncalibratedError。"""
        values = {}
        for phase in SERVICE_PHASES:
            values[phase] = self.calibration.mean(gpu_id, h_state, phase.value, scope)
        return ServiceEstimate(
            gpu_id, h_state,
            PhaseCost(values[CostPhase.SETUP], values[CostPhase.RENDER],
                      values[CostPhase.READBACK], values[CostPhase.ENCODE]),
            "synthetic" if scope.synthetic else "measured_calibration", scope)

    def wait(self, gpu_id: str, queued_states: Sequence[HState], queued_scopes=()) -> float:
        """Ŵ = 队列内前序任务的服务预测之和；为空时返回 0（不构造耗时）。"""
        if len(queued_states) != len(queued_scopes):
            raise UncalibratedError("队列缺少逐任务标定身份")
        return sum(self.service(gpu_id, s, scope).total
                   for s, scope in zip(queued_states, queued_scopes))

    def reload_cost(self, gpu_id: str,
                    evicted_asset_keys: Sequence[str], scope=None) -> float:
        """Ê_reload = Σ 实测复用概率 × 实测重载时间；无驱逐时为 0。"""
        return sum(self.reload.expected(gpu_id, key, scope)
                   for key in dict.fromkeys(evicted_asset_keys))

    def estimate(self, candidate: PlacementCandidate,
                 weights: DecisionWeights) -> PlacementEstimate:
        if not candidate.feasible:
            return PlacementEstimate(candidate.gpu_id, candidate.h_state,
                                      False, False, candidate.infeasible_reason or "容量不可行")
        scope = candidate.scope
        service = self.service(candidate.gpu_id, candidate.h_state, scope)
        if len(candidate.queued_states) != len(candidate.queued_scopes) or any(
                not q or (q.device_id, q.revision, q.synthetic) !=
                (scope.device_id, scope.revision, scope.synthetic) for q in candidate.queued_scopes):
            raise UncalibratedError("前序任务缺少匹配的标定身份")
        reload = self.reload_cost(candidate.gpu_id, candidate.evicted_asset_keys, scope) \
            if weights.lambda_reload > 0 else 0.0
        if candidate.availability is None:
            wait = self.wait(candidate.gpu_id, candidate.queued_states, candidate.queued_scopes)
            finish = wait + service.total
        else:
            gpu = candidate.availability.gpu_ready
            encoder = candidate.availability.encoder_ready
            for state, previous in zip(candidate.queued_states, candidate.queued_scopes):
                p = self.service(candidate.gpu_id, state, previous).phases
                gpu += p.setup + p.render + p.readback
                encoder = max(gpu, encoder) + p.encode
            wait = gpu
            p = service.phases
            finish = max(gpu + p.setup + p.render + p.readback, encoder) + p.encode
        lateness = 0.0
        if candidate.deadline_offset is not None:
            lateness = max(0.0, finish - candidate.deadline_offset)
        objective = (finish + weights.lambda_reload * reload +
                     weights.mu_deadline * lateness)
        return PlacementEstimate(
            candidate.gpu_id, candidate.h_state, True, True, "已标定，可预测",
            wait=wait, service=service, reload=reload, finish_offset=finish,
            lateness=lateness, objective=objective)

    def decide(self, candidates: Sequence[PlacementCandidate],
               weights: DecisionWeights) -> DecisionResult:
        """在可行且已标定的候选中最小化 J；全部不可行/未标定时失败关闭。"""
        estimates: List[PlacementEstimate] = []
        ineligible: List[Tuple[str, str]] = []
        candidates = tuple(candidates)
        scopes = [c.scope for c in candidates if c.feasible and c.scope]
        if len({(s.synthetic, s.crop_id, s.revision) for s in scopes}) > 1:
            raise UncalibratedError("不可混选合成与实测、不同裁剪或不同标定批次")
        if len({s.device_id for s in scopes}) != len(scopes):
            raise UncalibratedError("候选设备重复")
        for cand in candidates:
            try:
                est = self.estimate(cand, weights)
            except UncalibratedError as exc:
                # 不为未标定候选构造耗时：标记为不合格并记录原因，继续其它候选。
                ineligible.append((cand.gpu_id, str(exc)))
                continue
            if not est.eligible:
                ineligible.append((cand.gpu_id, est.reason))
            estimates.append(est)

        eligible = [e for e in estimates if e.eligible and e.objective is not None]
        if not eligible:
            detail = "; ".join("%s: %s" % (g, r) for g, r in ineligible) or "无候选"
            raise UncalibratedError("无可用候选（容量不可行或未标定），拒绝放置决策：" + detail)
        selected = min(eligible, key=lambda e: (e.objective, e.gpu_id))
        return DecisionResult(selected.gpu_id, selected, estimates, ineligible)


__all__ = [
    "PhaseCost", "ServiceEstimate", "DecisionWeights", "PlacementCandidate", "ResourceAvailability",
    "PlacementEstimate", "DecisionResult", "PhasedCostModel",
]
