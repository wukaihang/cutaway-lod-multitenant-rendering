"""六类互斥终态与请求守恒对账（设计 §8.2）。

N_arrival = N_ontime + N_late + N_expired + N_superseded + N_rejected + N_failed
每项到达请求归入且只归入一个终态；不合格结果归入 failed 并细分原因。
"""
from collections import Counter
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, Iterable, List, Optional

from .clock import Timestamp
from .events import is_proxy_source, require_id, require_input_seq


class TerminalState(str, Enum):
    ONTIME = "ontime"          # 按时有效完成
    LATE = "late"              # 完成但超时
    EXPIRED = "expired"        # 排队过期
    SUPERSEDED = "superseded"  # 被更新请求覆盖
    REJECTED = "rejected"      # 被拒绝
    FAILED = "failed"          # 其他失败


TERMINAL_STATES = tuple(s.value for s in TerminalState)

FAILURE_REASONS = (
    "deadline_missed", "quality_below_min", "capacity_infeasible",
    "scene_mismatch", "decode_error", "backend_error", "link_error", "other",
)


@dataclass(frozen=True)
class TerminalRecord:
    request_id: str
    state: TerminalState
    reason: str
    observed_at: Timestamp
    detail: Dict[str, object] = field(default_factory=dict)
    session_id: Optional[str] = None
    input_seq: Optional[int] = None

    def __post_init__(self) -> None:
        require_id("request_id", self.request_id)
        if self.session_id is not None:
            require_id("session_id", self.session_id)
        if self.input_seq is not None:
            require_input_seq(self.input_seq)

    @property
    def is_proxy(self) -> bool:
        return is_proxy_source(self.detail)

    def to_dict(self) -> dict:
        return {
            "request_id": self.request_id, "state": self.state.value,
            "reason": self.reason, "observed_at": self.observed_at.to_dict(),
            "detail": self.detail, "session_id": self.session_id,
            "input_seq": self.input_seq,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "TerminalRecord":
        return cls(
            request_id=data["request_id"],
            state=TerminalState(data["state"]),
            reason=data.get("reason", ""),
            observed_at=Timestamp.from_dict(data["observed_at"]),
            detail=data.get("detail", {}),
            session_id=data.get("session_id"),
            input_seq=data.get("input_seq"),
        )


@dataclass
class ReconciliationReport:
    counts: Dict[str, int] = field(default_factory=dict)
    violations: List[str] = field(default_factory=list)
    pending: List[str] = field(default_factory=list)
    conserved: bool = False
    arrival_counts: Dict[str, int] = field(default_factory=dict)
    terminal_counts_by_request: Dict[str, int] = field(default_factory=dict)
    window_closed: bool = True
    proxy_only: int = 0

    @property
    def status(self) -> str:
        if self.violations:
            return "violation"
        if not self.window_closed:
            return "window_open"
        if self.pending:
            return "missing_terminal"
        return "conserved" if self.conserved else "unreconciled"

    def to_dict(self) -> dict:
        return {
            "counts": self.counts, "violations": list(self.violations),
            "pending": list(self.pending), "conserved": self.conserved,
            "arrival_counts": dict(self.arrival_counts),
            "terminal_counts_by_request": dict(self.terminal_counts_by_request),
            "window_closed": self.window_closed, "status": self.status,
            "proxy_only": self.proxy_only,
        }


def reconcile(arrival_ids: Iterable[str], records: Iterable[TerminalRecord],
              *, window_closed: bool = True) -> ReconciliationReport:
    """对账：到达与终态均按请求 ID 多重集计数，不提前转集合。

    pending 按缺少终态的到达次数保留重复 ID。window_closed=True 表示调用方
    声明窗口已排空，此时 pending 属遗漏终态；False 表示未闭合观测窗口，
    pending 是预期状态。两种情形都不能声明 conserved，但只有前者属违规。
    """
    arrival_counts = Counter()
    for rid in arrival_ids:
        require_id("request_id", rid)
        arrival_counts[rid] += 1
    record_list = []
    proxy_only = 0
    for rec in records:
        if rec.is_proxy:
            proxy_only += 1
        else:
            record_list.append(rec)
    terminal_counts_by_request: Dict[str, int] = dict(
        Counter(rec.request_id for rec in record_list))
    violations: List[str] = []

    for rid, n in sorted(arrival_counts.items()):
        if n > 1:
            violations.append("到达重复：%s 到达 %d 次，需逐次登记终态" % (rid, n))

    reported_duplicate = set()
    for rec in record_list:
        if rec.state.value not in TERMINAL_STATES:
            violations.append("未知终态 %s @ %s" % (rec.state, rec.request_id))
        n = terminal_counts_by_request[rec.request_id]
        if n > 1 and rec.request_id not in reported_duplicate:
            states = [
                r.state.value for r in record_list
                if r.request_id == rec.request_id
            ]
            violations.append("终态不互斥：%s 共 %d 条（%s）" % (
                rec.request_id, n, "、".join(states)))
            reported_duplicate.add(rec.request_id)
        if arrival_counts.get(rec.request_id, 0) == 0:
            violations.append("终态无对应到达：%s" % rec.request_id)

    pending: List[str] = []
    for rid, n in sorted(arrival_counts.items()):
        shortfall = n - terminal_counts_by_request.get(rid, 0)
        if shortfall > 0:
            pending.extend([rid] * shortfall)
        elif shortfall < 0:
            violations.append("终态多于到达：%s 到达 %d 次、终态 %d 条" % (
                rid, n, terminal_counts_by_request[rid]))

    counts = {state: 0 for state in TERMINAL_STATES}
    for rec in record_list:
        counts[rec.state.value] += 1

    conserved = (window_closed and not violations and not pending and
                 sum(counts.values()) == sum(arrival_counts.values()))
    return ReconciliationReport(
        counts, violations, pending, conserved,
        dict(arrival_counts), terminal_counts_by_request, window_closed, proxy_only,
    )
