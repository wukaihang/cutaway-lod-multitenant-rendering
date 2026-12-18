"""DELEGATE-ENG-006 服务代价模型公开接口。

依据 docs/实验顶层设计.md 第二部分 §7.1、§8.2。
硬约束：本包不运行渲染、不操作 GPU、不含任何默认执行耗时。所有时长只能来自
实测标定导入；未标定即拒绝预测（UncalibratedError），绝不构造假耗时。
"""
from .errors import CostModelError, CalibrationError, UncalibratedError
from .state import HState, CostPhase, SERVICE_PHASES
from .calibration import (
    CalibrationScope, CalibrationEntry, CalibrationStore, ReloadEntry, ReloadStore,
)
from .model import (
    PhaseCost, ServiceEstimate, PlacementCandidate, PlacementEstimate,
    DecisionWeights, DecisionResult, PhasedCostModel, ResourceAvailability,
)

__all__ = [
    "CostModelError", "CalibrationError", "UncalibratedError",
    "HState", "CostPhase", "SERVICE_PHASES",
    "CalibrationScope", "CalibrationEntry", "CalibrationStore", "ReloadEntry", "ReloadStore",
    "PhaseCost", "ServiceEstimate", "PlacementCandidate", "PlacementEstimate",
    "DecisionWeights", "DecisionResult", "PhasedCostModel", "ResourceAvailability",
]
