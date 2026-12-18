"""DELEGATE-ENG-006 离线功能自检：仅 CPU、小型合成样本。

所有标定数值、显存字节均为合成测试值，仅用于验证接口与控制流，
不是实验数值，不写入任何实验/审计/标定文件；不操作 GPU、不读原始数据。
运行（仓库根）：python -m scripts.ch4.selftest
"""
import sys
from dataclasses import replace
from unittest import TestCase

from src.cost_model import (CalibrationError, CalibrationScope, ResourceAvailability,
                            CalibrationStore, CostPhase, DecisionWeights, HState,
                            PhasedCostModel, PlacementCandidate, ReloadStore,
                            SERVICE_PHASES, UncalibratedError)
from src.pool import (CapacityInfeasibleError, GpuCapacity, GpuPool, GpuWorker,
                      PoolError, QueuedTask, ResourceKind, ResourceObject,
                      ResourceRequirement, ResourceSet, TaskResourceSpec,
                      build_co_residency_matrix, check_capacity, classify_state,
                      plan_residency, Workspace)
from src.pool.errors import ClockError
from src.protocol.clock import (ClockDomain, Endpoint, ManualClockSource, Timestamp)
from src.protocol.request import RenderRequest
from src.protocol.states import QualityState, RequestVersion, SceneState
from src.protocol.terminal import TerminalState

SRC = "synthetic-unit-test-only"  # 全程来源标记：证明是合成校验样本


def _ts(v, domain=ClockDomain.HOST_MONOTONIC, host="server",
        endpoint=Endpoint.SERVER):
    return Timestamp(float(v), domain, endpoint, host, note=SRC)


def _request(rid, now, deadline=None, deadline_domain=ClockDomain.HOST_MONOTONIC):
    scene = SceneState("dv-1", "vp", {"cam": 0}, None, "tf-0", "L0", ())
    qmin = QualityState("P0", 64, 64, 2.0, "png", False)
    qtar = QualityState("P2", 128, 128, 1.0, "png", True)
    ver = RequestVersion("sess-1", 1, 0)
    return RenderRequest(rid, "sess-1", 1, "tenant-A", scene, ver, qmin, qtar,
                         "active", now, deadline=deadline)


def _scope(gpu="gpu0"):
    return CalibrationScope("unit-" + gpu, "asset", "batch", True)


def _observed(gpu="gpu0"):
    return dict(scope=_scope(gpu), completed=True, expired=False)


def _model(min_samples=2):
    cs = CalibrationStore(min_samples=min_samples)
    means = {"gpu0": (1.0, 2.0, 1.0, 1.0),   # 合计 5
             "gpu1": (2.0, 5.0, 1.0, 1.0)}   # 合计 9
    for gpu, values in means.items():
        for phase, value in zip(SERVICE_PHASES, values):
            for i in range(min_samples):
                cs.add(gpu, HState.H0, phase.value, value,
                       "%s-%s-%d" % (gpu, phase.value, i), SRC, **_observed(gpu))
    return PhasedCostModel(cs, ReloadStore())


def _caps():
    return [GpuCapacity("gpu0", 101000, 1000, SRC, "synthetic", "unit-gpu0"),
            GpuCapacity("gpu1", 101000, 1000, SRC, "synthetic", "unit-gpu1")]


def _obj(key, version="v1", size=10, seq=0):
    return ResourceObject(key, ResourceKind.VOLUME_FIELD, size, version, SRC, seq)


def _req(key, version="v1", size=10):
    return ResourceRequirement(key, ResourceKind.VOLUME_FIELD, size, version, SRC)


def _spec(*reqs):
    return TaskResourceSpec("asset", tuple(reqs), (), (), "batch")


def _check(name, fn):
    try:
        fn()
        print("PASS  " + name)
        return True
    except Exception as exc:  # noqa: BLE001 - 自检需要报告任意失败
        print("FAIL  %s : %s: %s" % (name, type(exc).__name__, exc))
        return False


def test_shared_memory_and_capacity():
    rs = ResourceSet().add(_obj("shared", size=10)).add(_obj("shared", size=10))
    assert rs.bytes() == 10, rs.bytes()  # 共享对象只计一次
    rs.add(_obj("other", size=5))
    assert rs.bytes() == 15
    cap = GpuCapacity("gpu0", 1000, 100, SRC, "synthetic", "unit-gpu0")
    ok = check_capacity(cap, rs, ())
    assert ok.feasible and ok.total_bytes == 115, ok.to_dict()
    tight = GpuCapacity("gpu0", 110, 100, SRC, "synthetic", "unit-gpu0")
    assert not check_capacity(tight, rs, ()).feasible
    # 人为上限被拒绝：物理容量只能来自实测输入
    try:
        GpuCapacity("gpu1", 0, 1, SRC)
    except PoolError:
        pass
    else:
        raise AssertionError("非法物理容量未被拒绝")


