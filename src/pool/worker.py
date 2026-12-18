"""单卡常驻 worker：固定驻留集合与队列，不运行渲染、不操作 GPU。"""
from dataclasses import dataclass
from typing import Dict, Optional, Tuple

from src.cost_model import CalibrationScope, UncalibratedError
from src.protocol.clock import Timestamp

from .errors import PoolError
from .queue import QueuedTask, TaskQueue
from .resources import GpuCapacity, ResourceSet
from .residency import ResidencyPlan, TaskResourceSpec, plan_residency


@dataclass
class _Pending:
    arrival: Timestamp
    spec: TaskResourceSpec
    plan: ResidencyPlan
    queue_ids: Tuple[str, ...]


class GpuWorker:
    """一个 GPU 对应一个常驻 worker；资源生命周期随 worker 持续。"""

    def __init__(self, gpu_id: str, capacity: GpuCapacity,
                 clock=None, resident: Optional[ResourceSet] = None):
        if capacity.gpu_id != gpu_id:
            raise PoolError("容量记录 gpu_id 与 worker 不符")
        self.gpu_id = gpu_id
        self.capacity = capacity
        self.clock = clock  # 可注入 ClockSource；实际 now() 由 pool 统一取
        self.resident = resident if resident is not None else ResourceSet()
        self.queue = TaskQueue(gpu_id)
        self._pending: Dict[str, _Pending] = {}
        self._task_keys: Dict[str, Tuple[str, ...]] = {}
        self.running: Optional[QueuedTask] = None

    def scope(self, spec: TaskResourceSpec) -> CalibrationScope:
        if not spec.asset_key or not spec.calibration_revision:
            raise UncalibratedError("缺少裁剪标识或有效标定批次")
        return CalibrationScope(self.capacity.device_id, spec.asset_key,
                                spec.calibration_revision, self.capacity.status == "synthetic")

    def preview(self, spec: TaskResourceSpec) -> ResidencyPlan:
        protected = {key for keys in self._task_keys.values() for key in keys}
        return plan_residency(self.resident, spec.required, spec.workspace,
                              self.capacity, protected)

    def prepare(self, request_id: str, arrival: Timestamp,
                spec: TaskResourceSpec) -> ResidencyPlan:
        """计算但不提交 R'；供放置决策比较各卡。不含任何耗时。"""
        if request_id in self._pending or request_id in self._task_keys:
            raise PoolError("请求已在该 worker 准备: %s" % request_id)
        plan = self.preview(spec)
        self._pending[request_id] = _Pending(arrival, spec, plan, self.queue.ids())
        return plan

    def pending_plan(self, request_id: str) -> Optional[ResidencyPlan]:
        p = self._pending.get(request_id)
        return p.plan if p else None

    def discard(self, request_id: str) -> None:
        self._pending.pop(request_id, None)

    def admit(self, request_id: str, spec: Optional[TaskResourceSpec] = None) -> QueuedTask:
        """提交 R'（合法更新/驱逐）并把任务按到达顺序排入本卡队列。"""
        pending = self._pending.get(request_id)
        if pending is None:
            raise PoolError("请求未在本 worker 准备: %s" % request_id)
        if not pending.plan.feasible:
            raise PoolError("容量不可行，拒绝提交: %s" % request_id)
        if ((spec is not None and pending.spec != spec) or self.queue.ids() != pending.queue_ids
                or pending.plan != self.preview(pending.spec)):
            raise PoolError("资源要求或队列已变化，需重新规划")
        task = QueuedTask(request_id, pending.arrival, self.gpu_id,
                          pending.plan.h_state, self.scope(pending.spec))
        self.queue.enqueue(task)
        self.resident = pending.plan.post_set.copy()
        self._task_keys[request_id] = tuple(r.key for r in pending.spec.required)
        self._pending.pop(request_id, None)
        return task

    def start_next(self) -> Optional[QueuedTask]:
        """非抢占执行：取队首，仅更新本次实际访问对象的 LRU 序号。"""
        if self.running:
            raise PoolError("已有任务执行中")
        head = self.queue.peek()
        if head is None:
            return None
        seq = max((o.last_used_seq for o in self.resident.objects()), default=0) + 1
        for key in self._task_keys.get(head.request_id, ()):
            self.resident.touch(key, seq)
        self.running = self.queue.pop()
        return self.running

    def finish(self, request_id: str) -> None:
        if self.running is None or self.running.request_id != request_id:
            raise PoolError("完成记录与执行中任务不符")
        self._task_keys.pop(request_id, None)
        self.running = None

    def snapshot(self) -> dict:
        return {"gpu_id": self.gpu_id,
                "capacity": self.capacity.to_dict(),
                "resident": self.resident.to_dict(),
                "queue": self.queue.to_dict(),
                "running": self.running.to_dict() if self.running else None,
                "pending": sorted(self._pending)}


__all__ = ["GpuWorker"]
