"""DELEGATE-ENG-005 第三章方法层异常。"""


class Ch3ConfigError(ValueError):
    """配置缺项或口径冲突（归一化尺度/权重/约束/候选集）。"""


class CostTableMissingError(ValueError):
    """缺少已标定的代价画像；禁止用假定耗时填补。"""


class MissingObservationError(ValueError):
    """缺少必须来自真实观测的字段（如云端 produced_at），拒绝合成。"""


class StrategyError(ValueError):
    """基线策略名未知或参数不合法。"""
