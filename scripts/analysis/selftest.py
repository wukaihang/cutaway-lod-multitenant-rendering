"""DELEGATE-ENG-008 离线功能自检：仅 CPU 小型合成样本，不读原始数据、不产生实验数值。

运行（仓库根）：python3 -B -m scripts.analysis.selftest
导出合成运行包供 CLI 端到端检查：python3 -B -m scripts.analysis.selftest --demo-bundle
"""
import json
import sys

from src.analysis import analyze, analyze_ch3, load_json, stats
from scripts.analysis.ch3_fixture import fixture
from src.protocol import (
    ClockDomain, Endpoint, EventFactory, EventKind, TerminalRecord,
    TerminalState, Timestamp,
)

CONFIG = "configs/statistics/preregistration.json"
FIELDS = "configs/statistics/fields.json"


def _ts(value, endpoint="client", host="mac", domain=ClockDomain.HOST_MONOTONIC):
    return Timestamp(float(value), domain, Endpoint(endpoint), host)


def _terminal(req_id, state, value, reason=""):
    return TerminalRecord(req_id, TerminalState(state), reason,
                          _ts(value, "server", "srv")).to_dict()


def build_run(run_id, method, block_id, latency, role,
              n_inputs=24, tenants=("t0", "t1", "t2"),
              state_for=None, fingerprint="fp-1", fine=False):
    """构造一个独立运行的合成记录列表（全部来自 src.protocol 数据结构）。"""
    fac = EventFactory(prefix="ev-" + run_id)
    records = [{
        "type": "run", "run_id": run_id, "method": method,
        "block_id": block_id, "role": role,
        "input_fingerprint": fingerprint, "seed": 7,
        "initial_state": "cold", "link_profile": "L1",
        "hardware": "H1", "config_hash": "cfg-1",
        "window": {"start": 0.0, "end": 100.0}, "window_closed": True,
        "scene_id": "demo", "input_window": {"start": 0, "end": 100},
    }]
    state_for = state_for or (lambda i: "late" if i % 6 == 0 else "ontime")
    for i in range(n_inputs):
        t0 = 1.0 + i
        req_id = "%s-r%d" % (run_id, i)
        session = "s-%s-%d" % (run_id, i)
        tenant = tenants[i % len(tenants)]
        payloads = [
            (EventKind.CLIENT_INPUT, _ts(t0), "client", {}),
            (EventKind.CLIENT_FINE_PRESENTED if method == "B3-0" else EventKind.CLIENT_PROXY_QUALIFIED,
             _ts(t0 + latency), "client", {}),
            (EventKind.SERVER_ARRIVAL, _ts(t0 + 0.1, "server", "srv"), "server", {}),
            (EventKind.SERVER_RENDER_START, _ts(t0 + 0.2, "server", "srv"), "server", {}),
            (EventKind.SERVER_ENCODE_DONE, _ts(t0 + 0.25 + latency, "server", "srv"), "server", {}),
            (EventKind.SERVER_DATA_READY, _ts(t0 + 0.3 + latency, "server", "srv"), "server", {}),
        ]
        if fine and method != "B3-0":
            payloads.append(
                (EventKind.CLIENT_FINE_PRESENTED, _ts(t0 + 2 * latency), "client", {}))
        for kind, stamp, scope, extra in payloads:
            kwargs = dict(input_seq=i, session_id=session, scope=scope)
            if scope == "server" or kind == EventKind.CLIENT_FINE_PRESENTED:
                kwargs["request_id"] = req_id
            kw = kwargs
            kw.update(extra)
            records.append({
                "type": "event", "run_id": run_id,
                "event": fac.make(kind, stamp, **kw).to_dict(),
            })
        records.append({
            "type": "request", "run_id": run_id,
            "record": {
                "request_id": req_id, "session_id": session, "input_seq": i,
                "tenant_id": tenant, "arrival": {"value": t0 + 0.1},
            },
        })
        records.append({
            "type": "terminal", "run_id": run_id,
            "record": _terminal(req_id, state_for(i), t0 + 1),
        })
    return records


