"""一次运行逐输入、逐请求调用 A2-R，保持无请求输入与所有请求。"""
from dataclasses import dataclass
from typing import Optional

from src.metrics import compute_latencies, goodput, input_coverage, subevent_durations, terminal_counts
from src.metrics.latency import group_events
from src.protocol import EventKind, reconcile
from src.protocol.events import is_proxy_source


@dataclass
class SessionReport:
    rows: list
    coverage: dict
    reconciliation: dict
    terminal_counts: dict
    goodput: Optional[float]

    def to_dict(self):
        return vars(self)


def session_report(events, records, window_seconds=None, request_id=None):
    """request_id 仅筛选分项，覆盖、终态与对账始终基于整次运行。"""
    events, records = list(events), list(records)
    arrivals = [e.request_id for e in events if e.kind == EventKind.SERVER_ARRIVAL
                and not is_proxy_source(e.payload)]
    audit = reconcile(arrivals, records)
    groups, _, _ = group_events(events)
    rows = []
    for key, group in groups.items():
        ids = sorted({e.request_id for e in group if e.request_id is not None
                      and e.kind != EventKind.CLIENT_INPUT})
        for rid in ids or [None]:
            if request_id is not None and rid != request_id:
                continue
            rows.append(dict(session_id=key[0], input_seq=key[1], request_id=rid,
                             latencies=compute_latencies(events, rid, input_key=key).to_dict(),
                             subevents=subevent_durations(events, rid, input_key=key)))
    counts = terminal_counts(records)
    gp = goodput(counts, window_seconds) if audit.conserved and window_seconds else None
    return SessionReport(rows, input_coverage(events).to_dict(), audit.to_dict(), counts, gp)
