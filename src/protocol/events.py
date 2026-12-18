"""事件定义：每个事件注明产生端、时钟、接口含义和请求关联（设计 §8.1）。

浏览器呈现事件只能按其语义报告软件呈现代理时延，不能推断物理显示时间。
"""
from dataclasses import dataclass, field
from enum import Enum
from itertools import count
from typing import Any, Dict, Iterable, Iterator, Optional
from uuid import uuid4

from .clock import Timestamp


class EventKind(str, Enum):
    # 端侧
    CLIENT_INPUT = "client_input"
    CLIENT_PROXY_PRESENTED = "client_proxy_presented"
    CLIENT_PROXY_QUALIFIED = "client_proxy_qualified"
    CLIENT_VALID_FIRST = "client_valid_first"
    CLIENT_FINE_PRESENTED = "client_fine_presented"
    CLIENT_CONVERGED = "client_converged"
    CLIENT_DECODE_DONE = "client_decode_done"
    CLIENT_VALIDATED = "client_validated"
    CLIENT_COMPOSED = "client_composed"
    # 传输
    UPLINK_SENT = "uplink_sent"
    DOWNLINK_RECV = "downlink_recv"
    # 云侧
    SERVER_ARRIVAL = "server_arrival"
    SERVER_QUEUE_EXIT = "server_queue_exit"
    SERVER_RENDER_START = "server_render_start"
    SERVER_RENDER_DONE = "server_render_done"
    SERVER_READBACK_DONE = "server_readback_done"
    SERVER_ENCODE_DONE = "server_encode_done"
    SERVER_DATA_READY = "server_data_ready"


_REQUEST_OPTIONAL = {
    EventKind.CLIENT_INPUT, EventKind.CLIENT_PROXY_PRESENTED,
    EventKind.CLIENT_PROXY_QUALIFIED, EventKind.CLIENT_VALID_FIRST,
    EventKind.CLIENT_CONVERGED,
}


def require_id(name: str, value: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} 必须是非空字符串")


def require_input_seq(value: int) -> None:
    if type(value) is not int or value < 0:
        raise ValueError("input_seq 必须是非负整数")


def is_proxy_source(detail: dict) -> bool:
    """兼容既有三种来源标记，任一代理标记优先隔离。"""
    return (detail.get("is_proxy") is True or
            detail.get("source") == "proxy" or
            detail.get("feedback_source") == "proxy")


@dataclass(frozen=True)
class Event:
    event_id: str
    kind: EventKind
    timestamp: Timestamp
    request_id: Optional[str] = None
    session_id: Optional[str] = None
    input_seq: Optional[int] = None
    scope: str = "pipeline"
    payload: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        require_id("event_id", self.event_id)
        require_id("session_id", self.session_id)
        require_input_seq(self.input_seq)
        if self.request_id is not None or self.kind not in _REQUEST_OPTIONAL:
            require_id("request_id", self.request_id)

    def to_dict(self) -> dict:
        return {
            "event_id": self.event_id,
            "kind": self.kind.value,
            "timestamp": self.timestamp.to_dict(),
            "request_id": self.request_id,
            "session_id": self.session_id,
            "input_seq": self.input_seq,
            "scope": self.scope,
            "payload": self.payload,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Event":
        return cls(
            event_id=data["event_id"],
            kind=EventKind(data["kind"]),
            timestamp=Timestamp.from_dict(data["timestamp"]),
            request_id=data.get("request_id"),
            session_id=data.get("session_id"),
            input_seq=data.get("input_seq"),
            scope=data.get("scope", "pipeline"),
            payload=data.get("payload", {}),
        )


def unique_events(events: Iterable[Event]) -> Iterator[Event]:
    """一条流对应一次运行，首个冲突即报错，不去重。"""
    seen = set()
    for event in events:
        if event.event_id in seen:
            raise ValueError(f"event_id 重复：{event.event_id}")
        seen.add(event.event_id)
        yield event


def make_event_id(prefix: str, counter: int) -> str:
    """稳定的事件 ID 形式，便于跨端对账。"""
    return "%s-%06d" % (prefix, counter)


class EventFactory:
    """工厂实例以 UUID 区分，实例内序号递增，回放复用日志原 ID。"""

    def __init__(self, prefix: str = "ev"):
        self.prefix = prefix
        self._namespace = f"{prefix}-{uuid4().hex}"
        self._counter = count(1)

    def make(self, kind: EventKind, timestamp: Timestamp, request_id=None,
             session_id=None, input_seq=None, scope="pipeline", **payload) -> Event:
        eid = make_event_id(self._namespace, next(self._counter))
        return Event(eid, kind, timestamp, request_id, session_id, input_seq,
                     scope, payload)
