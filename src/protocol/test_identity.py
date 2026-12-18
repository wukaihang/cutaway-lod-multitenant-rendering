"""A2-R P-2/P-3，离线合成身份、对账和回放反例。"""
import json
import sys
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from src.metrics.counters import proxy_terminal_count, terminal_counts
from .events import Event, EventFactory, EventKind
from .logger import EventLogReader, EventLogWriter
from .ordering import Decision, decide_replacement
from .selftest import _fb, _quality, _req, _scene, _term, _ts, _version
from .terminal import TerminalRecord, TerminalState, reconcile


def _rejects(fn, *args, **kwargs):
    try:
        fn(*args, **kwargs)
    except ValueError:
        return True
    return False


def _assert(ok, name):
    if not ok:
        raise AssertionError(name)


def run(check=_assert):
    cloud = [_term(f"r{i}", state) for i, state in enumerate(TerminalState)]
    ids = [row.request_id for row in cloud]
    proxies = [_term(ids[0], TerminalState.ONTIME, detail=detail) for detail in
               ({"source": "proxy"}, {"feedback_source": "proxy"}, {"is_proxy": True})]
    for proxy in proxies:
        report = reconcile(ids[:1], iter([proxy]))
        check(report.status == "missing_terminal" and report.pending == ids[:1]
              and not report.conserved and not report.terminal_counts_by_request
              and report.proxy_only == 1 and sum(report.counts.values()) == 0,
              f"{proxy.detail} 不能抵消真实到达")

    records = proxies + cloud
    report = reconcile(iter(ids), iter(records))
    counts = terminal_counts(records)
    check(report.conserved and len(report.counts) == 6 and
          all(n == 1 for n in report.counts.values()) and
          report.to_dict() == reconcile(ids, records).to_dict() and
          counts == terminal_counts(iter(records)) and counts["arrival"] == 6 and
          report.proxy_only == counts["proxy_only"] == proxy_terminal_count(iter(records)) == 3,
          "六独立请求各一终态，代理单列，列表与单次迭代器一致")
    check(_rejects(terminal_counts, cloud + cloud[:1]) and
          reconcile(ids, cloud + cloud[:1]).status == "violation",
          "重复云终态不可用于吞吐汇总")
    opened = reconcile(ids, records, window_closed=False)
    check(opened.status == "window_open" and not opened.conserved,
          "窗口尚未闭合，即使暂时齐全也不提前签收")

    event = EventFactory("srv").make(EventKind.SERVER_ARRIVAL, _ts(1), "r1", "s1", 1)
    other = EventFactory("srv").make(EventKind.SERVER_ARRIVAL, _ts(1), "r2", "s1", 1)
    check(event.event_id != other.event_id, "同前缀两工厂不碰撞")
    check(all(_rejects(Event.from_dict, dict(event.to_dict(), **{key: value}))
              for key in ("event_id", "request_id", "session_id", "input_seq")
              for value in (None, "", " ")), "拒绝必需事件身份为空")
    check(_rejects(TerminalRecord.from_dict, dict(cloud[0].to_dict(), request_id=None))
          and _rejects(reconcile, [None], []), "拒绝空到达和终态请求身份")
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "events.jsonl"
        with EventLogWriter(path) as writer:
            writer.emit(event)
            check(_rejects(writer.emit, event), "同一日志写入时发现冲突")
        with EventLogWriter(path) as writer:
            check(_rejects(writer.emit, event), "重新打开追加日志仍检查冲突")
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(dict(other.to_dict(), event_id=event.event_id)) + "\n")
        check(_rejects(list, EventLogReader(path)) and
              len(path.read_text(encoding="utf-8").splitlines()) == 2,
              "冲突日志回放报错，原始记录保留")

    scene, version, fine = _scene(), _version(3), _quality(True)
    request = _req(version, scene, _quality(), fine)
    candidate = _fb(version, scene, fine, refine=True)
    current = _fb(_version(3, session="s2"), scene, fine)
    check(_rejects(replace, request, request_id=None) and
          _rejects(replace, candidate, request_id=None), "拒绝空请求和反馈身份")
    check(decide_replacement(candidate, current, request, fine).decision ==
          Decision.REJECT_SESSION_MISMATCH, "不覆盖其他会话的当前呈现")
    check(decide_replacement(candidate, candidate, request, fine).decision ==
          Decision.REJECT_UNJUSTIFIED_REGRESSION and
          not decide_replacement(replace(candidate, is_proxy=True), None, request, fine).accepted,
          "拒绝同质量假精化和标为精帧的代理")


def check_schemas():
    """可选 Draft 7 验证。默认离线自检仍只用标准库。"""
    from jsonschema import Draft7Validator

    def validator(name):
        path = Path(__file__).resolve().parents[2] / "manifests" / "schemas" / name
        data = json.loads(path.read_text(encoding="utf-8"))
        Draft7Validator.check_schema(data)
        return Draft7Validator(data)

    events = validator("event.schema.json")
    terminals = validator("terminal.schema.json")
    checks = 0

    def expect(schema, row, valid):
        nonlocal checks
        if schema.is_valid(row) != valid:
            raise AssertionError((row, valid))
        checks += 1

    optional = {"client_input", "client_proxy_presented", "client_proxy_qualified",
                "client_valid_first", "client_converged"}
    for kind in EventKind:
        payload = {
            EventKind.CLIENT_VALID_FIRST: {"source_event_id": "e0"},
            EventKind.CLIENT_CONVERGED: {"stable": True, "target_met": False},
        }.get(kind, {})
        row = Event("e", kind, _ts(1), "r", "s", 0, payload=payload).to_dict()
        expect(events, row, True)
        expect(events, dict(row, request_id=None), kind.value in optional)
        for field in ("event_id", "session_id", "input_seq"):
            for value in (None, " "):
                expect(events, dict(row, **{field: value}), False)
        ts = dict(row["timestamp"], cross_machine_comparable=True)
        expect(events, dict(row, timestamp=ts), False)
        if payload:
            expect(events, dict(row, payload={}), False)
            expect(events, dict(row, payload=dict.fromkeys(payload)), False)
    for state in TerminalState:
        row = _term("r", state).to_dict()
        expect(terminals, row, True)
        expect(terminals, dict(row, request_id=None), False)
        expect(terminals, dict(row, request_id=" "), False)
        ts = dict(row["observed_at"], cross_machine_comparable=True)
        expect(terminals, dict(row, observed_at=ts), False)
    print("Draft7Validator schema checks:", checks)


if __name__ == "__main__":
    run()
    print("P-2/P-3 passed")
    if "--schema" in sys.argv[1:]:
        check_schemas()
