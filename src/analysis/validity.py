"""输入充分性与强结论门控（设计 §8.4）。

预注册条件任一不满足即拒绝强结论：终态未守恒、配对不一致、独立重复不足、
主终点分位数仅描述性、时钟非法、零分母未登记、统计单元不是独立运行。
"""
from dataclasses import dataclass, field
from typing import Dict, List


@dataclass
class ConclusionGate:
    allowed: bool
    checks: Dict[str, bool] = field(default_factory=dict)
    reasons: List[str] = field(default_factory=list)

    def to_dict(self):
        return {
            "strong_conclusion_allowed": self.allowed,
            "checks": self.checks,
            "reasons": self.reasons,
        }


def assess(report, config):
    vcfg = config.get("validity", {})
    min_repeats = int(vcfg.get("min_independent_repeats", 3))
    primary_metric = vcfg.get("primary_metric", "L_first")
    primary_q = vcfg.get("primary_quantile", "p95")

    checks = {}
    reasons = []
    runs = report.get("runs", [])

    checks["fields_complete"] = bool(
        report.get("field_validation", {}).get("ok", False))
    if not checks["fields_complete"]:
        reasons.append("字段依赖清单未满足，缺少必要字段，拒绝强结论")

    checks["has_runs"] = len(runs) > 0
    if not checks["has_runs"]:
        reasons.append("无运行记录")

    checks["every_run_has_metadata"] = all(
        r.get("has_metadata", False) for r in runs) and bool(runs)
    if not checks["every_run_has_metadata"]:
        reasons.append("存在无元数据的孤立记录，无法确认独立运行块")

    checks["unit_is_independent_run"] = bool(report.get("unit_is_run"))
    if not checks["unit_is_independent_run"]:
        reasons.append("统计单元不是独立运行：连续帧不得充当独立重复")

    checks["terminal_conserved"] = bool(runs) and all(
        r.get("reconciliation_all", {}).get("conserved", False) for r in runs)
    if not checks["terminal_conserved"]:
        reasons.append("六终态未守恒或观测窗口未闭合（存在重复/无归属/未闭合终态）")

    pairing = report.get("pairing", {})
    checks["pairing_valid"] = (
        not pairing.get("violations") and len(pairing.get("blocks", [])) > 0)
    if not checks["pairing_valid"]:
        reasons.append("配对区块不完整或固定条件（输入/种子/初态/链路/硬件/配置）不一致")

    n_blocks = len(pairing.get("blocks", []))
    checks["min_independent_repeats"] = n_blocks >= min_repeats
    if not checks["min_independent_repeats"]:
        reasons.append("独立配对块 %d < 预注册下限 %d" % (n_blocks, min_repeats))

    q_ok = True
    for block in pairing.get("blocks", []):
        for comp in block.get("comparisons", []):
            if comp.get("primary_quantile_status") != "estimable":
                q_ok = False
    checks["primary_quantile_estimable"] = q_ok
    if not q_ok:
        reasons.append("主终点 %s/%s 在部分区块仅可描述或不可观测" % (
            primary_metric, primary_q))

    diag = report.get("diagnostics", {})
    checks["clock_valid"] = (
        diag.get("clock_invalid_count", 0) == 0
        and bool(diag.get("primary_clock_ok", False)))
    if not checks["clock_valid"]:
        reasons.append("主终点时钟非法或跨机未按墙钟同步记录，禁止作强结论")

    checks["zero_denominator_registered"] = isinstance(
        diag.get("zero_denominators"), list)
    if not checks["zero_denominator_registered"]:
        reasons.append("零分母未登记")

    checks["fairness_registered"] = bool(diag.get("fairness_registered", False))
    if not checks["fairness_registered"]:
        reasons.append("公平项未登记零需求/目标为零/全零情形")

    allowed = all(checks.values())
    return ConclusionGate(allowed, checks, reasons)