def test_hstate_machine():
    resident = ResourceSet().add(_obj("v", "v1", 10, 1)).add(_obj("old", "v1", 10, 0))
    roomy = GpuCapacity("gpu0", 130, 100, SRC, "synthetic", "unit-gpu0")
    tight = GpuCapacity("gpu0", 110, 100, SRC, "synthetic", "unit-gpu0")
    assert classify_state(resident, [_req("v", "v1")], (), roomy) == HState.H0
    assert classify_state(resident, [_req("v", "v2")], (), roomy) == HState.H1
    assert classify_state(resident, [_req("w")], (), roomy) == HState.H2
    plan3 = plan_residency(resident, [_req("w", size=20)], (), tight)
    assert plan3.h_state == HState.H3 and not plan3.feasible, plan3.to_dict()
    assert "old" in plan3.evicted_keys  # LRU 驱逐只依据已记录访问序号


def test_fail_closed_uncalibrated():
    empty = PhasedCostModel(CalibrationStore(min_samples=1), ReloadStore())
    try:
        empty.service("gpu0", HState.H0, _scope())
    except UncalibratedError:
        pass
    else:
        raise AssertionError("未标定服务预测未拒绝")
    # 样本不足同样拒绝
    short = CalibrationStore(min_samples=3)
    short.add("gpu0", HState.H0, CostPhase.RENDER.value, 1.0, "s1", SRC, **_observed())
    try:
        short.require("gpu0", HState.H0, CostPhase.RENDER.value, _scope())
    except UncalibratedError:
        pass
    else:
        raise AssertionError("样本不足未拒绝")
    # 决策无候选可预测时必须整体失败关闭
    clock = ManualClockSource([10.0], "server", Endpoint.SERVER)
    pool = GpuPool.two_card(_caps(), empty, DecisionWeights(), clock)
    try:
        pool.plan(_request("r0", _ts(10.0)), _spec(_req("v")))
    except UncalibratedError:
        pass
    else:
        raise AssertionError("未标定放置决策未拒绝")


def test_staged_cost_wait_service_separation():
    model = _model()
    clock = ManualClockSource([10.0], "server", Endpoint.SERVER)
    residents = {"gpu0": ResourceSet().add(_obj("v")),
                 "gpu1": ResourceSet().add(_obj("v"))}
    pool = GpuPool.two_card(_caps(), model, DecisionWeights(0.0, 0.0),
                            clock, residents)
    spec = _spec(_req("v"))
    d1 = pool.plan(_request("r1", _ts(10.0)), spec)
    assert d1.selected_gpu_id == "gpu0", d1.to_dict()
    e0 = {e.gpu_id: e for e in d1.result.estimates}
    assert e0["gpu0"].service.total == 5.0 and e0["gpu1"].service.total == 9.0
    assert e0["gpu0"].wait == 0.0 and e0["gpu0"].service.source == "synthetic"
    # 在 gpu1 放入一项前序任务：等待由队列状态现算，服务仍为标定值
    pool.by_id["gpu1"].queue.enqueue(QueuedTask("q1", _ts(9.0), "gpu1", HState.H0, _scope("gpu1")))
    d2 = pool.plan(_request("r2", _ts(10.0)), spec)
    e1 = {e.gpu_id: e for e in d2.result.estimates}
    assert e1["gpu1"].wait == 9.0 and e1["gpu1"].service.total == 9.0
    assert e1["gpu1"].finish_offset == 18.0, e1["gpu1"].to_dict()
    assert e1["gpu0"].wait == 0.0  # 等待不串卡


def test_reload_estimate_and_ablation():
    model = _model()
    cand = PlacementCandidate("gpu0", HState.H0, evicted_asset_keys=("old",), scope=_scope())
    try:
        model.estimate(cand, DecisionWeights(lambda_reload=1.0, mu_deadline=0.0))
    except UncalibratedError:
        pass
    else:
        raise AssertionError("重载未标定却给出预测")
    for i in range(3):
        model.reload.add("gpu0", "old", 4.0, 0.5, "rl-%d" % i, SRC, **_observed())
    est = model.estimate(cand, DecisionWeights(1.0, 0.0))
    assert est.reload == 2.0 and est.objective == 7.0, est.to_dict()
    off = model.estimate(cand, DecisionWeights(0.0, 0.0))
    assert off.reload == 0.0 and off.objective == 5.0  # λ=0 消融


def test_deadline_clock_guard():
    model = _model()
    clock = ManualClockSource([10.0], "server", Endpoint.SERVER)
    pool = GpuPool.two_card(_caps(), model, DecisionWeights(), clock)
    bad = _request("r3", _ts(10.0), deadline=_ts(100.0,
                   domain=ClockDomain.BROWSER_PROXY))
    try:
        pool.plan(bad, _spec(_req("v")))
    except ClockError:
        pass
    else:
        raise AssertionError("跨时钟域截止期未被拒绝")