def demo_bundle(n_blocks=4, n_inputs=24):
    records = []
    for block in range(n_blocks):
        bid = "blk%d" % block
        records += build_run("b%d-treat" % block, "B3-2", bid, 0.10,
                             "treatment", n_inputs=n_inputs, fine=True)
        records += build_run("b%d-base" % block, "B3-0", bid, 0.20,
                             "baseline", n_inputs=n_inputs, fine=True)
    return records


def _analyze(records):
    return analyze(records, load_json(CONFIG), load_json(FIELDS))


def _check(name, fn):
    try:
        fn()
        print("PASS  " + name)
        return True
    except Exception as exc:  # noqa: BLE001 - 自检需报告任意失败
        print("FAIL  %s : %s: %s" % (name, type(exc).__name__, exc))
        return False


def test_reconciliation():
    recs = build_run("r1", "B3-2", "blk1", 0.10, "treatment", n_inputs=3)
    rep = _analyze(recs)["runs"][0]
    assert rep["reconciliation_all"]["conserved"], rep["reconciliation_all"]
    assert rep["reconciliation_all"]["counts"]["ontime"] == 2
    assert rep["reconciliation_all"]["counts"]["late"] == 1
    # 重复终态：不互斥且守恒失败
    dup = list(recs) + [x for x in recs if x.get("type") == "terminal"][:1]
    assert not _analyze(dup)["runs"][0]["reconciliation_all"]["conserved"]
    cats = [a["category"] for a in _analyze(dup)["diagnostics"]["anomalies"]]
    assert "terminal_duplicate" in cats, cats
    # 无归属终态
    bad = list(recs) + [{"type": "terminal", "run_id": "r1",
                        "record": _terminal("ghost", "ontime", 5)}]
    cats = [a["category"] for a in _analyze(bad)["diagnostics"]["anomalies"]]
    assert "terminal_without_arrival" in cats, cats
    # 未闭合窗口：pending 必须拒绝强结论
    pend = [x for x in recs if not (x.get("type") == "terminal"
                                    and x["record"]["request_id"] == "r1-r2")]
    assert _analyze(pend)["runs"][0]["reconciliation_all"]["pending"] == ["r1-r2"]


def test_quantiles_and_gate():
    rep = _analyze(demo_bundle())
    run = rep["runs"][0]
    q = run["latencies"]["L_first"]["quantiles"]
    assert q["p95"]["status"] == "estimable", q
    assert q["p99"]["status"] == "descriptive_only", q
    assert q["p95"]["value"] is not None
    assert not rep["verdict"]["strong_conclusion_allowed"], rep["verdict"]
    comp = rep["comparisons"]["CH3-PROXY"]
    assert abs(comp["equal_scene_median_seconds"] + .10) < 1e-10
    assert all(abs(b["comparisons"][0]["difference_seconds"] + .10) < 1e-10
               for b in rep["pairing"]["blocks"])
    assert comp["n_blocks"] == 4


def test_insufficient_repeats_rejected():
    rep = _analyze(demo_bundle(n_blocks=2))
    assert not rep["verdict"]["strong_conclusion_allowed"]
    assert any("独立配对块" in r for r in rep["verdict"]["reasons"]), rep["verdict"]


def test_coverage_window_rates():
    records = []
    inputs = build_run("c1", "B3-2", "blk1", 0.10, "treatment", n_inputs=10)
    # 删去 2 个合格代理呈现，分母保留所有输入
    seen = 0
    for rec in inputs:
        if rec.get("type") == "event" and rec["event"]["kind"] == "client_proxy_qualified":
            seen += 1
            if seen in (1, 2):
                continue
        records.append(rec)
    cov = _analyze(records)["runs"][0]["coverage"]
    assert cov["client_inputs"] == 10, cov
    assert cov["valid_first_hits"] == 8, cov
    assert abs(cov["valid_first_coverage"] - 0.8) < 1e-9, cov
    rates = _analyze(build_run("c2", "B3-2", "blk1", 0.10, "treatment",
                               n_inputs=10))["runs"][0]["rates"]
    assert abs(rates["ontime_rate"] - 0.8) < 1e-9, rates  # i%6==0 → 2 late
    assert abs(rates["goodput"] - 8 / 100.0) < 1e-9, rates


