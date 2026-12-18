"""DELEGATE-ENG-004 离线功能校验（CPU 小型合成样本）。

默认入口和 --offline 入口都只校验协议、数据结构、事件与指标定义；
不读原始数据、不运行 GPU、不产生任何实验数值。
运行：python3 -B -m src.protocol.selftest [--offline]
"""
from dataclasses import replace
import hashlib
import os
import sys
import tempfile

from src.protocol.clock import (
    ClockDomain, Endpoint, ManualClockSource, Timestamp, clock_difference,
)
from src.protocol.events import Event, EventFactory, EventKind
from src.protocol.logger import EventLogReader, EventLogWriter
from src.protocol.ordering import (
    Decision, decide_replacement, replay_feedback,
)
from src.protocol.request import FeedbackRecord, RenderRequest
from src.protocol.states import (
    ProxyLevel, QualityState, RequestVersion, SceneState,
)
from src.protocol.terminal import (
    TerminalRecord, TerminalState, reconcile,
)
from src.metrics.counters import (
    goodput, input_coverage, jain_index, ontime_rate, proxy_terminal_count,
    terminal_counts,
)
from src.metrics.instrumentation import ListSink
from src.metrics.latency import compute_latencies, subevent_durations

_CHECKS = []


def check(cond, name):
    _CHECKS.append((bool(cond), name))
    print("%s %s" % ("PASS" if cond else "FAIL", name))


def _scene(version="v1"):
    return SceneState(version, "near_angle_stack_amplitude",
                      {"eye": [0, 0, 8]}, {"axis": "y"}, "tf-a", "L0", ("main",))


def _quality(fine=False, proxy=ProxyLevel.P2.value, w=16, h=16, step=1.0):
    return QualityState(proxy, w, h, step, "png", fine)


def _version(seq, gen=0, session="s1"):
    return RequestVersion(session, seq, gen)


def _ts(value, host="gpu0", endpoint=Endpoint.SERVER,
        domain=ClockDomain.HOST_MONOTONIC):
    return Timestamp(float(value), domain, endpoint, host)


def _req(version, scene, minq, target, request_id="r1", session="s1"):
    return RenderRequest(request_id, session, version.input_seq, "t1", scene,
                         version, minq, target, "continuous", _ts(0))


def _fb(version, scene, quality, sha="0" * 64, proxy=False, refine=False,
        request_id="r1", session_id=None, input_seq=None):
    return FeedbackRecord(
        request_id=request_id, scene_state=scene, version=version,
        quality=quality, payload_sha256=sha, produced_at=_ts(1),
        is_proxy=proxy, explicit_refinement=refine,
        session_id=session_id, input_seq=input_seq,
    )


def _term(request_id, state, value=2.0, reason="", detail=None,
          session_id=None, input_seq=None):
    return TerminalRecord(request_id, state, reason, _ts(value),
                          detail or {}, session_id, input_seq)


def _ev(kind, host, endpoint, domain, value, eid, request_id="r1",
        session_id="s1", input_seq=1, **payload):
    return Event(eid, kind, Timestamp(float(value), domain, endpoint, host),
                 request_id=request_id, session_id=session_id,
                 input_seq=input_seq, payload=payload)


def test_png():
    from src.render.png import encode_png_rgb, png_info
    rows = [[(255, 0, 0), (0, 255, 0)], [(0, 0, 255), (1, 2, 3)]]
    data = encode_png_rgb(rows, 2, 2)
    info = png_info(data)
    check(info["width"] == 2 and info["height"] == 2 and
          info["bit_depth"] == 8 and info["color_type"] == 2,
          "PNG 头合法（8-bit RGB）")
    check(len(hashlib.sha256(data).hexdigest()) == 64, "PNG 字节可计算哈希")


