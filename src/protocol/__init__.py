"""DELEGATE-ENG-004 统一协议层：时钟、状态标识、事件、请求生命周期、终态与流式日志。

设计依据：docs/实验顶层设计.md 第二部分 §3.2、§6.1、§8.1、§8.2。
本包只定义接口与数据结构，不运行渲染、不假定耗时、不引入未来信息。
"""
from .clock import (
    ClockDomain, Endpoint, Timestamp, ClockSource, HostClockSource,
    ManualClockSource, clock_difference,
)
from .states import (
    SceneState, RequestVersion, QualityState, ProxyLevel,
    canonical_json, proxy_rank,
)
from .events import Event, EventKind, EventFactory, make_event_id
from .request import RenderRequest, FeedbackRecord
from .terminal import (
    TerminalState, TERMINAL_STATES, FAILURE_REASONS, TerminalRecord,
    ReconciliationReport, reconcile,
)
from .ordering import (
    Decision, ReplacementDecision, decide_replacement, replay_feedback,
)
from .logger import EventLogWriter, EventLogReader

__all__ = [
    "ClockDomain", "Endpoint", "Timestamp", "ClockSource", "HostClockSource",
    "ManualClockSource", "clock_difference",
    "SceneState", "RequestVersion", "QualityState", "ProxyLevel",
    "canonical_json", "proxy_rank",
    "Event", "EventKind", "EventFactory", "make_event_id",
    "RenderRequest", "FeedbackRecord",
    "TerminalState", "TERMINAL_STATES", "FAILURE_REASONS", "TerminalRecord",
    "ReconciliationReport", "reconcile",
    "Decision", "ReplacementDecision", "decide_replacement", "replay_feedback",
    "EventLogWriter", "EventLogReader",
]
