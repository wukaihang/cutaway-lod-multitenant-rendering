"""请求终态计数、按时率、有效吞吐、输入覆盖与 Jain 公平指数（设计 §8.2、§8.3）。

零分母一律返回 None，不以默认值填补；纯代理反馈不计入云端精帧吞吐。
输入覆盖以外部 CLIENT_INPUT 为分母，缺反馈或缺云端请求的输入仍保留在分母中。
"""
from dataclasses import dataclass
from typing import Iterable, Optional, Sequence

from ..protocol.events import Event, EventKind, is_proxy_source
from ..protocol.terminal import TERMINAL_STATES, TerminalRecord
from .latency import group_events, qualified_presentations


def _ratio(numerator: int, denominator: int) -> Optional[float]:
    if denominator <= 0:
        return None
    return numerator / float(denominator)


def terminal_counts(records: Iterable[TerminalRecord]) -> dict:
    """终态侧摘要；arrival 为云终态数，真实到达与遗漏须先用 reconcile 核验。"""
    counts = {state: 0 for state in TERMINAL_STATES}
    counts["proxy_only"] = 0
    seen = set()
    for rec in records:
        if rec.is_proxy:
            counts["proxy_only"] += 1
            continue
        if rec.request_id in seen:
            raise ValueError(f"终态不互斥：{rec.request_id}，请先对账")
        seen.add(rec.request_id)
        counts[rec.state.value] += 1
    counts["arrival"] = len(seen)
    return counts


def proxy_terminal_count(records: Iterable[TerminalRecord]) -> int:
    """单独登记纯代理终态，不并入云端请求守恒。"""
    return sum(1 for rec in records if rec.is_proxy)


def ontime_rate(counts: dict) -> Optional[float]:
    arrival = counts.get("arrival", 0)
    if arrival <= 0:
        return None
    return counts.get("ontime", 0) / float(arrival)


def goodput(counts: dict, window_seconds: float, proxy_feedback=False) -> Optional[float]:
    """按时有效请求的窗口吞吐；proxy_feedback 仅计数云端精帧时保持 False。"""
    if window_seconds <= 0:
        return None
    if proxy_feedback:
        return None
    ontime = counts.get("ontime", 0)
    return ontime / float(window_seconds)


@dataclass(frozen=True)
class InputCoverage:
    inputs: int
    valid_first_hits: int
    fine_hits: int
    proxy_only_hits: int
    cloud_request_hits: int
    cloud_fine_done_hits: int
    valid_first_coverage: Optional[float]
    fine_coverage: Optional[float]
    cloud_request_coverage: Optional[float]
    cloud_fine_done_coverage: Optional[float]

    def to_dict(self) -> dict:
        return {
            "inputs": self.inputs,
            "valid_first_hits": self.valid_first_hits,
            "fine_hits": self.fine_hits,
            "proxy_only_hits": self.proxy_only_hits,
            "cloud_request_hits": self.cloud_request_hits,
            "cloud_fine_done_hits": self.cloud_fine_done_hits,
            "valid_first_coverage": self.valid_first_coverage,
            "fine_coverage": self.fine_coverage,
            "cloud_request_coverage": self.cloud_request_coverage,
            "cloud_fine_done_coverage": self.cloud_fine_done_coverage,
        }


def input_coverage(events: Iterable[Event]) -> InputCoverage:
    """以外部输入为分母的覆盖率；缺反馈不删除分母，代理不算云端完成。"""
    groups, inputs, _ = group_events(events)
    valid = fine = proxy_only = cloud_request = cloud_done = 0
    for key, start in inputs.items():
        group = groups[key]
        proxies, frames = qualified_presentations(start, group)
        valid += bool(proxies or frames)
        fine += bool(frames)
        proxy_only += not frames and any(
            e.kind in (EventKind.CLIENT_PROXY_PRESENTED, EventKind.CLIENT_PROXY_QUALIFIED)
            for e in group)
        cloud_kinds = {e.kind for e in group if not is_proxy_source(e.payload)}
        cloud_request += bool({EventKind.UPLINK_SENT, EventKind.SERVER_ARRIVAL} & cloud_kinds)
        cloud_done += EventKind.SERVER_ENCODE_DONE in cloud_kinds

    denominator = len(inputs)
    return InputCoverage(
        inputs=denominator,
        valid_first_hits=valid,
        fine_hits=fine,
        proxy_only_hits=proxy_only,
        cloud_request_hits=cloud_request,
        cloud_fine_done_hits=cloud_done,
        valid_first_coverage=_ratio(valid, denominator),
        fine_coverage=_ratio(fine, denominator),
        cloud_request_coverage=_ratio(cloud_request, denominator),
        cloud_fine_done_coverage=_ratio(cloud_done, denominator),
    )


def jain_index(values: Sequence[float]) -> Optional[float]:
    """Jain 指数；全零或空返回 None（设计 §8.3）。"""
    vals = [float(v) for v in values]
    if not vals:
        return None
    total = sum(vals)
    if total == 0:
        return None
    denom = len(vals) * sum(v * v for v in vals)
    return (total * total) / denom if denom else None