def test_clock():
    a = Timestamp(1.0, ClockDomain.HOST_MONOTONIC, Endpoint.SERVER, "gpu0")
    b = Timestamp(3.0, ClockDomain.HOST_MONOTONIC, Endpoint.SERVER, "gpu0")
    ok, note, level = clock_difference(a, b)
    check(ok and level == "monotonic" and b.value - a.value == 2.0,
          "同机单调时钟可安全作差")
    pa = Timestamp(1.0, ClockDomain.BROWSER_PROXY, Endpoint.CLIENT, "mac")
    pb = Timestamp(2.0, ClockDomain.BROWSER_PROXY, Endpoint.CLIENT, "mac")
    ok2, _, level2 = clock_difference(pa, pb)
    check(ok2 and level2 == "proxy", "浏览器事件标记为呈现代理时钟")
    ok3, _, _ = clock_difference(a, pa)
    check(not ok3, "跨端点/跨时钟不可直接作差")
    wa = Timestamp(1.0, ClockDomain.HOST_WALL, Endpoint.SERVER, "gpu0", "同步A")
    wb = Timestamp(2.0, ClockDomain.HOST_WALL, Endpoint.SERVER, "gpu1", "同步B")
    ok4, _, _ = clock_difference(wa, wb)
    check(not ok4, "不同主机的墙上时钟未建立可比性时拒绝相减")


def test_states():
    s = _scene()
    check(s.signature() == _scene().signature(), "K_s 签名稳定")
    try:
        _version(1, session=None)
    except ValueError:
        check(True, "拒绝空版本会话")
    else:
        check(False, "拒绝空版本会话")
    check(_version(3).compare(_version(2)) == "newer" and
          _version(2).compare(_version(3)) == "older" and
          _version(3, session="s2").compare(_version(1)) == "incomparable",
          "K_v 版本比较含不可比情况")
    hi, lo = _quality(True, w=64, h=64), _quality(False, w=8, h=8)
    check(hi.meets(lo) and not lo.meets(hi), "K_q 合格判定单向成立")


def test_terminal():
    recs = [_term("r1", TerminalState.ONTIME, 2.0),
            _term("r2", TerminalState.LATE, 2.0, "deadline_missed")]
    rep = reconcile(["r1", "r2"], recs)
    check(rep.conserved and rep.status == "conserved" and
          rep.counts["ontime"] == 1 and rep.counts["late"] == 1,
          "六终态守恒对账通过（正常排空）")

    dup_arrival = reconcile(["r1", "r1"], [_term("r1", TerminalState.ONTIME)])
    check(any("到达重复" in v for v in dup_arrival.violations) and
          dup_arrival.pending == ["r1"] and not dup_arrival.conserved and
          dup_arrival.status == "violation",
          "同一请求两次到达仅一个终态不再对账成功")

    dup = reconcile(["r1"], [_term("r1", TerminalState.ONTIME),
                             _term("r1", TerminalState.FAILED, 3.0, "other")])
    check(any("终态不互斥" in v for v in dup.violations) and
          dup.counts["ontime"] == 1 and dup.counts["failed"] == 1 and
          not dup.conserved, "重复终态被判不互斥且两类均计数")

    orphan = reconcile(["r1"], [_term("r2", TerminalState.ONTIME)])
    check(any("无对应到达" in v for v in orphan.violations) and
          not orphan.conserved, "无对应到达的终态被拒绝对账")

    miss = reconcile(["r1", "r2"], recs[:1])
    check(miss.pending == ["r2"] and miss.status == "missing_terminal" and
          not miss.conserved, "已闭合窗口遗漏终态列为 missing_terminal")

    open_window = reconcile(["r1", "r2"], recs[:1], window_closed=False)
    check(open_window.pending == ["r2"] and
          open_window.status == "window_open" and
          not open_window.violations and not open_window.conserved,
          "未闭合窗口保留 pending 但不报协议违规")


