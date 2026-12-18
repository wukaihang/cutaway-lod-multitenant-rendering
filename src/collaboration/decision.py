"""C3-2 受约束端云联合自适应决策（设计 §6.3）。

x_t 只含当前可观测状态（交互速度、带宽、链路时延、云端等待反馈、端侧负载、
场景字段类型）；代价来自显式注入的已标定 CostTable，缺失即判不可行，
绝不填默认执行时间。不接收未来请求、未来参考画质或未来执行耗时。

目标：min w1*L_feedback~ + w2*L_refine~ + w3*B~ + w4*C_cloud~
约束：结构误差上界、最低图像质量、窗口字节预算；静止阶段必须尝试目标精度。
"""
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .errors import Ch3ConfigError, CostTableMissingError

PHASES = ("active", "decel", "static")
DELIVERY_MODES = ("NONE", "ON_INPUT", "ON_DECEL", "ON_STATIC")
PROXY_LEVELS = ("P0", "P1", "P2", "P3")


@dataclass(frozen=True)
class ObservedState:
    """在线可观测状态。cloud_wait_s 为第四章反馈；None 表示未观测，不假定为 0。"""
    phase: str
    interaction_speed: float
    field_kind: str                      # continuous / categorical
    bandwidth_bps: Optional[float] = None
    rtt_s: Optional[float] = None
    cloud_wait_s: Optional[float] = None
    client_load: Optional[float] = None
    view_count: int = 1

    def __post_init__(self):
        if self.phase not in PHASES:
            raise Ch3ConfigError("未知交互阶段: %r" % self.phase)
        if not 0.0 <= float(self.interaction_speed) <= 1.0:
            raise Ch3ConfigError("interaction_speed 必须属于 [0,1]")
        if self.field_kind not in ("continuous", "categorical"):
            raise Ch3ConfigError("未知字段类型: %r" % self.field_kind)
        if int(self.view_count) < 1:
            raise Ch3ConfigError("view_count 必须 >=1")

    def unobserved(self) -> List[str]:
        names = ("bandwidth_bps", "rtt_s", "cloud_wait_s", "client_load")
        return [n for n in names if getattr(self, n) is None]

    def to_dict(self) -> dict:
        return {
            "phase": self.phase, "interaction_speed": self.interaction_speed,
            "field_kind": self.field_kind, "bandwidth_bps": self.bandwidth_bps,
            "rtt_s": self.rtt_s, "cloud_wait_s": self.cloud_wait_s,
            "client_load": self.client_load, "view_count": self.view_count,
            "unobserved": self.unobserved(),
        }


@dataclass(frozen=True)
class Action:
    """a_t = (p_t, h_t, f_t)：代理级别、云端质量档、精帧交付策略。"""
    proxy_level: str
    cloud_tier: str
    fine_delivery: str
    require_target_quality: bool = False

    def to_dict(self) -> dict:
        return {"proxy_level": self.proxy_level, "cloud_tier": self.cloud_tier,
                "fine_delivery": self.fine_delivery,
                "require_target_quality": self.require_target_quality}


@dataclass(frozen=True)
class CostProfile:
    """候选的已标定画像；任何 None 表示该项缺失，不可按 0 处理。"""
    feedback_s: Optional[float] = None
    refine_s: Optional[float] = None
    window_bytes: Optional[int] = None
    cloud_cost: Optional[float] = None
    structure_error: Optional[float] = None
    image_quality: Optional[float] = None

    def to_dict(self) -> dict:
        return {"feedback_s": self.feedback_s, "refine_s": self.refine_s,
                "window_bytes": self.window_bytes, "cloud_cost": self.cloud_cost,
                "structure_error": self.structure_error,
                "image_quality": self.image_quality}


