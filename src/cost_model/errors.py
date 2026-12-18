"""代价模型异常：标定缺失必须显式失败，不以默认耗时兜底。"""


class CostModelError(ValueError):
    """代价模型通用错误。"""


class CalibrationError(CostModelError):
    """标定数据格式或取值非法。"""


class UncalibratedError(CostModelError):
    """所需 (GPU, H 状态, 阶段) 无合格实测标定，拒绝给出预测值。"""


__all__ = ["CostModelError", "CalibrationError", "UncalibratedError"]