def test_ordering():
    scene = _scene()
    minq = _quality(False, ProxyLevel.P0.value, 4, 4, 2.0)
    fine = _quality(True, ProxyLevel.P3.value, 64, 64, 0.25)
    req = _req(_version(3), scene, minq,
               _quality(True, ProxyLevel.P3.value, 64, 64))
    current = _fb(_version(3), scene, fine, refine=True)
    older = _fb(_version(2), scene, fine)
    mismatch = _fb(_version(3), _scene("v2"), fine)
    low = _fb(_version(3), scene, _quality(False, ProxyLevel.P0.value, 2, 2, 4.0))

    check(decide_replacement(older, None, req, minq).decision ==
          Decision.REJECT_VERSION_DEGRADED, "乱序到达的旧版本判为版本降级")
    check(decide_replacement(mismatch, None, req, minq).decision ==
          Decision.REJECT_SCENE_MISMATCH, "K_s 不匹配被拒")
    check(decide_replacement(low, None, req, minq).decision ==
          Decision.REJECT_QUALITY_BELOW_MIN, "低质量帧不计合格")
    check(decide_replacement(current, None, req, minq).decision == Decision.ACCEPT,
          "合格精帧被接受")

    wrong = _fb(_version(3), scene, fine, request_id="rX", refine=True)
    check(decide_replacement(wrong, None, req, minq).decision ==
          Decision.REJECT_REQUEST_MISMATCH, "错误请求 ID 的反馈被拒")
    cross = _fb(_version(3, session="s2"), scene, fine, refine=True)
    check(decide_replacement(cross, None, req, minq).decision ==
          Decision.REJECT_SESSION_MISMATCH, "跨会话反馈被拒")
    future = _fb(_version(4), scene, fine, refine=True)
    check(decide_replacement(future, None, req, minq).decision ==
          Decision.REJECT_VERSION_NOT_CURRENT,
          "未对应当前输入的未来版本被拒")

    proxy = _fb(_version(3), scene, _quality(False, ProxyLevel.P2.value, 16, 16),
                proxy=True)
    check(decide_replacement(proxy, None, req, minq).decision == Decision.ACCEPT,
          "合格代理可作为首次有效反馈")
    check(decide_replacement(current, proxy, req, minq).decision == Decision.ACCEPT,
          "合法代理到精帧的精化替换保留")

    regress = _fb(_version(3), scene,
                  _quality(False, ProxyLevel.P1.value, 8, 8, 2.0))
    check(decide_replacement(regress, current, req, minq).decision ==
          Decision.REJECT_UNJUSTIFIED_REGRESSION, "同版本无理由回退被拒")
    fake_refine = _fb(_version(3), scene,
                      _quality(False, ProxyLevel.P1.value, 8, 8, 2.0),
                      refine=True)
    check(decide_replacement(fake_refine, current, req, minq).decision ==
          Decision.REJECT_UNJUSTIFIED_REGRESSION,
          "同版降质加 explicit_refinement 仍被拒")
    fake_fine = _fb(_version(3), scene,
                    _quality(True, ProxyLevel.P3.value, 16, 16, 1.0),
                    refine=True)
    downgrade = decide_replacement(fake_fine, current, req, minq)
    check(downgrade.decision == Decision.REJECT_UNJUSTIFIED_REGRESSION and
          "不能独自豁免" in downgrade.reason,
          "同版低档精帧加精化标记仍因质量回退被拒")
    check(decide_replacement(
              _fb(_version(3), scene,
                  _quality(False, ProxyLevel.P0.value, 2, 2, 4.0), refine=True),
              None, req, minq).decision == Decision.REJECT_QUALITY_BELOW_MIN,
          "标记不能豁免最低质量要求")
    flagged_proxy = _fb(_version(3), scene,
                        _quality(False, ProxyLevel.P2.value, 16, 16),
                        proxy=True, refine=True)
    check(decide_replacement(flagged_proxy, None, req, minq).decision ==
          Decision.REJECT_UNJUSTIFIED_REGRESSION,
          "代理帧不得标记为精化")

    a = replay_feedback(None, [older, current], req, minq)
    b = replay_feedback(None, [current, older], req, minq)
    check(a[-1][2].version.input_seq == 3 and b[-1][2].version.input_seq == 3 and
          not a[0][1].accepted and not b[1][1].accepted,
          "乱序回放以最新版本为最终呈现")