def test_terminals_and_reconciliation():
    model = _model()
    clock = ManualClockSource([10.0, 12.0], "server", Endpoint.SERVER)
    residents = {"gpu0": ResourceSet().add(_obj("v")),
                 "gpu1": ResourceSet().add(_obj("v"))}
    pool = GpuPool.two_card(_caps(), model, DecisionWeights(), clock, residents)
    r1 = _request("r1", _ts(10.0), deadline=_ts(100.0))
    d = pool.plan(r1, _spec(_req("v")))
    pool.admit(d, _spec(_req("v")))
    pool.by_id[d.selected_gpu_id].start_next()
    rec1 = pool.complete("r1", _ts(50.0), r1)
    assert rec1.state == TerminalState.ONTIME, rec1.to_dict()
    rec2 = pool.reject("r2", "capacity_infeasible", _ts(12.0))
    assert rec2.state == TerminalState.REJECTED
    report = pool.reconcile(["r1", "r2"])
    assert report.conserved and report.counts["ontime"] == 1 \
        and report.counts["rejected"] == 1, report.to_dict()


def test_co_residency_matrix():
    resident = ResourceSet().add(_obj("shared", size=10))
    cap = GpuCapacity("gpu0", 200, 100, SRC, "synthetic", "unit-gpu0")
    dup = _spec(_req("shared", size=10), _req("shared", size=10))
    plan = plan_residency(resident, dup.required, (), cap)
    assert plan.post_set.bytes() == 10  # 重复要求同一共享 key 不重计
    items = [("only-shared", _spec(_req("shared", size=10))),
             ("plus-new", _spec(_req("new", size=20)))]
    rows = build_co_residency_matrix(items, resident, cap)
    assert rows[0].resident_bytes == 10 and rows[0].extra_peak_bytes == 10
    assert rows[1].resident_bytes == 30 and rows[1].extra_peak_bytes == 30


def test_residency_invariants():
    raises = TestCase().assertRaises
    c = replace(_caps()[0], physical_bytes=110, base_bytes=100)
    v = _obj("v")
    r = ResourceSet().add(v)
    tf = ResourceRequirement("tf", ResourceKind.TRANSFER_FUNCTION, 1, "a", SRC)
    p = plan_residency(r, (_req("v"), tf), (), _caps()[0])
    assert p.h_state == HState.H1 and p.added_keys == ("tf",)
    change = plan_residency(p.post_set, (_req("v"), replace(tf, version="b")), (), _caps()[0])
    assert change.h_state == HState.H1 and change.updated_keys == ("tf",)
    assert change.post_set.get("v") is v and p.post_set.get("tf").version == "a"
    p = plan_residency(r, (_req("new"),), (), c)
    assert p.feasible and p.h_state == HState.H3 and p.evicted_keys == ("v",)
    blocked = plan_residency(r, (_req("new"),), (), c, protected=("v",))
    assert not blocked.feasible and not blocked.evicted_keys and r.get("v") is v
    w = Workspace("work", 1, SRC)
    p = plan_residency(r, (_req("v"),), (w, w), c)
    assert not p.feasible and p.check.workspace_bytes == 1 and p.post_set.keys() == ("v",)
    raises(PoolError, check_capacity, c, r, [Workspace("v", 10, SRC)])
    raises(PoolError, plan_residency, r, (_req("v", size=20),), (), c)
    raises(PoolError, replace, c, status="recorded_unverified")
    for obj, labels in ((c, ("gpu_id", "device_id", "source")),
                        (v, ("key", "source")), (w, ("key", "source"))):
        for label in labels:
            for invalid in (" ", None, 1):
                raises(PoolError, replace, obj, **{label: invalid})
    hit = replace(_req("v"), source="")
    original = plan_residency(r, (hit,), (), c).post_set.get("v")
    assert original is v and original.source == SRC
    raises(PoolError, plan_residency, ResourceSet(), (hit,), (), c)