@dataclass
class CostTable:
    """显式注入的代价表。键为 (proxy_level, cloud_tier, fine_delivery)。"""
    profiles: Dict[Tuple[str, str, str], CostProfile] = field(default_factory=dict)
    provenance: str = ""

    @staticmethod
    def key(proxy_level: str, cloud_tier: str, delivery: str) -> Tuple[str, str, str]:
        return (str(proxy_level), str(cloud_tier), str(delivery))

    @classmethod
    def from_mapping(cls, mapping: Dict[str, Any], provenance: str = "") -> "CostTable":
        """从 JSON 可读映射构造；键形如 'P1|Q2|ON_DECEL'。空值保留为 None。"""
        out = cls(provenance=provenance)
        for key_text, raw in mapping.items():
            parts = str(key_text).split("|")
            if len(parts) != 3:
                raise CostTableMissingError("代价表键格式错误: %r" % key_text)
            raw = dict(raw or {})
            out.profiles[cls.key(*parts)] = CostProfile(
                feedback_s=_opt_float(raw.get("feedback_s")),
                refine_s=_opt_float(raw.get("refine_s")),
                window_bytes=_opt_int(raw.get("window_bytes")),
                cloud_cost=_opt_float(raw.get("cloud_cost")),
                structure_error=_opt_float(raw.get("structure_error")),
                image_quality=_opt_float(raw.get("image_quality")),
            )
        return out

    def get(self, action: Action) -> Optional[CostProfile]:
        return self.profiles.get(self.key(
            action.proxy_level, action.cloud_tier, action.fine_delivery))


def _opt_float(value):
    return None if value is None else float(value)


def _opt_int(value):
    return None if value is None else int(value)


@dataclass
class DecisionResult:
    action: Action
    feasible: bool
    reason: str
    is_fallback: bool = False
    scores: Dict[str, float] = field(default_factory=dict)
    evaluated: int = 0
    rejected: Dict[str, int] = field(default_factory=dict)
    cloud_wait_available: bool = False
    unobserved: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"action": self.action.to_dict(), "feasible": self.feasible,
                "reason": self.reason, "is_fallback": self.is_fallback,
                "scores": self.scores, "evaluated": self.evaluated,
                "rejected": self.rejected,
                "cloud_wait_available": self.cloud_wait_available,
                "unobserved": self.unobserved}