def test_logger():
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "events.jsonl")
        clock = ManualClockSource([1.0, 2.0], "gpu0", Endpoint.SERVER)
        with EventLogWriter(path) as w:
            w.emit(EventFactory().make(EventKind.SERVER_ARRIVAL, clock.now(), "r1", "s1", 1))
            w.emit(EventFactory().make(EventKind.SERVER_DATA_READY, clock.now(), "r1", "s1", 1))
        events = list(EventLogReader(path))
        check(len(events) == 2 and events[0].kind == EventKind.SERVER_ARRIVAL,
              "流式日志逐条追加与回读一致")


def test_volume_view_docking():
    from src.render.backend import VolumeAccessor
    vol = [[[0.0 for _ in range(6)] for _ in range(6)] for _ in range(6)]

    class _Spec:
        asset_id = "D7-original"
        spacing = "sample_index; spacing=(1,1,1)"

    class _View:
        loaded = True
        field_names = ("near_angle_stack_amplitude",)
        arrays = {"near_angle_stack_amplitude": vol}
        meta = {"near_angle_stack_amplitude": {"kind": "continuous"}}
        spec = _Spec()

    acc = VolumeAccessor.from_volume_view(_View())
    check(acc.shape_zyx() == (6, 6, 6) and
          acc.field_name == "near_angle_stack_amplitude" and
          acc.field_kind == "continuous" and acc.spacing_zyx == (1.0, 1.0, 1.0),
          "VolumeAccessor 与 ENG-003 VolumeView 字段对接")
    _View.loaded = False
    try:
        VolumeAccessor.from_volume_view(_View())
        ok = False
    except ValueError:
        ok = True
    check(ok, "未 load 的 VolumeView 被拒绝，不触发隐式读原始数据")


def test_render_pipeline():
    from src.render.backend import (
        Camera, RealBackendAdapter, SyntheticRaycastBackend, VolumeAccessor,
        verify_backend_contract,
    )
    from src.render.pipeline import render_to_png
    from src.render.png import png_info
    vol = [[[float((z + y + x) % 5) / 4.0 for x in range(6)]
            for y in range(6)] for z in range(6)]
    accessor = VolumeAccessor(vol, (1.0, 1.0, 1.0), asset_id="synthetic")
    backend = RealBackendAdapter(SyntheticRaycastBackend())
    check(verify_backend_contract(backend.backend) == [] and
          backend.descriptor.offline_only and not backend.descriptor.verified_on_gpu,
          "真实后端契约校验通过且离线后端标记未上机")
    scene = _scene()
    req = _req(_version(1), scene, _quality(False, ProxyLevel.P0.value, 4, 4),
               _quality(True, ProxyLevel.P3.value, 8, 8))
    sink = ListSink()
    clock = ManualClockSource([0.0, 1.0, 2.0, 3.0, 4.0], "gpu0", Endpoint.SERVER)
    out = render_to_png(backend, accessor, Camera(), _quality(False, w=8, h=8),
                        req, clock, sink)
    info = png_info(out.png_bytes)
    check(info["width"] == 8 and info["height"] == 8 and len(sink.events) == 5,
          "合成后端产出合法 PNG 并埋 5 个服务端事件")
    check(out.scene_signature == scene.signature() and out.version_key == req.version.key(),
          "渲染输出携带 K_s/K_v 关联")


