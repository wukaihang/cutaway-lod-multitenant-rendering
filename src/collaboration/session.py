"""第三章单会话编排：输入 -> 预览/精帧消息 -> 状态校验替换 -> 协议事件与终态。

只编排真实消息，不启动服务、不操作 GPU、不运行实验。
所有时间戳来自注入的 ClockSource 或 FineFrame.produced_at；不填假定耗时。
"""
import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence

from src.client import WebGL2Preview, make_proxy_quality
from src.metrics import ListSink
from src.protocol import (
    Decision, Event, EventKind, EventFactory, FeedbackRecord, QualityState, RenderRequest,
    ReplacementDecision, clock_difference, Endpoint,
    RequestVersion, SceneState, Timestamp, decide_replacement,
)

from .baselines import Strategy, StrategyContext
from .decision import ObservedState  # noqa: F401 - 供调用方从本模块引用
from .delivery import (
    DeliveryLedger, FineFrame, build_render_request, classify_terminal,
    make_fine_feedback, make_proxy_feedback,
)
from .errors import MissingObservationError


@dataclass
class ReplacementTrace:
    source: str
    decision: Any
    accepted: bool

    def to_dict(self) -> dict:
        return {"source": self.source, "decision": self.decision.to_dict(),
                "accepted": self.accepted}


@dataclass
class SessionStepResult:
    request_id: Optional[str]
    action: Any
    decision_info: Optional[Dict[str, Any]]
    replacements: List[ReplacementTrace] = field(default_factory=list)
    terminal: Optional[Any] = None
    current: Optional[FeedbackRecord] = None

    def to_dict(self) -> dict:
        return {
            "request_id": self.request_id,
            "action": self.action.to_dict(),
            "decision_info": self.decision_info,
            "replacements": [r.to_dict() for r in self.replacements],
            "terminal": self.terminal.to_dict() if self.terminal else None,
            "current_request_id": self.current.request_id if self.current else None,
        }


class FeedbackSession:
    """按实际输入和呈现回调推进，单个输入可有任意多个云请求。"""

    def __init__(self, session_id, sink):
        self.session_id = session_id
        self.sink = sink
        self.factory = EventFactory("ch3")
        self.version = self.start = self.current = self.last = None
        self.first = self.converged = False

    def _emit(self, kind, at, rid=None, **payload):
        event = self.factory.make(kind, at, rid, self.session_id,
                                  self.version.input_seq, **payload)
        self.sink.emit(event)
        return event

    def input(self, version: RequestVersion, at: Timestamp, **payload):
        if version.session_id != self.session_id or at.endpoint != Endpoint.CLIENT:
            raise ValueError("输入主机角色或会话错误")
        if self.version and version.input_seq <= self.version.input_seq:
            raise ValueError("同会话输入序号必须递增")
        self.version, self.start = version, at
        self.first = self.converged = False
        self.last = self.current = None
        return self._emit(EventKind.CLIENT_INPUT, at, version=version.to_dict(), **payload)

    def check(self, request, feedback, quality_ok=True):
        if self.version is None:
            raise ValueError("缺少输入")
        if request.version != self.version:
            code = (Decision.REJECT_VERSION_DEGRADED
                    if request.version.compare(self.version) == "older"
                    else Decision.REJECT_VERSION_NOT_CURRENT)
            return ReplacementDecision(code, "请求已非当前输入", candidate_request_id=feedback.request_id)
        decision = decide_replacement(feedback, self.current, request, request.min_quality)
        if decision.accepted and (quality_ok is not True or
                                  feedback.is_proxy == feedback.quality.is_fine):
            return ReplacementDecision(Decision.REJECT_QUALITY_BELOW_MIN,
                                       "质量或来源不合格", candidate_request_id=feedback.request_id)
        return decision

    def present(self, request: RenderRequest, feedback: FeedbackRecord, at: Timestamp,
                *, quality_ok=True, raw_proxy: Optional[Event] = None):
        decision = self.check(request, feedback, quality_ok)
        proxy = feedback.is_proxy
        rid = None if proxy else request.request_id
        payload = dict(source="proxy" if proxy else "fine", quality=feedback.quality.to_dict(),
                       payload_sha256=feedback.payload_sha256, version=feedback.version.to_dict(),
                       scene_signature=feedback.scene_signature, qualified=decision.accepted)
        if proxy and request.version == self.version and raw_proxy is None:
            self._emit(EventKind.CLIENT_PROXY_PRESENTED, at, **payload)
        if not decision.accepted:
            return decision
        kind = EventKind.CLIENT_PROXY_QUALIFIED if proxy else EventKind.CLIENT_FINE_PRESENTED
        self.last = self._emit(kind, at, rid, **payload)
        if not self.first and clock_difference(self.start, at)[0]:
            self._emit(EventKind.CLIENT_VALID_FIRST, at, rid,
                       source=payload["source"], source_event_id=self.last.event_id)
            self.first = True
        self.current = feedback
        return decision

    def observe_stable(self, request, at, stable_s):
        """在持续观察至 at、期间未失效时调用。窗口从当前帧实际呈现开始。"""
        if (self.converged or self.current is None or self.current.is_proxy or
                request.version != self.version or request.interaction_phase != "static" or
                self.current.request_id != request.request_id or
                not self.current.quality.meets(request.target_quality) or
                not clock_difference(self.start, self.last.timestamp)[0] or
                not clock_difference(self.last.timestamp, at)[0] or
                stable_s is None or not math.isfinite(stable_s) or stable_s <= 0 or
                at.value - self.last.timestamp.value < stable_s):
            return None
        self.converged = True
        return self._emit(EventKind.CLIENT_CONVERGED, at, request.request_id,
                          source_event_id=self.last.event_id, stable=True, target_met=True,
                          stable_s=stable_s, observed_s=at.value - self.last.timestamp.value,
                          target_quality=request.target_quality.to_dict())


