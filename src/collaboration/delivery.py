"""基于真实消息的精帧交付路径（设计 §3.2、§6.1、§6.3、§8.1/8.2）。

- 请求用 src.protocol.RenderRequest，结果用 FeedbackRecord，校验用 decide_replacement。
- PNG 无损主表：编码经 src.render.encode_png_rgb，哈希经 src.data.sha256_bytes。
- 不虚构服务耗时：produced_at 必须由调用方给出真实云端时间戳；缺失即拒绝。
- 不发出 SERVER_* 事件；服务端事件由 ENG-004 的后端/调度侧产生。
"""
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional

from src.data import sha256_bytes
from src.protocol import (
    FeedbackRecord, QualityState, ReconciliationReport, RenderRequest,
    RequestVersion, SceneState, TerminalRecord, TerminalState, Timestamp,
    clock_difference, reconcile,
)
from src.render import encode_png_rgb, png_info

from .errors import MissingObservationError

TIER_STEP = {
    "Q1": 0.02,   # 仅有名称与相对档位；真实采样步长须由后端预注册后冻结
    "Q2": 0.01,
    "Q3": 0.005,
}


@dataclass(frozen=True)
class FineFrame:
    """云端返回的精帧；produced_at 必须来自服务端真实观测时钟。"""
    rgb_rows: Any
    width: int
    height: int
    produced_at: Timestamp
    detail: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        if self.produced_at is None:
            raise MissingObservationError("精帧缺 produced_at，禁止合成服务端时间")
        if int(self.width) <= 0 or int(self.height) <= 0:
            raise MissingObservationError("精帧尺寸非正")


def build_render_request(
    request_id: str, session_id: str, input_seq: int, tenant_id: str,
    scene_state: SceneState, version: RequestVersion,
    min_quality: QualityState, target_quality: QualityState,
    interaction_phase: str, created_at: Timestamp,
    deadline: Optional[Timestamp] = None, deadline_clock: Optional[str] = None,
    arrival: Optional[Timestamp] = None, service_hint: Optional[Dict[str, Any]] = None,
) -> RenderRequest:
    """构造请求消息；service_hint 仅透传调用方给出的已测得字段。"""
    if deadline is not None and deadline_clock is None:
        deadline_clock = deadline.domain.value
    return RenderRequest(
        request_id=request_id, session_id=session_id, input_seq=input_seq,
        tenant_id=tenant_id, scene_state=scene_state, version=version,
        min_quality=min_quality, target_quality=target_quality,
        interaction_phase=interaction_phase, created_at=created_at,
        deadline=deadline, deadline_clock=deadline_clock, arrival=arrival,
        service_hint=dict(service_hint or {}),
    )


def request_for_action(request: RenderRequest, cloud_tier: str) -> QualityState:
    """按云侧目标档位构造 K_q；仅是一档标识，不代表已测得耗时。"""
    return QualityState(
        proxy_level="P0", width=request.target_quality.width,
        height=request.target_quality.height,
        sample_step=TIER_STEP.get(cloud_tier, request.target_quality.sample_step),
        encode_tier="PNG", is_fine=True,
    )


def encode_fine_payload(frame: FineFrame) -> Dict[str, Any]:
    """PNG 无损编码 + 实际字节哈希；返回可直接审查的交付元数据。"""
    png = encode_png_rgb(frame.rgb_rows, frame.width, frame.height)
    info = png_info(png)
    return {
        "png_bytes": png,
        "byte_count": len(png),
        "sha256": sha256_bytes(png),
        "png_info": info,
    }


def make_fine_feedback(request: RenderRequest, frame: FineFrame,
                       quality: QualityState) -> FeedbackRecord:
    payload = encode_fine_payload(frame)
    detail = dict(frame.detail)
    detail.update({
        "byte_count": payload["byte_count"],
        "png_info": payload["png_info"],
        "delivery": "PNG",
    })
    return FeedbackRecord(
        request_id=request.request_id, scene_state=request.scene_state,
        version=request.version, quality=quality,
        payload_sha256=payload["sha256"], produced_at=frame.produced_at,
        is_proxy=False, explicit_refinement=True, detail=detail,
    )


def make_proxy_feedback(request: RenderRequest, quality: QualityState,
                        produced_at: Timestamp, payload: bytes) -> FeedbackRecord:
    return FeedbackRecord(
        request_id=request.request_id, scene_state=request.scene_state,
        version=request.version, quality=quality,
        payload_sha256=sha256_bytes(payload), produced_at=produced_at,
        is_proxy=True, explicit_refinement=False,
        detail={"delivery": "local-webgl2", "byte_count": len(payload)},
    )


def classify_terminal(request: RenderRequest, accepted: bool,
                      quality_ok: bool, observed_at: Timestamp,
                      reason: str = "") -> TerminalRecord:
    """按协议六类终态归类；deadline 跨机不可比时不臆断按时。"""
    if not accepted:
        state = TerminalState.FAILED
        why = reason or "replacement_rejected"
    elif not quality_ok:
        state, why = TerminalState.FAILED, "quality_below_min"
    elif request.deadline is None:
        state, why = TerminalState.ONTIME, "no_deadline"
    else:
        start, end = sorted((request.deadline, observed_at), key=lambda t: t.value)
        allowed, note, _level = clock_difference(start, end)
        if not allowed:
            state = TerminalState.FAILED
            why = "deadline_clock_incomparable:" + note
        elif observed_at.value <= request.deadline.value:
            state, why = TerminalState.ONTIME, "within_deadline"
        else:
            state, why = TerminalState.LATE, "deadline_missed"
    return TerminalRecord(request_id=request.request_id, state=state, reason=why,
                          observed_at=observed_at, session_id=request.session_id,
                          input_seq=request.input_seq,
                          detail={"phase": request.interaction_phase})


class DeliveryLedger:
    """请求到达/终态登记，交给 src.protocol.reconcile 做守恒对账。"""
    def __init__(self):
        self._arrivals: List[str] = []
        self._records: List[TerminalRecord] = []

    def arrival(self, request_id: str) -> None:
        self._arrivals.append(request_id)

    def terminal(self, record: TerminalRecord) -> None:
        self._records.append(record)

    @property
    def records(self) -> List[TerminalRecord]:
        return list(self._records)

    def settle(self) -> ReconciliationReport:
        return reconcile(self._arrivals, self._records)
