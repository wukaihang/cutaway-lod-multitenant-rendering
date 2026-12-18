"""端侧三项时延与服务端时延的独立计算（设计 §8.1）。

- L_srv  : SERVER_ARRIVAL → SERVER_ENCODE_DONE（主实验终点为编码完成）
- L_first: CLIENT_INPUT → 首次合格呈现（代理或合格精帧，按真实事件顺序）
- L_fine : CLIENT_INPUT → 对应输入的合格云端精帧呈现
- L_conv : 最后一次 CLIENT_INPUT → 稳定合格画面呈现
- W      : SERVER_ARRIVAL → SERVER_QUEUE_EXIT
- S      : SERVER_QUEUE_EXIT → SERVER_ENCODE_DONE

SERVER_DATA_READY 只作为 RGB/交付格式就绪的流水线分项，不替代编码完成终点。
浏览器事件使用呈现代理时钟，结果标注 is_proxy，不推断物理显示时间；
起点与终点必须先通过 clock_difference 的可比性检查。
"""
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Tuple

from ..protocol.clock import Endpoint, clock_difference
from ..protocol.events import Event, EventKind, is_proxy_source, unique_events


@dataclass
class Latency:
    name: str
    value_seconds: Optional[float]
    status: str                 # ok / missing_event / clock_incomparable
    level: str = ""             # monotonic / proxy / wall / logical
    is_proxy: bool = False
    note: str = ""
    start_event_id: Optional[str] = None
    end_event_id: Optional[str] = None

    def to_dict(self) -> dict:
        return {"name": self.name, "value_seconds": self.value_seconds,
                "status": self.status, "level": self.level,
                "is_proxy": self.is_proxy, "note": self.note,
                "start_event_id": self.start_event_id,
                "end_event_id": self.end_event_id}


@dataclass
class LatencyReport:
    metrics: Dict[str, Latency] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {k: v.to_dict() for k, v in self.metrics.items()}


def group_events(events):
    """单次遍历核验运行内身份，覆盖率与时延共用相同输入分组。"""
    groups = defaultdict(list)
    inputs, bindings = {}, {}
    arrivals = set()
    for event in unique_events(events):
        key = (event.session_id, event.input_seq)
        rid = event.request_id
        if rid is not None and bindings.setdefault(rid, key) != key:
            raise ValueError("同一 request_id 绑定了多个输入")
        if event.kind == EventKind.CLIENT_INPUT:
            if key in inputs:
                raise ValueError("重复 CLIENT_INPUT")
            inputs[key] = event
        if event.kind == EventKind.SERVER_ARRIVAL and not is_proxy_source(event.payload):
            if rid in arrivals:
                raise ValueError("重复 SERVER_ARRIVAL，请先对账")
            arrivals.add(rid)
        groups[key].append(event)

    return groups, inputs, bindings


def _select(events, request_id, input_key):
    """单次调用只为一个输入和至多一个云请求配对。"""
    groups, inputs, bindings = group_events(events)
    if request_id is not None:
        key = bindings.get(request_id)
        if key is None:
            return [], False
        if input_key is not None and key != input_key:
            raise ValueError("请求与输入不匹配")
        input_key = key
    if input_key is None:
        if len(groups) > 1:
            raise ValueError("多输入须指定 input_key 或 request_id")
        if not groups:
            return [], False
        input_key = next(iter(groups))
    group = groups.get(input_key, [])
    if request_id is None:
        requests = {e.request_id for e in group if e.request_id is not None
                    and e.kind != EventKind.CLIENT_INPUT}
        if len(requests) > 1:
            raise ValueError("同输入多请求须指定 request_id")
    else:
        group = [e for e in group if e.kind == EventKind.CLIENT_INPUT or
                 e.request_id in (None, request_id)]
    group = [e for e in group if not (e.kind.value.startswith("server_") and
                                     is_proxy_source(e.payload))]
    session, seq = input_key
    is_last = input_key in inputs and not any(s == session and n > seq for s, n in inputs)
    return group, is_last


def _first(events, kind):
    return next((e for e in events if e.kind == kind), None)


def _eligible(e):
    if e.payload.get("qualified") is False:
        return False
    if e.kind == EventKind.CLIENT_PROXY_QUALIFIED:
        return True
    return (e.kind == EventKind.CLIENT_FINE_PRESENTED and not is_proxy_source(e.payload)
            and e.payload.get("is_fine") is not False
            and e.payload.get("quality", {}).get("is_fine") is not False)


def _difference(start, end):
    def endpoint(event):
        return Endpoint.SERVER if event.kind.value.startswith("server_") else Endpoint.CLIENT

    if start.timestamp.endpoint != endpoint(start) or end.timestamp.endpoint != endpoint(end):
        return False, "事件产生端错误", "invalid"
    return clock_difference(start.timestamp, end.timestamp)