def example_events():
    """供 B1/B2/B4 联查端点的合成事件，禁止写入实测画像。"""
    dom = ClockDomain.HOST_MONOTONIC
    proxy = ClockDomain.BROWSER_PROXY
    events = [
        _ev(EventKind.CLIENT_INPUT, "mac", Endpoint.CLIENT, proxy, 0.0, "e0"),
        _ev(EventKind.SERVER_ARRIVAL, "gpu0", Endpoint.SERVER, dom, 1.0, "e1"),
        _ev(EventKind.SERVER_QUEUE_EXIT, "gpu0", Endpoint.SERVER, dom, 3.0, "e2"),
        _ev(EventKind.SERVER_ENCODE_DONE, "gpu0", Endpoint.SERVER, dom, 9.0, "e3"),
        _ev(EventKind.SERVER_DATA_READY, "gpu0", Endpoint.SERVER, dom, 11.0, "e4"),
        _ev(EventKind.CLIENT_PROXY_QUALIFIED, "mac", Endpoint.CLIENT, proxy, 3.0, "e5"),
        _ev(EventKind.CLIENT_FINE_PRESENTED, "mac", Endpoint.CLIENT, proxy, 4.0, "e6"),
        _ev(EventKind.CLIENT_INPUT, "mac", Endpoint.CLIENT, proxy, 5.0, "e7", None, input_seq=2),
        _ev(EventKind.CLIENT_CONVERGED, "mac", Endpoint.CLIENT, proxy, 7.0, "e8", "r2",
            input_seq=2, stable=True, target_met=True),
    ]
    events.append(_ev(EventKind.CLIENT_VALID_FIRST, "mac", Endpoint.CLIENT, proxy,
                      3.5, "e9", source_event_id="e5", source="proxy"))
    return events


def test_metrics():
    dom = ClockDomain.HOST_MONOTONIC
    proxy = ClockDomain.BROWSER_PROXY
    events = example_events()
    rep = compute_latencies(events, "r1").metrics
    check(abs(rep["L_srv"].value_seconds - 8.0) < 1e-9 and
          rep["L_srv"].end_event_id == "e3" and
          abs(rep["W"].value_seconds - 2.0) < 1e-9 and
          abs(rep["S"].value_seconds - 6.0) < 1e-9,
          "服务端 L_srv/W/S 以编码完成为终点且可独立计算")
    check(abs(rep["L_first"].value_seconds - 3.0) < 1e-9 and rep["L_first"].is_proxy
          and rep["L_first"].end_event_id == "e5" and "无法核实" not in rep["L_first"].note,
          "L_first 取最早合格代理并标注代理时钟")
    check(abs(rep["L_fine"].value_seconds - 4.0) < 1e-9, "L_fine 独立可计算")
    conv = compute_latencies(reversed(events), "r2").metrics["L_conv"]
    check(rep["L_conv"].value_seconds is None and conv.value_seconds == 2.0, "L_conv 按末次输入独立可计算")

    isolated = [replace(e, payload={"source": "proxy"})
                if e.kind == EventKind.SERVER_ENCODE_DONE else e for e in events]
    check(compute_latencies(isolated, "r1").metrics["L_srv"].value_seconds is None
          and not any("server_encode_done" in d["name"] for d in subevent_durations(isolated, "r1"))
          and input_coverage(isolated).cloud_fine_done_hits == 0,
          "代理冒充编码完成时，时延、分项和云端覆盖统一排除")
    incomparable = [
        _ev(EventKind.SERVER_ARRIVAL, "gpu0", Endpoint.SERVER, dom, 1.0, "x0"),
        _ev(EventKind.SERVER_ENCODE_DONE, "gpu1", Endpoint.SERVER, dom, 9.0, "x1"),
    ]
    bad = compute_latencies(incomparable, "r1").metrics["L_srv"]
    check(bad.value_seconds is None and bad.status == "clock_incomparable",
          "不同主机的编码完成事件不与到达相减")

    cross_candidates = [
        _ev(EventKind.CLIENT_INPUT, "mac", Endpoint.CLIENT, proxy, 0.0, "c0"),
        _ev(EventKind.CLIENT_FINE_PRESENTED, "gpu0", Endpoint.SERVER, dom,
            1.0, "c1"),
        _ev(EventKind.CLIENT_PROXY_QUALIFIED, "mac", Endpoint.CLIENT, proxy,
            3.0, "c2"),
    ]
    first = compute_latencies(cross_candidates, "r1").metrics["L_first"]
    check(first.value_seconds == 3.0 and first.end_event_id == "c2" and
          first.is_proxy, "跨时钟候选不阻塞同域首次有效反馈")

    counts = terminal_counts([
        _term("r-" + s.value, s, 1.0) for s in TerminalState])
    check(counts["arrival"] == 6 and abs(ontime_rate(counts) - 1.0 / 6.0) < 1e-9,
          "六类终态计数与按时率口径一致")
    check(goodput(counts, 10.0) is not None and goodput(counts, 10.0, True) is None,
          "有效吞吐排除纯代理反馈")
    check(abs(jain_index([1, 1, 1]) - 1.0) < 1e-9 and jain_index([0, 0]) is None,
          "Jain 指数零分母返回 None")


