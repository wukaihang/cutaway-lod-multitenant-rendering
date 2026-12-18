"""每卡 FCFS 任务队列：只保存到达与已分类状态，绝不保存或生成耗时。"""
from dataclasses import dataclass
from typing import Dict, Iterator, List, Optional, Tuple

from src.cost_model import CalibrationScope, HState
from src.protocol.clock import Timestamp

from .errors import QueueError


@dataclass(frozen=True)
class QueuedTask:
    request_id: str
    arrival: Timestamp
    gpu_id: str
    h_state: HState
    scope: Optional[CalibrationScope] = None

    def to_dict(self) -> dict:
        return {"request_id": self.request_id, "arrival": self.arrival.to_dict(),
                "gpu_id": self.gpu_id, "h_state": self.h_state.value,
                "scope": vars(self.scope).copy() if self.scope else None}


class TaskQueue:
    """严格先入先出；等待时间由代价模型按队列内状态现算，不在此缓存数值。"""

    def __init__(self, gpu_id: str):
        self.gpu_id = gpu_id
        self._items: List[QueuedTask] = []
        self._index: Dict[str, int] = {}

    def enqueue(self, task: QueuedTask) -> None:
        if task.request_id in self._index:
            raise QueueError("请求重复入队: %s" % task.request_id)
        if task.gpu_id != self.gpu_id:
            raise QueueError("任务 gpu_id 与队列不符: %s" % task.gpu_id)
        self._index[task.request_id] = len(self._items)
        self._items.append(task)

    def pop(self) -> QueuedTask:
        if not self._items:
            raise QueueError("队列为空，无法出队")
        head = self._items.pop(0)
        self._index = {t.request_id: i for i, t in enumerate(self._items)}
        return head

    def peek(self) -> Optional[QueuedTask]:
        return self._items[0] if self._items else None

    def __iter__(self) -> Iterator[QueuedTask]:
        return iter(tuple(self._items))

    def __len__(self) -> int:
        return len(self._items)

    def ids(self) -> Tuple[str, ...]:
        return tuple(t.request_id for t in self._items)

    def states_before(self) -> Tuple[HState, ...]:
        """新到任务若排到队尾，其前方所有任务的状态（用于计算 Ŵ）。"""
        return tuple(t.h_state for t in self._items)

    def to_dict(self) -> dict:
        return {"gpu_id": self.gpu_id, "size": len(self._items),
                "items": [t.to_dict() for t in self._items]}


__all__ = ["QueuedTask", "TaskQueue"]