class AdaptiveDecisionEngine:
    """有限候选集上的约束搜索 + 滞回；只读当前观测与已标定画像。"""

    def __init__(self, config: Dict[str, Any], cost_table: CostTable):
        self._cfg = dict(config)
        self._cost = cost_table
        self._weights = dict(self._cfg.get("weights") or {})
        self._weights_by_phase = dict(self._cfg.get("weights_by_phase") or {})
        self._norm = dict(self._cfg.get("normalization") or {})
        self._constraints = dict(self._cfg.get("constraints") or {})
        self._hyst = dict(self._cfg.get("hysteresis") or {})
        self._candidates: Tuple[Action, ...] = tuple(
            Action(str(c["proxy_level"]), str(c["cloud_tier"]),
                   str(c["fine_delivery"]),
                   bool(c.get("require_target_quality", False)))
            for c in self._cfg.get("candidates", [])
        )
        self._target_tier = str(self._cfg.get("target_tier") or "")
        self._validate()
        self._current: Optional[Action] = None
        self._last_change = -10**9
        self._step = 0

    def _validate(self) -> None:
        if not self._candidates:
            raise Ch3ConfigError("候选集为空")
        for need in ("feedback", "refine", "bytes", "cloud"):
            if need not in self._weights:
                raise Ch3ConfigError("权重缺项: %s（须先导后冻结，非实验结果）" % need)
        for need in ("feedback_s", "refine_s", "bytes", "cloud_cost"):
            value = self._norm.get(need)
            if value is None or float(value) <= 0:
                raise Ch3ConfigError("归一化尺度必须为正且已冻结: %s" % need)
        for need in ("structure_eps", "image_q_min", "bytes_budget"):
            if self._constraints.get(need) is None:
                raise Ch3ConfigError("约束缺项: %s" % need)
        if not self._target_tier:
            raise Ch3ConfigError("target_tier 未配置")
        for action in self._candidates:
            if action.proxy_level not in PROXY_LEVELS:
                raise Ch3ConfigError("非法代理级别: %s" % action.proxy_level)
            if action.fine_delivery not in DELIVERY_MODES:
                raise Ch3ConfigError("非法交付策略: %s" % action.fine_delivery)

    @property
    def target_tier(self) -> str:
        return self._target_tier

    def _score(self, action: Action, profile: CostProfile,
               cloud_wait_s: Optional[float], delivery: str,
               weights: Dict[str, float]) -> Tuple[float, Dict[str, float]]:
        # 云端等待反馈只加进精帧相关项；未观测时不假定为 0，显式标注。
        wait = float(cloud_wait_s) if cloud_wait_s is not None else 0.0
        fb = float(profile.feedback_s or 0.0)
        rf = float(profile.refine_s or 0.0)
        if delivery != "NONE":
            rf += wait
        parts = {
            "feedback": float(weights["feedback"]) * fb / float(self._norm["feedback_s"]),
            "refine": float(weights["refine"]) * rf / float(self._norm["refine_s"]),
            "bytes": float(weights["bytes"]) * float(profile.window_bytes or 0) / float(self._norm["bytes"]),
            "cloud": float(weights["cloud"]) * float(profile.cloud_cost or 0) / float(self._norm["cloud_cost"]),
        }
        return sum(parts.values()), parts

    def decide(self, observed: ObservedState) -> DecisionResult:
        step = self._step
        self._step += 1
        weights = dict(self._weights)
        weights.update(self._weights_by_phase.get(observed.phase, {}))
        eps = float(self._constraints["structure_eps"])
        qmin = float(self._constraints["image_q_min"])
        budget = float(self._constraints["bytes_budget"])
        enforce_structure = not bool(self._cfg.get("disable_structure_constraint", False))

        rejected: Dict[str, int] = {}
        best_action: Optional[Action] = None
        best_score = float("inf")
        best_parts: Dict[str, float] = {}

        for action in self._candidates:
            profile = self._cost.get(action)
            if profile is None:
                rejected["missing_cost_profile"] = rejected.get("missing_cost_profile", 0) + 1
                continue
            # 静止观察：必须尝试恢复目标精度，禁止停留于低保真交付。
            if observed.phase == "static":
                if action.fine_delivery == "NONE":
                    rejected["static_must_attempt_target"] = rejected.get("static_must_attempt_target", 0) + 1
                    continue
                if action.cloud_tier != self._target_tier:
                    rejected["static_wrong_tier"] = rejected.get("static_wrong_tier", 0) + 1
                    continue
            if enforce_structure:
                if profile.structure_error is None:
                    rejected["missing_structure_profile"] = rejected.get("missing_structure_profile", 0) + 1
                    continue
                if float(profile.structure_error) > eps:
                    rejected["structure_over_tolerance"] = rejected.get("structure_over_tolerance", 0) + 1
                    continue
            if profile.image_quality is None or float(profile.image_quality) < qmin:
                rejected["image_below_min"] = rejected.get("image_below_min", 0) + 1
                continue
            if profile.window_bytes is None or float(profile.window_bytes) > budget:
                rejected["bytes_over_budget"] = rejected.get("bytes_over_budget", 0) + 1
                continue
            score, parts = self._score(action, profile, observed.cloud_wait_s,
                                       action.fine_delivery, weights)
            if score < best_score:
                best_action, best_score, best_parts = action, score, parts

        unobserved = observed.unobserved()
        wait_available = observed.cloud_wait_s is not None
        if best_action is None:
            fallback = Action("P0", self._target_tier, "ON_STATIC", True)
            return DecisionResult(
                action=fallback, feasible=False,
                reason="候选全部不可行：缺已标定画像或违反硬约束；回退纯云目标质量",
                is_fallback=True, evaluated=len(self._candidates),
                rejected=rejected, cloud_wait_available=wait_available,
                unobserved=unobserved,
            )

        chosen = best_action
        reason = "约束可行，归一化目标值最低"
        if self._current is not None and chosen != self._current:
            margin = float(self._hyst.get("margin", 0.0))
            hold = int(self._hyst.get("min_hold_steps", 0))
            if step - self._last_change < hold:
                current_profile = self._cost.get(self._current)
                if current_profile is not None:
                    current_score, _ = self._score(
                        self._current, current_profile, observed.cloud_wait_s,
                        self._current.fine_delivery, weights)
                    if best_score + margin >= current_score:
                        chosen = self._current
                        reason = "滞回与最短保持时间内保持原决策"
        if chosen != self._current:
            self._current = chosen
            self._last_change = step
        elif chosen != best_action:
            # 滞回保留原动作时，分数也应按保留动作重算，避免误报 best 的分项。
            cp = self._cost.get(chosen)
            if cp is not None:
                cs, cp_parts = self._score(chosen, cp, observed.cloud_wait_s,
                                           chosen.fine_delivery, weights)
                best_score, best_parts = cs, cp_parts

        if observed.phase == "static":
            chosen = Action(chosen.proxy_level, chosen.cloud_tier,
                            chosen.fine_delivery, True)
        return DecisionResult(
            action=chosen, feasible=True, reason=reason, is_fallback=False,
            scores={"total": best_score, **best_parts},
            evaluated=len(self._candidates), rejected=rejected,
            cloud_wait_available=wait_available, unobserved=unobserved,
        )