def test_fairness_zero_delivery_censoring():
    # Keep the existing numerical edge cases independent of ch3 pilot comparisons.
    assert stats.jain_index([0, 0]) is None
    assert stats.jain_index([0, 1]) == .5
    assert stats.recovery_stats([(2, "late")], 5, ["late"])["censored"]
    assert stats.block_bootstrap_ci([.1, .1, .1], n_boot=20)["n_blocks"] == 3


def test_clock_and_pairing_rejection():
    recs = demo_bundle(n_blocks=3)
    # 破坏一个主终点时钟域：跨时钟域不得作差
    for rec in recs:
        if (rec.get("type") == "event"
                and rec["event"]["kind"] == "client_proxy_qualified"
                and rec["run_id"] == "b0-treat"):
            rec["event"]["timestamp"]["domain"] = "browser_proxy"
    rep = _analyze(recs)
    assert rep["diagnostics"]["clock_invalid_count"] > 0
    assert not rep["verdict"]["checks"]["clock_valid"]
    assert not rep["verdict"]["strong_conclusion_allowed"]

    good = demo_bundle(n_blocks=3)
    good[0]["input_fingerprint"] = "fp-other"  # 配对固定条件不一致
    rep2 = _analyze(good)
    assert rep2["pairing"]["violations"], rep2["pairing"]
    assert not rep2["verdict"]["checks"]["pairing_valid"]


def test_fields_and_frame_not_repeat():
    recs = demo_bundle(n_blocks=3)
    recs[0].pop("seed")
    rep = _analyze(recs)
    assert not rep["field_validation"]["ok"]
    assert not rep["verdict"]["strong_conclusion_allowed"]
    # 更多帧不替代独立运行块：1 个块内无论多少帧都不达重复下限
    one = build_run("x-t", "B3-2", "blk1", 0.10, "treatment", n_inputs=200)
    one += build_run("x-b", "B3-0", "blk1", 0.20, "baseline", n_inputs=200)
    rep2 = _analyze(one)
    assert rep2["verdict"]["checks"]["min_independent_repeats"] is False


def test_hand():
    r = analyze_ch3(fixture())["runs"][0]
    cov = r["coverage"]
    assert [cov[k] for k in ("client_inputs", "valid_first_hits", "fine_hits",
                            "proxy_only_hits", "cloud_request_hits", "cloud_fine_done_hits")] == [5, 3, 2, 1, 3, 2]
    assert r["rates"]["ontime_rate"] == 2/3 and r["rates"]["goodput"] == .1
    assert r["rates"]["raw_throughput"] == .2 and r["rates"]["drain_completions"] == ["r4"]
    assert r["proxy_ready"]["coverage"]["client_inputs"] == 3
    assert r["initialization"] == {"init_seconds": 2, "init_bytes": 12}
    assert r["quality"]["ssim"] == {"n": 1, "mean": .8}
    assert r["bytes"] == {"encoded_png_bytes": 180, "bytes_per_session": 212}
    assert [i["latencies"]["L_first"]["value_seconds"] for i in r["inputs"]] == [1, None, None, 3, 4]
    assert [r["latencies"][m]["quantiles"]["p95"]["value"] for m in
            ("L_first", "L_fine", "L_conv")] == [3.9, 2.95, 5]
    reqs = {q["request_id"]: [q["latencies"][m]["value_seconds"] for m in ("W", "S", "L_srv")]
            for q in r["requests"]}
    assert reqs == {"r1": [1, 1, 2], "r2": [None, None, 3],
                    "r3": [1, None, None], "r4": [1, 2, 3]}
    assert r["tail_shortfalls"]["L_first"] == ["p50", "p95", "p99"]


def test_reconciliation_edges():
    r = _analyze(fixture(True))["runs"][0]
    assert r["reconciliation_all"]["arrival_counts"]["r2"] == 2
    assert r["reconciliation_all"]["status"] == "violation" and r["rates"]["goodput"] is None
    bad = [i for i in fixture() if i.get("record", {}).get("request_id") != "r4"]
    for closed, status in ((True, "missing_terminal"), (False, "window_open")):
        bad[0]["window_closed"] = closed
        r = analyze_ch3(bad)["runs"][0]
        assert r["reconciliation_all"]["status"] == status and r["rates"]["goodput"] is None
        assert r["coverage"]["client_inputs"] == 5
    bad = [i for i in fixture() if i.get("event", {}).get("kind") != "server_encode_done"]
    assert analyze_ch3(bad)["runs"][0]["rates"]["goodput"] is None


