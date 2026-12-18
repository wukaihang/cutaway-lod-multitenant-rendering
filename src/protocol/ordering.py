"""乱序到达与版本降级判定（设计 §6.1、§8.4 负向对照）。

替换须满足：场景与版本有效、质量合格、同版本不发生无理由回退。
过期结果不得覆盖较新内容；错帧不计有效结果。
"""
from dataclasses import dataclass
from enum import Enum
from typing import List, Optional, Tuple

from .events import is_proxy_source
from .request import FeedbackRecord, RenderRequest
from .states import QualityState


class Decision(str, Enum):
    ACCEPT = "accept"
    REJECT_REQUEST_MISMATCH = "reject_request_mismatch"
    REJECT_SESSION_MISMATCH = "reject_session_mismatch"
    REJECT_SCENE_MISMATCH = "reject_scene_mismatch"
    REJECT_VERSION_DEGRADED = "reject_version_degraded"
    REJECT_VERSION_NOT_CURRENT = "reject_version_not_current"
    REJECT_QUALITY_BELOW_MIN = "reject_quality_below_min"
    REJECT_UNJUSTIFIED_REGRESSION = "reject_unjustified_regression"


@dataclass(frozen=True)
class ReplacementDecision:
    decision: Decision
    reason: str
    current_request_id: Optional[str] = None
    candidate_request_id: Optional[str] = None

    @property
    def accepted(self) -> bool:
        return self.decision == Decision.ACCEPT

    def to_dict(self) -> dict:
        return {"decision": self.decision.value, "reason": self.reason,
                "current_request_id": self.current_request_id,
                "candidate_request_id": self.candidate_request_id}


def decide_replacement(candidate: FeedbackRecord,
                       current: Optional[FeedbackRecord],
                       request: RenderRequest,
                       min_quality: QualityState) -> ReplacementDecision:
    """判定候选反馈是否可替换当前呈现。检查顺序固定，保证可复现。

    身份顺序：请求 ID → 会话 → 场景 → 版本 → 质量 → 当前呈现。
    反馈只服务于其 request_id 且版本恰为当前输入的版本；未来版本不得借
    explicit_refinement 抢占，标记本身也不能豁免同版本质量回退。
    """
    base = ReplacementDecision
    current_id = current.request_id if current else None

    # 身份：请求 ID 与会话是不同标识，不能互相代替。
    if request.version.session_id != request.session_id or \
            request.version.input_seq != request.input_seq:
        return base(Decision.REJECT_REQUEST_MISMATCH,
                    "请求身份与版本不一致：session/input 不匹配",
                    current_id, candidate.request_id)
    if candidate.request_id != request.request_id:
        return base(Decision.REJECT_REQUEST_MISMATCH,
                    "反馈 request_id 不属于当前请求",
                    current_id, candidate.request_id)
    if candidate.session_id != request.session_id or \
            candidate.session_id != candidate.version.session_id:
        return base(Decision.REJECT_SESSION_MISMATCH,
                    "反馈会话与请求/版本会话不一致，拒绝跨会话覆盖",
                    current_id, candidate.request_id)

    # 输入/版本：先按版本判定过期或未来，避免显式 input_seq 掩盖过期语义。
    cmp_request = candidate.version.compare(request.version)
    if cmp_request == "older":
        return base(Decision.REJECT_VERSION_DEGRADED,
                    "K_v 候选版本早于请求版本：乱序到达的过期结果",
                    current_id, candidate.request_id)
    if cmp_request == "newer":
        return base(Decision.REJECT_VERSION_NOT_CURRENT,
                    "K_v 候选版本晚于当前输入：未来版本不得替换",
                    current_id, candidate.request_id)
    if cmp_request == "incomparable":
        return base(Decision.REJECT_SESSION_MISMATCH,
                    "K_v 会话不一致，不可比较，拒绝覆盖",
                    current_id, candidate.request_id)
    if candidate.input_seq != request.input_seq or \
            candidate.input_seq != candidate.version.input_seq:
        return base(Decision.REJECT_VERSION_NOT_CURRENT,
                    "反馈 input_seq 未对应当前输入",
                    current_id, candidate.request_id)

    # K_s：内容是否匹配
    if candidate.scene_signature != request.scene_state.signature():
        return base(Decision.REJECT_SCENE_MISMATCH,
                    "K_s 场景签名不匹配（版本/字段/相机/传递函数/裁剪/布局）",
                    current_id, candidate.request_id)

    # K_q：是否达到本阶段最低质量；标记不参与豁免。
    if not candidate.quality.meets(min_quality):
        return base(Decision.REJECT_QUALITY_BELOW_MIN,
                    "K_q 低于最低有效质量，不计合格反馈",
                    current_id, candidate.request_id)
    if (candidate.explicit_refinement and not candidate.quality.is_fine) or (
            candidate.quality.is_fine and
            (candidate.is_proxy or is_proxy_source(candidate.detail))):
        return base(Decision.REJECT_UNJUSTIFIED_REGRESSION,
                    "explicit_refinement 必须对应合格精帧，代理帧不得标记精化",
                    current_id, candidate.request_id)

    # 当前呈现：同版本只允许不降质；合法代理→精帧因 rank 上升被接受。
    if current is not None:
        ver = candidate.version.compare(current.version)
        if ver == "incomparable" or current.session_id != candidate.session_id:
            return base(Decision.REJECT_SESSION_MISMATCH,
                        "当前呈现与候选会话不可比，拒绝覆盖",
                        current.request_id, candidate.request_id)
        if ver == "older":
            return base(Decision.REJECT_VERSION_DEGRADED,
                        "K_v 候选版本早于当前呈现版本",
                        current.request_id, candidate.request_id)
        if ver == "equal" and candidate.quality.rank() < current.quality.rank():
            return base(Decision.REJECT_UNJUSTIFIED_REGRESSION,
                        "K_q 同版本质量回退；explicit_refinement 不能独自豁免",
                        current.request_id, candidate.request_id)
        if ver == "equal" and candidate.explicit_refinement and \
                candidate.quality.rank() == current.quality.rank():
            return base(Decision.REJECT_UNJUSTIFIED_REGRESSION,
                        "同版本显式精化必须提高质量",
                        current.request_id, candidate.request_id)

    return base(Decision.ACCEPT, "满足身份/K_s/K_v/K_q，可呈现",
                current_id, candidate.request_id)


def replay_feedback(initial: Optional[FeedbackRecord],
                    arrivals: List[FeedbackRecord],
                    request: RenderRequest,
                    min_quality: QualityState) -> List[Tuple[FeedbackRecord, ReplacementDecision, Optional[FeedbackRecord]]]:
    """按给定的（可能乱序的）到达序列回放，返回每项的决定与回放中的当前呈现。"""
    current = initial
    steps = []
    for fb in arrivals:
        decision = decide_replacement(fb, current, request, min_quality)
        if decision.accepted:
            current = fb
        steps.append((fb, decision, current))
    return steps
