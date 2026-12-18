"""B3-0 ~ B3-6 第三章对比策略，均为可调用的真实决策行为。

所有阈值来自 configs/ch3/b3_configs.json 中待先导冻结的候选参数，
不是实验结果；任何策略都不读取未来画质参考或未来执行耗时。
B3-5 与 B3-6 共用约束引擎，但 B3-5 显式关闭结构约束，行为因此不同。
"""
from dataclasses import dataclass
from typing import Any, Dict, Optional

from .decision import Action, AdaptiveDecisionEngine, ObservedState
from .errors import StrategyError

STRATEGY_NAMES = ("B3-0", "B3-1", "B3-2", "B3-3", "B3-4", "B3-5", "B3-6")


@dataclass(frozen=True)
class StrategyContext:
    """策略共享的冻结参数与配置（由 configs/ch3/b3_configs.json 载入）。"""
    target_tier: str
    params: Dict[str, Any]

    def param(self, name: str, default=None):
        return self.params.get(name, default)


class Strategy:
    name = ""

    def decide(self, observed: ObservedState, ctx: StrategyContext) -> Action:
        raise NotImplementedError

    def to_dict(self) -> dict:
        return {"name": self.name}


class PureCloudFullQuality(Strategy):
    """B3-0：关闭端侧代理，每个输入都请求云端目标质量精帧。"""
    name = "B3-0"

    def decide(self, observed, ctx):
        return Action("P0", ctx.target_tier, "ON_INPUT")


class PureProxy(Strategy):
    """B3-1：仅端侧最高代理；不产生云端请求（未达标不参与精帧排名）。"""
    name = "B3-1"

    def decide(self, observed, ctx):
        return Action("P3", "NONE", "NONE")


class FixedProxyFixedDelivery(Strategy):
    """B3-2：固定代理级别、固定云端档位与固定交付时机。"""
    name = "B3-2"

    def decide(self, observed, ctx):
        return Action(str(ctx.param("proxy_level", "P1")),
                      str(ctx.param("cloud_tier", "Q2")),
                      str(ctx.param("fine_delivery", "ON_DECEL")))


class AdaptiveCloudResolutionOnly(Strategy):
    """B3-3：代理固定，仅按可观测链路/端侧状态调整云端分辨率档位。"""
    name = "B3-3"

    def decide(self, observed, ctx):
        proxy = str(ctx.param("proxy_level", "P1"))
        tiers = tuple(ctx.param("resolution_tiers", ("Q1", "Q2", "Q3")))
        low, high = ctx.param("low_tier", "Q1"), ctx.param("high_tier", "Q3")
        default = str(ctx.param("default_tier", "Q2"))
        bw_low = float(ctx.param("bandwidth_low_bps", 5_000_000))
        bw_high = float(ctx.param("bandwidth_high_bps", 20_000_000))
        rtt_low = float(ctx.param("rtt_low_s", 0.02))
        rtt_high = float(ctx.param("rtt_high_s", 0.04))
        load_high = float(ctx.param("client_load_high", 0.7))

        # 未观测链路量时不假定好坏，退回冻结的默认档位。
        if observed.bandwidth_bps is None or observed.rtt_s is None:
            tier = default
        else:
            good_link = (observed.bandwidth_bps >= bw_high and observed.rtt_s <= rtt_low)
            bad_link = (observed.bandwidth_bps <= bw_low and observed.rtt_s >= rtt_high)
            overloaded = (observed.client_load is not None and
                          observed.client_load >= load_high)
            if bad_link or overloaded:
                tier = str(low)
            elif good_link:
                tier = str(high)
            else:
                tier = default
        if tier not in tiers:
            tier = default if default in tiers else tiers[0]
        return Action(proxy, tier, str(ctx.param("fine_delivery", "ON_DECEL")))


class AdaptiveFineFrequencyOnly(Strategy):
    """B3-4：代理与云端档位固定，仅按交互速度调整精帧发送频率。"""
    name = "B3-4"

    def decide(self, observed, ctx):
        threshold = float(ctx.param("speed_threshold", 0.6))
        busy = str(ctx.param("busy_delivery", "ON_STATIC"))
        calm = str(ctx.param("calm_delivery", "ON_INPUT"))
        delivery = busy if observed.interaction_speed >= threshold else calm
        return Action(str(ctx.param("proxy_level", "P1")),
                      str(ctx.param("cloud_tier", "Q2")), delivery)


class ConstrainedEngineStrategy(Strategy):
    """B3-5 / B3-6：受约束联合决策；由 subclass 指定是否关闭结构约束。"""
    name = ""

    def __init__(self, engine: AdaptiveDecisionEngine):
        self.engine = engine

    def decide(self, observed, ctx):
        return self.engine.decide(observed).action

    def last_result(self) -> Optional[Any]:
        return getattr(self.engine, "_last_result", None)


class JointNoStructure(ConstrainedEngineStrategy):
    """B3-5：联合决策去掉结构保真约束（保留图像质量与字节约束）。"""
    name = "B3-5"


class JointFullMethod(ConstrainedEngineStrategy):
    """B3-6：本文完整方法，结构/图像/字节约束与云端等待反馈均启用。"""
    name = "B3-6"


def build_strategy(name: str, config: Dict[str, Any],
                   engine_factory=None) -> Strategy:
    """按名称构造策略；config 为 configs/ch3/b3_configs.json 的内容。"""
    if name not in STRATEGY_NAMES:
        raise StrategyError("未知策略编号: %s" % name)
    entry = dict(config.get(name) or {})
    entry.setdefault("description", "")
    proxy_tier = str(config.get("target_tier", "Q3"))
    ctx_params = dict(config.get("common", {}))
    ctx_params.update(entry)
    ctx = StrategyContext(proxy_tier, ctx_params)
    if name == "B3-0":
        return PureCloudFullQuality()
    if name == "B3-1":
        return PureProxy()
    if name == "B3-2":
        return FixedProxyFixedDelivery()
    if name == "B3-3":
        return AdaptiveCloudResolutionOnly()
    if name == "B3-4":
        return AdaptiveFineFrequencyOnly()
    if name in ("B3-5", "B3-6"):
        if engine_factory is None:
            raise StrategyError("%s 需要注入 AdaptiveDecisionEngine" % name)
        engine = engine_factory(name)
        return (JointNoStructure if name == "B3-5" else JointFullMethod)(engine)
    raise StrategyError("策略构造未覆盖: %s" % name)


def build_all(config: Dict[str, Any], decision_config: Dict[str, Any],
              cost_table) -> Dict[str, Strategy]:
    """一次性构造 B3-0..B3-6；B3-5 关闭结构约束，B3-6 完整。"""
    from .decision import AdaptiveDecisionEngine
    from .errors import Ch3ConfigError

    def factory(name):
        cfg = dict(decision_config)
        if name == "B3-5":
            cfg["disable_structure_constraint"] = True
        else:
            cfg.pop("disable_structure_constraint", None)
        return AdaptiveDecisionEngine(cfg, cost_table)

    out = {}
    for name in STRATEGY_NAMES:
        out[name] = build_strategy(name, config, engine_factory=factory)
    # 逐一验证确实可调用并产生动作（不依赖任何实测耗时）。
    probe = ObservedState(phase="active", interaction_speed=0.5,
                          field_kind="continuous")
    for name, strategy in out.items():
        if not isinstance(strategy.decide(probe, StrategyContext("Q3", config)), Action):
            raise Ch3ConfigError("策略 %s 未返回 Action" % name)
    return out
