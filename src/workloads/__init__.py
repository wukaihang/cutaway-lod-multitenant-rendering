"""第四章 W1–W6 工作负载（DELEGATE-ENG-007）。

只生成外部到达输入，不含实测耗时、显存数值或实验数值；同一份到达流供所有调度算法
配对使用，禁止为不同算法生成不同外部流。
"""
from .spec import (
    D7_EXTENSION_DISABLED, D7_EXTENSION_DISABLE_REASON,
    TaskBinding, TASK_BINDINGS, MULTI_VIEW_LAYOUTS,
    TENANT_SCALES, PRESSURE_LEVELS,
    CAPACITY_SOURCE, CALIBRATION_SOURCE, RELOAD_SOURCE, REF_CAPACITY_SOURCE,
    WorkloadSpec, WORKLOADS, get_workload, validate_task_class,
)
from .generator import Arrival, generate, materialize, deadline_offset_seconds

__all__ = [
    "D7_EXTENSION_DISABLED", "D7_EXTENSION_DISABLE_REASON",
    "TaskBinding", "TASK_BINDINGS", "MULTI_VIEW_LAYOUTS",
    "TENANT_SCALES", "PRESSURE_LEVELS",
    "CAPACITY_SOURCE", "CALIBRATION_SOURCE", "RELOAD_SOURCE", REF_CAPACITY_SOURCE,
    "WorkloadSpec", "WORKLOADS", "get_workload", "validate_task_class",
    "Arrival", "generate", "materialize", "deadline_offset_seconds",
]