def test_coverage():
    proxy = ClockDomain.BROWSER_PROXY
    dom = ClockDomain.HOST_MONOTONIC
    events = [
        _ev(EventKind.CLIENT_INPUT, "mac", Endpoint.CLIENT, proxy, 0.0, "i1",
            request_id=None, input_seq=1),
        _ev(EventKind.CLIENT_PROXY_QUALIFIED, "mac", Endpoint.CLIENT, proxy, 1.0,
            "p1", request_id=None, input_seq=1),
        _ev(EventKind.CLIENT_INPUT, "mac", Endpoint.CLIENT, proxy, 2.0, "i2",
            request_id=None, input_seq=2),
        _ev(EventKind.CLIENT_INPUT, "mac", Endpoint.CLIENT, proxy, 3.0, "i3",
            request_id=None, input_seq=3),
        _ev(EventKind.UPLINK_SENT, "mac", Endpoint.CLIENT, proxy, 3.2, "u3",
            request_id="r3", input_seq=3),
        _ev(EventKind.SERVER_ENCODE_DONE, "gpu0", Endpoint.SERVER, dom, 4.0, "s3",
            request_id="r3", input_seq=3),
        _ev(EventKind.CLIENT_FINE_PRESENTED, "mac", Endpoint.CLIENT, proxy, 5.0,
            "f3", request_id="r3", input_seq=3),
    ]
    cov = input_coverage(events)
    check(cov.inputs == 3 and cov.valid_first_hits == 2 and cov.fine_hits == 1 and
          cov.proxy_only_hits == 1 and cov.cloud_request_hits == 1 and
          cov.cloud_fine_done_hits == 1 and abs(cov.fine_coverage - 1.0 / 3.0) < 1e-9,
          "缺反馈保留输入分母，纯代理不计云端完成")

    recs = [_term("rp", TerminalState.ONTIME, 1.0,
                  detail={"source": "proxy"}),
            _term("rc", TerminalState.ONTIME, 2.0)]
    check(terminal_counts(recs)["arrival"] == 1 and
          proxy_terminal_count(recs) == 1,
          "代理终态单独登记，不并入云端请求守恒")


