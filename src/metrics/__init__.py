"""DELEGATE-ENG-004 计时与指标层：事件埋点、端侧时延、终态计数与覆盖。"""
from ..protocol.events import EventKind
from .instrumentation import (
    EventSink, NullSink, ListSink, WriterSink, measure,
)
from .latency import Latency, LatencyReport, compute_latencies, subevent_durations
from .counters import (
    InputCoverage, input_coverage, proxy_terminal_count,
    terminal_counts, ontime_rate, goodput, jain_index,
)

METRIC_EVENT_KINDS = tuple(k.value for k in (
    EventKind.CLIENT_INPUT,
    EventKind.CLIENT_PROXY_PRESENTED,
    EventKind.CLIENT_PROXY_QUALIFIED,
    EventKind.CLIENT_VALID_FIRST,
    EventKind.CLIENT_FINE_PRESENTED,
    EventKind.CLIENT_CONVERGED,
    EventKind.UPLINK_SENT,
    EventKind.SERVER_ARRIVAL,
    EventKind.SERVER_QUEUE_EXIT,
    EventKind.SERVER_ENCODE_DONE,
    EventKind.SERVER_DATA_READY,
    EventKind.DOWNLINK_RECV,
    EventKind.CLIENT_DECODE_DONE,
    EventKind.CLIENT_VALIDATED,
    EventKind.CLIENT_COMPOSED,
))

__all__ = [
    "EventSink", "NullSink", "ListSink", "WriterSink", "measure",
    "Latency", "LatencyReport", "compute_latencies", "subevent_durations",
    "InputCoverage", "input_coverage", "proxy_terminal_count",
    "terminal_counts", "ontime_rate", "goodput", "jain_index",
    "METRIC_EVENT_KINDS",
]
