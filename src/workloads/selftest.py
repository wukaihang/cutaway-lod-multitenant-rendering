"""W1–W6 离线功能自检（CPU 小型合成样本，不产生实验数值）。

运行：python -m src.workloads.selftest
只检查规范一致性、确定性、配对可复用性与时间来源校验，不读原始数据、不运行 GPU。
"""
import sys

from .generator import deadline_offset_seconds, generate, materialize
from .spec import (D7_EXTENSION_DISABLED, PRESSURE_LEVELS, TASK_BINDINGS,
                   TENANT_SCALES, WORKLOADS)

_CHECKS = []


def check(ok, name):
    _CHECKS.append((bool(ok), name))


def test_bindings():
    check(set(WORKLOADS) == {"W1", "W2", "W3", "W4", "W5", "W6"},
          "W1–W6 全部定义")
    check(all(w.frozen and w.code in WORKLOADS for w in WORKLOADS.values()),
          "六项工作负载均标记冻结")
    check(TASK_BINDINGS["T2"].assets == ("D4",), "T2 固定 D4")
    check(TASK_BINDINGS["T5"].layout in ("L1", "L2") and
          len(TASK_BINDINGS["T5"].view_set) > 1 and
          len(TASK_BINDINGS["T5"].assets) > 1, "T5 为多对象/多视图组合")
    check(D7_EXTENSION_DISABLED and TASK_BINDINGS["T4"].assets == ("D7-original",),
          "D7 仅原裁剪，扩展禁用")
    check(PRESSURE_LEVELS == (0.50, 0.85, 1.15), "压力档与顶层设计 §7.4 一致")
    check(TENANT_SCALES == (1, 2, 5, 10, 20, 30), "租户规模集合一致")


def test_determinism_and_pairing():
    a = generate(WORKLOADS["W5"], pressure_level=0.85)
    b = generate(WORKLOADS["W5"], pressure_level=0.85)
    check([x.to_dict() for x in a] == [x.to_dict() for x in b],
          "同种子到达流逐条确定性")
    snapshot = [x.to_dict() for x in a]
    _ = generate(WORKLOADS["W1"])
    check([x.to_dict() for x in a] == snapshot,
          "生成另一工作负载不污染已有到达流（配对可复用）")
    check({x.task_class for x in generate(WORKLOADS["W1"])} == {"T2"},
          "W1 为同构任务")
    check({x.asset_override for x in generate(WORKLOADS["W5"])} >=
          set(WORKLOADS["W5"].hotspot_assets), "W5 覆盖全部真实热点测区")
    check(any(x.arrival_tick == max(y.arrival_tick for y in generate(WORKLOADS["W3"]))
              for x in generate(WORKLOADS["W3"])), "W3 突发流可生成")


def test_materialize():
    a = generate(WORKLOADS["W4"], pressure_level=0.85, seed=1)[:3]
    try:
        materialize(a, 1.0, "")
        check(False, "无来源时间尺度被拒绝")
    except ValueError:
        check(True, "无来源时间尺度被拒绝")
    reqs = materialize(a, 0.5, "synthetic_selftest_only")
    check(len(reqs) == 3 and all(r.created_at.domain.value == "logical"
                                 for r in reqs), "物化后时间戳为 LOGICAL 域")
    check(all(r.service_hint["time_source"] == "synthetic_selftest_only"
              for r in reqs), "每条请求携带时间尺度来源")
    check(all(r.scene_state.layout == "L1" and len(r.scene_state.view_set) == 3
              for r in reqs), "W4 的 T5 请求携带多视图布局")
    check(deadline_offset_seconds(a[0], a[0].arrival_tick, 0.5,
                                  "synthetic_selftest_only") == 12.0,
          "截止期偏移由逻辑 tick 与带来源尺度换算")


def main():
    test_bindings()
    test_determinism_and_pairing()
    test_materialize()
    failed = [n for ok, n in _CHECKS if not ok]
    print("%d/%d passed" % (len(_CHECKS) - len(failed), len(_CHECKS)))
    if failed:
        print("FAILED: " + ", ".join(failed))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
