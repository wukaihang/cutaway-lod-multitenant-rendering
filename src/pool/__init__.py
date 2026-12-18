"""DELEGATE-ENG-006 双卡常驻 worker、任务队列与驻留/容量公开接口。

依据 docs/实验顶层设计.md 第二部分 §2.1、§4.2、§7.1、§7.2。
硬约束：每卡一个常驻 worker；每卡物理显存取实测值，不设人为上限；
共享资源只计一次，工作区按资源生命周期计入；等待与服务分离；
不读取未来请求，不假定耗时，不操作 GPU。
"""
from .errors import PoolError, CapacityInfeasibleError, ClockError, QueueError
from .resources import (
    ResourceKind, ResourceObject, ResourceSet, Workspace,
    GpuCapacity, CapacityCheck, check_capacity,
)
from .residency import (
    ResourceRequirement, TaskResourceSpec, ResidencyPlan, plan_residency,
    CoResidencyRow, build_co_residency_matrix, classify_state,
)
from .queue import QueuedTask, TaskQueue
from .worker import GpuWorker
from .pool import PoolDecision, GpuPool

__all__ = [
    "PoolError", "CapacityInfeasibleError", "ClockError", "QueueError",
    "ResourceKind", "ResourceObject", "ResourceSet", "Workspace",
    "GpuCapacity", "CapacityCheck", "check_capacity",
    "ResourceRequirement", "TaskResourceSpec", "ResidencyPlan", "plan_residency",
    "CoResidencyRow", "build_co_residency_matrix", "classify_state",
    "QueuedTask", "TaskQueue", "GpuWorker",
    "PoolDecision", "GpuPool",
]