class Ch3Session(FeedbackSession):
    """同步夹具适配器。真实传输使用 FeedbackSession 分开上报输入和各阶段回调。"""

    def __init__(self, session_id: str, tenant_id: str, strategy: Strategy,
                 context: StrategyContext, clock, sink: Optional[ListSink] = None,
                 preview: Optional[WebGL2Preview] = None,
                 proxy_size: Optional[Sequence[int]] = None):
        super().__init__(session_id, sink if sink is not None else ListSink())
        self.tenant_id, self.strategy, self.context = tenant_id, strategy, context
        self.clock, self.preview, self.proxy_size = clock, preview, proxy_size
        self.ledger = DeliveryLedger()
        self.events = self.sink.events if isinstance(self.sink, ListSink) else []
        if preview:
            if preview.bridge.session_id not in (session_id, None):
                raise ValueError("预览会话错误")
            preview.bridge.session_id = session_id

    def on_input(
        self, scene_state: SceneState, version: RequestVersion,
        observed: ObservedState, min_quality: QualityState,
        target_quality: QualityState,
        proxy_payload: Optional[bytes] = None,
        fine_frame: Optional[FineFrame] = None,
        deadline: Optional[Timestamp] = None,
        service_hint: Optional[Dict[str, Any]] = None,
        *, presented_at: Optional[Timestamp] = None,
        arrival: Optional[Timestamp] = None,
        uplink_at: Optional[Timestamp] = None,
    ) -> SessionStepResult:
        action = self.strategy.decide(observed, self.context)
        self.input(version, self.clock.now(), phase=observed.phase,
                   field_kind=observed.field_kind, action=action.to_dict())
        cloud = action.cloud_tier != "NONE" and (
            action.fine_delivery == "ON_INPUT" or observed.phase == "static" and
            action.fine_delivery in ("ON_DECEL", "ON_STATIC") or
            action.fine_delivery == "ON_DECEL" and observed.phase == "decel")
        rid = "req-%s-%d" % (self.session_id, version.input_seq)
        request = build_render_request(
            rid, self.session_id, version.input_seq, self.tenant_id, scene_state,
            version, min_quality, target_quality, observed.phase, self.start,
            deadline=deadline, arrival=arrival, service_hint=service_hint)
        result = SessionStepResult(rid if cloud else None, action, None)
        if action.proxy_level != "P0" and self.preview is not None:
            self.preview.render(input_seq=version.input_seq)
            raw = self.preview.bridge.events[-1]
            if self.preview.bridge.sink is not self.sink:
                self.sink.emit(raw)
            if proxy_payload is not None:
                if not self.proxy_size or "step" not in raw.payload:
                    raise MissingObservationError("缺少代理实际像素或采样步长")
                q = make_proxy_quality(action.proxy_level, *self.proxy_size, raw.payload["step"])
                proxy = make_proxy_feedback(request, q, raw.timestamp, proxy_payload)
                d = self.present(request, proxy, raw.timestamp, raw_proxy=raw)
                result.replacements.append(ReplacementTrace("proxy", d, d.accepted))
        if cloud and uplink_at is not None:
            self._emit(EventKind.UPLINK_SENT, uplink_at, rid, cloud_tier=action.cloud_tier)
        if cloud and arrival is not None:
            self._emit(EventKind.SERVER_ARRIVAL, arrival, rid)
            self.ledger.arrival(rid)
            if fine_frame is None:
                result.terminal = classify_terminal(
                    request, False, False, self.clock.now(), "missing_fine_frame")
            else:
                if presented_at is None:
                    raise MissingObservationError("缺少实际呈现回调")
                if (fine_frame.width, fine_frame.height) != (target_quality.width, target_quality.height):
                    raise ValueError("精帧尺寸与声明不符")
                fine = make_fine_feedback(request, fine_frame, target_quality)
                d = self.present(request, fine, presented_at)
                result.replacements.append(ReplacementTrace("fine", d, d.accepted))
                result.terminal = classify_terminal(request, d.accepted, d.accepted, presented_at, d.reason)
            self.ledger.terminal(result.terminal)
        elif fine_frame is not None:
            raise MissingObservationError("精帧缺少服务端到达记录")
        result.current = self.current
        return result

    def settle(self):
        return self.ledger.settle()