def test_association():
    k = EventKind
    a = _ev(k.CLIENT_INPUT, "mac", Endpoint.CLIENT, ClockDomain.HOST_MONOTONIC,
            1, "a", None, input_seq=1)
    b = replace(a, event_id="b", input_seq=2, timestamp=replace(a.timestamp, value=2))
    fine = replace(b, event_id="f", kind=k.CLIENT_FINE_PRESENTED,
                   timestamp=replace(b.timestamp, value=3), request_id="r")
    other = replace(b, event_id="c", session_id="other")
    rows = [fine, b, other, a]
    check(compute_latencies(rows, input_key=("s1", 1)).metrics["L_fine"].status == "missing_event"
          and compute_latencies(rows, "r").metrics["L_fine"].value_seconds == 1
          and compute_latencies(rows, input_key=("other", 2)).metrics["L_first"].value_seconds is None
          and input_coverage(rows).fine_coverage == 1 / 3,
          "无请求输入与同序号跨会话隔离，乱序甲缺失、乙为 1，分母保留")
    second = replace(fine, request_id="q", event_id="q", timestamp=replace(b.timestamp, value=8))
    proxy = replace(b, kind=k.CLIENT_PROXY_QUALIFIED, event_id="p")
    multi = [b, second, fine, proxy]
    for stream in (rows, multi):
        try:
            compute_latencies(stream)
        except ValueError:
            check(True, "未指定对象时拒绝歧义")
        else:
            check(False, "未指定对象时拒绝歧义")
    m = compute_latencies(multi, "q").metrics
    check(m["L_first"].end_event_id == "p" and m["L_fine"].value_seconds == 6
          and compute_latencies(multi, "r").metrics["L_fine"].value_seconds == 1,
          "同输入独立请求，保留无请求代理")
    arrival = _ev(k.SERVER_ARRIVAL, "srv", Endpoint.SERVER, ClockDomain.HOST_MONOTONIC,
                  1, "ar", "r", input_seq=2)
    done = replace(arrival, kind=k.SERVER_ENCODE_DONE, event_id="dq", request_id="q",
                   timestamp=replace(arrival.timestamp, value=4))
    check(all(compute_latencies([arrival, done], rid).metrics["L_srv"].value_seconds is None
              for rid in ("r", "q")), "跨请求不拼接到达与编码")
    marker = replace(fine, kind=k.CLIENT_VALID_FIRST, event_id="m",
                     payload={"source_event_id": "f"}, timestamp=replace(b.timestamp, host="x"))
    late = replace(second, request_id="r")
    m = compute_latencies([b, marker, late, fine]).metrics
    check(m["L_first"].end_event_id == m["L_fine"].end_event_id == "f"
          and input_coverage([b, marker]).valid_first_hits == 0,
          "不可比标记不能遮蔽早帧或单独计覆盖")
    stable = replace(fine, kind=k.CLIENT_CONVERGED, event_id="s",
                     payload={"stable": False, "target_met": True})
    check(all(compute_latencies([b, replace(stable, payload=payload)]).metrics["L_conv"].value_seconds
              is None for payload in (stable.payload, {}, {"stable": True, "target_met": False},
                                       {"stable": True, "target_met": True, "qualified": False})),
          "稳定或目标质量缺证、未达标时不计收敛")
    logical = [replace(e, timestamp=replace(e.timestamp, domain=ClockDomain.LOGICAL))
               for e in (b, fine)]
    check(compute_latencies(logical).metrics["L_fine"].status == "clock_incomparable"
          and not replace(b.timestamp, domain=ClockDomain.HOST_WALL).cross_machine_comparable,
          "逻辑序号不写秒，墙钟不自动跨机可比")


def run_protocol_checks():
    test_clock()
    test_states()
    test_terminal()
    test_ordering()
    test_logger()
    test_metrics()
    test_coverage()
    test_association()
    from .test_identity import run
    run(check)


def main(argv=None):
    _CHECKS.clear()
    args = list(sys.argv[1:] if argv is None else argv)
    if "--offline" in args:
        run_protocol_checks()
    else:
        test_png()
        run_protocol_checks()
        test_volume_view_docking()
        test_render_pipeline()
    failed = [n for ok, n in _CHECKS if not ok]
    print("\n%d/%d passed" % (len(_CHECKS) - len(failed), len(_CHECKS)))
    if failed:
        print("FAILED: " + ", ".join(failed))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
