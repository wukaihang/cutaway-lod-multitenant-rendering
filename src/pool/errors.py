"""资源池异常：容量、时钟与队列不满足条件时显式失败。"""


class PoolError(ValueError):
    """资源池通用错误。"""


class CapacityInfeasibleError(PoolError):
    """合法更新/驱逐后仍无法满足真实显存容量约束。"""


class ClockError(PoolError):
    """时间戳时钟域/产生端不可比，拒绝据此推算截止期或服务时长。"""


class QueueError(PoolError):
    """队列操作非法（重复请求、目标不存在等）。"""


__all__ = ["PoolError", "CapacityInfeasibleError", "ClockError", "QueueError"]
