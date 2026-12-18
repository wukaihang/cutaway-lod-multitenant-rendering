"""渲染服务请求与反馈记录（设计 §3.2、§6.1、§7.1）。

真实执行时长仅在完成后写入观测记录；本模块不含任何默认耗时。
"""
from dataclasses import dataclass, field
from typing import Any, Dict, Optional

from .clock import Timestamp
from .events import require_id, require_input_seq
from .states import QualityState, RequestVersion, SceneState


@dataclass
class RenderRequest:
    """渲染服务请求：身份、场景状态、质量要求、时间要求、服务特征。"""
    request_id: str
    session_id: str
    input_seq: int
    tenant_id: str
    scene_state: SceneState
    version: RequestVersion
    min_quality: QualityState
    target_quality: QualityState
    interaction_phase: str
    created_at: Timestamp
    deadline: Optional[Timestamp] = None
    deadline_clock: Optional[str] = None
    arrival: Optional[Timestamp] = None
    service_hint: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        require_id("request_id", self.request_id)
        require_id("session_id", self.session_id)
        require_id("tenant_id", self.tenant_id)
        require_input_seq(self.input_seq)

    def to_dict(self) -> dict:
        return {
            "request_id": self.request_id, "session_id": self.session_id,
            "input_seq": self.input_seq, "tenant_id": self.tenant_id,
            "scene_state": self.scene_state.to_dict(),
            "version": self.version.to_dict(),
            "min_quality": self.min_quality.to_dict(),
            "target_quality": self.target_quality.to_dict(),
            "interaction_phase": self.interaction_phase,
            "created_at": self.created_at.to_dict(),
            "deadline": self.deadline.to_dict() if self.deadline else None,
            "deadline_clock": self.deadline_clock,
            "arrival": self.arrival.to_dict() if self.arrival else None,
            "service_hint": self.service_hint,
        }


@dataclass
class FeedbackRecord:
    """云端/端侧产生的反馈结果：携带 K_s / K_v / K_q 与数据就绪时间。"""
    request_id: str
    scene_state: SceneState
    version: RequestVersion
    quality: QualityState
    payload_sha256: str
    produced_at: Timestamp
    is_proxy: bool = False
    explicit_refinement: bool = False
    detail: Dict[str, Any] = field(default_factory=dict)
    session_id: Optional[str] = None
    input_seq: Optional[int] = None

    def __post_init__(self) -> None:
        require_id("request_id", self.request_id)
        require_id("payload_sha256", self.payload_sha256)
        if self.session_id is None:
            self.session_id = self.version.session_id
        if self.input_seq is None:
            self.input_seq = self.version.input_seq
        require_id("session_id", self.session_id)
        require_input_seq(self.input_seq)

    @property
    def scene_signature(self) -> str:
        return self.scene_state.signature()

    def to_dict(self) -> dict:
        return {
            "request_id": self.request_id,
            "scene_signature": self.scene_signature,
            "scene_state": self.scene_state.to_dict(),
            "version": self.version.to_dict(),
            "quality": self.quality.to_dict(),
            "payload_sha256": self.payload_sha256,
            "produced_at": self.produced_at.to_dict(),
            "is_proxy": self.is_proxy,
            "explicit_refinement": self.explicit_refinement,
            "detail": self.detail,
            "session_id": self.session_id,
            "input_seq": self.input_seq,
        }