def test_evidence():
    for field, a, b in (("version", {"session_id": "A"}, {"session_id": "B"}),
                        ("quality", {"is_fine": True}, {"is_fine": False}),
                        ("payload_sha256", "a" * 64, "b" * 64)):
        recs = fixture()
        encode = next(x["event"] for x in recs if x.get("event", {}).get("kind") == "server_encode_done")
        encode["payload"][field] = a
        recs.append({"run_id": "hand", "type": "feedback", "record": {"request_id": "r1", field: b}})
        r = analyze_ch3(recs)["runs"][0]
        assert r["rates"]["goodput"] is None and r["issues"][0]["category"] == "request_evidence_mismatch"
    bad = fixture()
    bad[1]["event"]["event_id"] = bad[2]["event"]["event_id"]
    try:
        analyze_ch3(bad)
    except ValueError as exc:
        assert "event_id" in str(exc)
    else:
        raise AssertionError("event_id conflict silently accepted")


def test_a2_and_proxy():
    from src.protocol.selftest import example_events
    items = example_events()
    def report(events):
        return analyze_ch3([fixture()[0] | {"input_window": None}] +
                           [{"run_id": "hand", "type": "event", "event": e.to_dict()}
                            for e in events])["runs"][0]
    r = report(items)
    assert r["coverage"]["client_inputs"] == 2 and r["latencies"]["L_conv"]["n"] == 1
    assert r["inputs"][0]["latencies"]["L_first"]["end_event_id"] == "e5"
    assert r["inputs"][0]["latencies"]["L_first"]["is_proxy"]
    assert r["inputs"][1]["latencies"]["L_conv"]["value_seconds"] == 2
    proxy = report([items[0], items[5], items[7]])
    assert proxy["requests"] == [] and proxy["rates"]["goodput"] is None
    assert proxy["coverage"]["valid_first_coverage"] == .5
    assert proxy["coverage"]["fine_coverage"] == 0


def test_pair_failure():
    for broken in (fixture(), demo_bundle(1, 4) + build_run("dup", "B3-2", "blk0", .1, "treatment", 4)):
        report = analyze_ch3(broken)
        assert report["pairing"]["violations"] and report["comparisons"]["CH3-PROXY"]["n_blocks"] == 0
    data = demo_bundle(1, 4)
    data[0]["failure"] = "aborted"
    assert analyze_ch3(data)["pairing"]["violations"]
    assert analyze_ch3(data)["comparisons"]["CH3-PROXY"]["n_blocks"] == 0


def main():
    if "--hand" in sys.argv:
        for record in fixture("--duplicate" in sys.argv):
            print(json.dumps(record))
        return 0
    if "--demo-bundle" in sys.argv:
        for rec in demo_bundle():
            sys.stdout.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return 0
    print("DELEGATE-ENG-008 offline selftest (synthetic CPU only)")
    tests = [
        ("手算日志、跨会话、多请求、无反馈与窗口", test_hand),
        ("重复到达、漏终态、缺编码与开放窗口", test_reconciliation_edges),
        ("版本、质量、哈希与事件身份", test_evidence),
        ("A2-R、浏览器代理与无云请求", test_a2_and_proxy),
        ("配对缺失、重复、运行失败", test_pair_failure),
        ("六终态互斥守恒与异常分类", test_reconciliation),
        ("分位数可观测判定与强结论门控", test_quantiles_and_gate),
        ("独立重复不足拒绝强结论", test_insufficient_repeats_rejected),
        ("覆盖率/窗口/按时率/有效吞吐", test_coverage_window_rates),
        ("公平/零交付/右截尾恢复", test_fairness_zero_delivery_censoring),
        ("时钟非法与配对不一致拒绝", test_clock_and_pairing_rejection),
        ("字段依赖与连续帧不作独立重复", test_fields_and_frame_not_repeat),
    ]
    failed = [name for name, fn in tests if not _check(name, fn)]
    if failed:
        print("SELFTEST FAIL: %d item(s)" % len(failed))
        return 1
    print("SELFTEST PASS: %d/%d" % (len(tests), len(tests)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