def _comparable(start, end):
    return start is not None and _difference(start, end)[0]


def qualified_presentations(start: Event, events: Iterable[Event]) -> Tuple[List[Event], List[Event]]:
    """显式首帧标记只用于核对，计时与覆盖均需原始呈现。"""
    proxy, fine = [], []
    for e in events:
        if ((e.session_id, e.input_seq) == (start.session_id, start.input_seq)
                and _eligible(e) and _comparable(start, e)):
            (proxy if e.kind == EventKind.CLIENT_PROXY_QUALIFIED else fine).append(e)
    return proxy, fine


def _earliest(start, candidates):
    # 全不可比时仍保留一个端点供 _pair 报告原因。
    candidates = list(candidates)
    return min((e for e in candidates if _comparable(start, e)),
               key=lambda e: (e.timestamp.value, e.event_id),
               default=candidates[0] if candidates else None)


def _pair(name: str, start: Optional[Event], end: Optional[Event]) -> Latency:
    if start is None or end is None:
        missing = []
        if start is None:
            missing.append("起点")
        if end is None:
            missing.append("终点")
        return Latency(name, None, "missing_event", note="缺少" + "/".join(missing))
    allowed, note, level = _difference(start, end)
    if not allowed:
        return Latency(name, None, "clock_incomparable", level=level, note=note,
                       start_event_id=start.event_id, end_event_id=end.event_id)
    return Latency(
        name=name, value_seconds=end.timestamp.value - start.timestamp.value,
        status="ok", level=level, is_proxy=(level == "proxy"), note=note,
        start_event_id=start.event_id, end_event_id=end.event_id,
    )


def compute_latencies(events: Iterable[Event], request_id=None, *, input_key=None) -> LatencyReport:
    evs, is_last = _select(events, request_id, input_key)
    start = _first(evs, EventKind.CLIENT_INPUT)
    candidates = [e for e in evs if _eligible(e)]
    valid = _earliest(start, candidates)
    fine = _earliest(start, (e for e in candidates if e.kind == EventKind.CLIENT_FINE_PRESENTED))
    converged = _earliest(start, (e for e in evs if is_last and
                         e.kind == EventKind.CLIENT_CONVERGED and e.payload.get("qualified") is not False and
                         e.payload.get("stable") is True and e.payload.get("target_met") is True))
    first = _pair("L_first", start, valid)
    for marker in evs:
        if marker.kind == EventKind.CLIENT_VALID_FIRST and (
                first.status != "ok" or marker.payload.get("source_event_id") != first.end_event_id
                or not _comparable(valid, marker)):
            first.note += "；首帧标记无法核实，按原始呈现计时"
            break

    arrival = _first(evs, EventKind.SERVER_ARRIVAL)
    queue_exit = _earliest(arrival, (e for e in evs if e.kind == EventKind.SERVER_QUEUE_EXIT))
    encoded = _earliest(arrival or queue_exit,
                        (e for e in evs if e.kind == EventKind.SERVER_ENCODE_DONE))
    return LatencyReport({
        "L_srv": _pair("L_srv", arrival, encoded),
        "L_first": first,
        "L_fine": _pair("L_fine", start, fine),
        "L_conv": _pair("L_conv", start if is_last else None, converged),
        "W": _pair("W", arrival, queue_exit),
        "S": _pair("S", queue_exit, encoded),
    })


def subevent_durations(events: Iterable[Event], request_id=None, *, input_key=None) -> List[dict]:
    """仅返回现有流水线相邻端点的可观测分项，跨机不作差。"""
    order = [
        EventKind.CLIENT_INPUT, EventKind.SERVER_ARRIVAL,
        EventKind.SERVER_QUEUE_EXIT, EventKind.SERVER_RENDER_START, EventKind.SERVER_RENDER_DONE,
        EventKind.SERVER_READBACK_DONE, EventKind.SERVER_ENCODE_DONE,
        EventKind.SERVER_DATA_READY, EventKind.DOWNLINK_RECV,
        EventKind.CLIENT_DECODE_DONE, EventKind.CLIENT_VALIDATED,
        EventKind.CLIENT_COMPOSED, EventKind.CLIENT_FINE_PRESENTED,
    ]
    evs, _ = _select(events, request_id, input_key)
    out = []
    for a, b in zip(order, order[1:]):
        sa = _first(evs, a)
        sb = _earliest(sa, (e for e in evs if e.kind == b))
        if sa is None or sb is None:
            continue
        lat = _pair("%s→%s" % (a.value, b.value), sa, sb)
        out.append(lat.to_dict())
    return out
