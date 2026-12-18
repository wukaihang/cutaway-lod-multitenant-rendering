"""双卡池：接入协议请求、生成放置决策、对账终态（设计 §3.2、§7.1–7.3、§8.2）。

只做规划与资源生命周期管理；不启动渲染、不操作 GPU、不读取未来请求。
截止期与服务时长只由同机单调时钟差与实测标定给出，否则失败关闭。
"""
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from src.cost_model import (ResourceAvailability, UncalibratedError, DecisionResult, DecisionWeights,
                            PhasedCostModel, PlacementCandidate, PlacementEstimate)
from src.protocol.clock import (Endpoint, HostClockSource, Timestamp,
                                clock_difference)
from src.protocol.request import RenderRequest
from src.protocol.terminal import (FAILURE_REASONS, TerminalRecord,
                                   TerminalState, reconcile)

from .errors import CapacityInfeasibleError, ClockError, PoolError
from .queue import QueuedTask
from .resources import GpuCapacity
from .residency import ResidencyPlan, TaskResourceSpec
from .worker import GpuWorker


@dataclass
class PoolDecision:
    """一次放置规划结果；只包含决策依据，不含任何执行结果或假耗时。"""
    request_id: str
    selected_gpu_id: Optional[str]
    arrival: Timestamp
    deadline_offset: Optional[float]
    result: DecisionResult
    plans: Dict[str, ResidencyPlan] = field(default_factory=dict)
    deadline: Optional[Timestamp] = None

    @property
    def selected(self) -> Optional[PlacementEstimate]:
        return self.result.selected

    def to_dict(self) -> dict:
        return {"request_id": self.request_id,
                "selected_gpu_id": self.selected_gpu_id,
                "arrival": self.arrival.to_dict(),
                "deadline_offset": self.deadline_offset,
                "result": self.result.to_dict(),
                "plans": {g: p.to_dict() for g, p in self.plans.items()}}