def test_isolated_commit_and_retry():
    raises = TestCase().assertRaises
    pool = GpuPool.two_card(_caps(), _model(), DecisionWeights(),
                            ManualClockSource([10], "server", Endpoint.SERVER),
                            {g: ResourceSet().add(_obj("v")) for g in ("gpu0", "gpu1")})
    first, other = pool.workers
    before = pool.snapshot()
    request = _request("retry", _ts(10))
    for _ in range(2):
        raises(UncalibratedError, pool.plan, request, _spec(_req("new")))
    raises(CapacityInfeasibleError, pool.plan, request, _spec(_req("new", size=110000)))
    spec = _spec(_req("v"))
    _, _, plans, candidates = pool.candidates(request, spec)
    assert before == pool.snapshot() and len(candidates) == 2
    assert plans["gpu0"].post_set is not first.resident
    old = first.resident
    decision = pool.plan(request, spec)
    assert first.resident is old and decision.selected_gpu_id == first.gpu_id
    raises(PoolError, pool.admit, decision, _spec(_req("new")))
    pool.admit(decision, spec)
    assert first.resident is not old and first.queue.ids() == ("retry",)
    assert other.snapshot() == before["workers"][1]
    stale = _spec(_req("v", "v2"))
    assert not first.preview(stale).feasible
    assert first.start_next().request_id == request.request_id
    assert not first.preview(stale).feasible
    raises(UncalibratedError, pool.candidates, request, spec)
    first.finish(request.request_id)
    assert first.preview(stale).feasible and not first.queue.ids()


def test_calibration_identity():
    raises = TestCase().assertRaises
    cs = CalibrationStore(1)
    sample = dict(vars(_scope()), source=SRC, sample_id="frame", value=0,
                  completed=True, expired=False)
    def load(*rows):
        cs.import_mapping({"gpu0": {"H0": {"setup": rows}}})

    for wrong in (dict(source=" "), dict(completed=False), dict(expired=True),
                  dict(sample_id=None), dict(synthetic=None), dict(revision="")):
        raises(CalibrationError, load, sample, dict(sample, **wrong))
        assert not cs.summary()["rows"]
    load(sample)
    raises(CalibrationError, load, sample)
    assert cs.is_calibrated("gpu0", "H0", "setup", _scope())
    model = _model()
    for wrong in (dict(device_id="other"), dict(crop_id="other"),
                  dict(revision="old"), dict(synthetic=False)):
        raises(UncalibratedError, model.service, "gpu0", HState.H0, replace(_scope(), **wrong))
    c = PlacementCandidate("gpu0", HState.H0, scope=_scope())
    other = replace(c, gpu_id="gpu1", scope=replace(_scope("gpu1"), synthetic=False))
    raises(UncalibratedError, model.decide, (c, other), DecisionWeights())
    assert model.estimate(c, DecisionWeights()).service.scope == _scope()
    for wrong in (dict(completed=False), dict(expired=True), dict(source="")):
        row = dict(sample, reload_seconds=0, reuse_probability=0, **wrong)
        raises(CalibrationError, model.reload.import_mapping, {"gpu0": {"v": [row]}})
    assert not model.reload.summary()["rows"]


def test_overlap():
    model = _model()
    c = PlacementCandidate("gpu0", HState.H0, (HState.H0,), scope=_scope(),
                           queued_scopes=(_scope(),))
    weights = DecisionWeights(0, 0)
    serial = model.estimate(c, weights)
    p = serial.service.phases
    gpu = p.setup + p.render + p.readback
    assert serial.wait == p.total and serial.finish_offset == 2 * p.total
    overlap = model.estimate(replace(c, availability=ResourceAvailability(0, 0, SRC)), weights)
    assert overlap.wait == gpu
    assert overlap.finish_offset == max(2 * gpu, p.total) + p.encode < serial.finish_offset
    busy = model.estimate(replace(c, availability=ResourceAvailability(0, 2 * p.total, SRC)), weights)
    assert busy.finish_offset == 2 * p.total + 2 * p.encode
    TestCase().assertRaises(UncalibratedError, ResourceAvailability, 0, 0, "")


def main():
    print("DELEGATE-ENG-006 offline selftest (synthetic CPU only)")
    tests = [
        ("H1 传递函数 / H3 合法驱逐 / 工作区与保护集", test_residency_invariants),
        ("候选只读 / 目标提交 / 无可行卡 / 缺测重试", test_isolated_commit_and_retry),
        ("设备、裁剪、批次、完成状态与来源隔离", test_calibration_identity),
        ("串行与编码重叠 / 独立资源可用时刻", test_overlap),
        ("共享资源去重 / 真实容量检查（无人为上限）", test_shared_memory_and_capacity),
        ("H0-H3 驻留状态机 / LRU 驱逐", test_hstate_machine),
        ("未标定与样本不足拒绝预测", test_fail_closed_uncalibrated),
        ("分阶段代价 / 等待与服务分离", test_staged_cost_wait_service_separation),
        ("重载估计与 λ=0 消融 / 未标定拒绝", test_reload_estimate_and_ablation),
        ("截止期时钟域保护", test_deadline_clock_guard),
        ("终态记录与守恒对账", test_terminals_and_reconciliation),
        ("共驻可行性矩阵 / 共享不重计", test_co_residency_matrix),
    ]
    failed = [name for name, fn in tests if not _check(name, fn)]
    if failed:
        print("SELFTEST FAIL: %d item(s)" % len(failed))
        return 1
    print("SELFTEST PASS: %d/%d" % (len(tests), len(tests)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