class GpuPool:
    """两个常驻 worker 的接入点，提供规划、提交、完成记录与对账接口。"""

    def __init__(self, workers: Sequence[GpuWorker], model: PhasedCostModel,
                 weights: DecisionWeights, clock=None):
        ids = [w.gpu_id for w in workers]
        if len(ids) != 2 or len(set(ids)) != 2:
            raise PoolError("GpuPool 需要且仅需要两张不同 GPU 的 worker")
        if len({w.capacity.device_id for w in workers}) != 2 or len({w.capacity.status for w in workers}) != 1:
            raise PoolError("双卡必须来自两个不同设备且容量来源性质一致")
        self.workers: Tuple[GpuWorker, ...] = tuple(workers)
        self.by_id = {w.gpu_id: w for w in self.workers}
        self.model = model
        self.weights = weights
        self.clock = clock if clock is not None else HostClockSource("server", Endpoint.SERVER)
        self._deadlines: Dict[str, Timestamp] = {}
        self._terminal_records: List[TerminalRecord] = []

    @classmethod
    def two_card(cls, capacities: Sequence[GpuCapacity], model: PhasedCostModel,
                 weights: DecisionWeights, clock=None,
                 residents=None) -> "GpuPool":
        if len(capacities) != 2:
            raise PoolError("双卡池需要两条真实容量记录")
        residents = residents or {}
        workers = [GpuWorker(c.gpu_id, c, clock=clock,
                             resident=residents.get(c.gpu_id))
                   for c in capacities]
        return cls(workers, model, weights, clock)

    @staticmethod
    def _seconds_between(start: Timestamp, end: Timestamp) -> float:
        if not start.is_monotonic or start.endpoint != Endpoint.SERVER:
            raise ClockError("仅支持服务器单调时钟")
        allowed, reason, _ = clock_difference(start, end)
        if not allowed:
            raise ClockError("时间戳不可比，拒绝推算截止期/时长: " + reason)
        return end.value - start.value

    def _deadline_offset(self, now: Timestamp, request: RenderRequest) -> Optional[float]:
        if request.deadline is None:
            return None
        if request.deadline.value < now.value:
            return -self._seconds_between(request.deadline, now)
        return self._seconds_between(now, request.deadline)

    def candidates(self, request: RenderRequest, spec: TaskResourceSpec,
                   availability: Optional[Dict[str, ResourceAvailability]] = None):
        """返回 (决策时刻, 截止偏移, 各卡驻留规划, 候选)，不保留准备态。"""
        now = self.clock.now()
        if request.arrival is not None:
            self._seconds_between(request.arrival, now)
        offset = self._deadline_offset(now, request)
        candidates: List[PlacementCandidate] = []
        plans: Dict[str, ResidencyPlan] = {}
        for worker in self.workers:
            p = worker.preview(spec)
            plans[worker.gpu_id] = p
            ready = availability.get(worker.gpu_id) if availability is not None else None
            if (worker.running or availability is not None) and ready is None and p.feasible:
                raise UncalibratedError("缺少执行中任务或重叠路径的资源可用时刻")
            candidates.append(PlacementCandidate(
                gpu_id=worker.gpu_id, h_state=p.h_state,
                queued_states=worker.queue.states_before(),
                queued_scopes=tuple(task.scope for task in worker.queue),
                scope=worker.scope(spec) if p.feasible else None,
                availability=ready, deadline_offset=offset,
                evicted_asset_keys=p.evicted_keys,
                feasible=p.feasible, infeasible_reason=p.reason))
        return now, offset, plans, tuple(candidates)

    def plan(self, request: RenderRequest, spec: TaskResourceSpec,
             availability: Optional[Dict[str, ResourceAvailability]] = None) -> PoolDecision:
        """比较两卡，决策成功后仅在目标卡保留准备态。"""
        now, offset, plans, candidates = self.candidates(request, spec, availability)
        if not any(c.feasible for c in candidates):
            raise CapacityInfeasibleError("两卡均无合法驻留方案")
        result = self.model.decide(candidates, self.weights)
        target = self.by_id[result.selected_gpu_id]
        arrival = request.arrival or now
        plans[target.gpu_id] = target.prepare(request.request_id, arrival, spec)
        return PoolDecision(request.request_id, target.gpu_id, arrival, offset,
                            result, plans, request.deadline)

    def admit(self, decision: PoolDecision, spec: TaskResourceSpec) -> QueuedTask:
        """按决策提交资源生命周期变更并入队；拒绝过期准备态。"""
        target = self.by_id.get(decision.selected_gpu_id)
        if (target is None or target.gpu_id != decision.result.selected_gpu_id
                or target.pending_plan(decision.request_id) is not decision.plans[target.gpu_id]):
            raise PoolError("目标卡或准备态不符")
        task = target.admit(decision.request_id, spec)
        if decision.deadline is not None:
            self._deadlines[decision.request_id] = decision.deadline
        return task

    def reject(self, request_id: str, reason: str, observed_at: Optional[Timestamp] = None) -> TerminalRecord:
        if reason not in FAILURE_REASONS:
            raise PoolError("拒绝原因未登记: %s" % reason)
        ts = observed_at or self.clock.now()
        rec = TerminalRecord(request_id, TerminalState.REJECTED, reason, ts)
        self._record(rec)
        return rec

    def complete(self, request_id: str, produced_at: Timestamp,
                 request: RenderRequest) -> TerminalRecord:
        """用外部实测完成时刻判定按时/超时；本方法不生成任何耗时。"""
        deadline = self._deadlines.get(request_id, request.deadline)
        if deadline is None:
            raise ClockError("缺截止期，无法判定按时/超时；请显式 reject 或登记截止期")
        ontime = produced_at.value <= deadline.value
        if ontime:
            self._seconds_between(produced_at, deadline)
        else:
            self._seconds_between(deadline, produced_at)
        state = TerminalState.ONTIME if ontime else TerminalState.LATE
        rec = TerminalRecord(request_id, state,
                             "按实测完成时刻判定" if ontime else "deadline_missed",
                             produced_at)
        running = next((w for w in self.workers if w.running and w.running.request_id == request_id), None)
        if running is None or request.request_id != request_id:
            raise PoolError("未出队执行或请求不匹配")
        self._record(rec)
        running.finish(request_id)
        self._deadlines.pop(request_id, None)
        return rec

    def _record(self, rec: TerminalRecord) -> None:
        for existing in self._records:
            if existing.request_id == rec.request_id:
                raise PoolError("请求终态已存在，不得重复: %s" % rec.request_id)
        self._records.append(rec)

    @property
    def _records(self) -> List[TerminalRecord]:
        return self._terminal_records

    def terminal_records(self) -> Tuple[TerminalRecord, ...]:
        return tuple(self._records)

    def reconcile(self, arrival_ids: Sequence[str]):
        return reconcile(arrival_ids, self._records)

    def snapshot(self) -> dict:
        return {"workers": [w.snapshot() for w in self.workers],
                "terminals": [r.to_dict() for r in self._records]}


__all__ = ["PoolDecision", "GpuPool"]
