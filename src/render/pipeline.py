"""渲染到 PNG 的统一调用链，只埋点真实发生的时间戳，不假定任何耗时。

服务端主终点为 PNG 编码完成（SERVER_ENCODE_DONE）；
客户端呈现由客户端另行埋点，两者严格分离（设计 §8.1）。

事件依赖：SERVER_RENDER_START -> 绘制 -> SERVER_RENDER_DONE ->
读回校验 -> SERVER_READBACK_DONE -> PNG 编码 -> SERVER_ENCODE_DONE ->
SERVER_DATA_READY。RGB 就绪不等同于 PNG 编码完成。
"""
import hashlib
import math
from dataclasses import dataclass, field, replace
from typing import Any, Dict, Optional

from .backend import (
    BackendContractError, Camera, ClipPlane, VolumeAccessor,
    VolumeRaycastBackend, RealBackendAdapter, parse_clip_plane,
)
from .legacy_vtk import LegacyVTKBackend
from .png import encode_png_rgb
from ..protocol.clock import ClockSource, Timestamp, Endpoint, HostClockSource
from ..protocol.events import EventFactory, EventKind
from ..protocol.request import RenderRequest
from ..protocol.states import QualityState


@dataclass
class RenderOutput:
    png_bytes: bytes
    width: int
    height: int
    sha256: str
    quality: QualityState
    scene_signature: str
    version_key: tuple
    produced_at: Timestamp
    backend_identity: Dict[str, Any] = field(default_factory=dict)
    frame_metadata: Dict[str, Any] = field(default_factory=dict)


def backend_identity(backend) -> Dict[str, Any]:
    """从 descriptor 提取可在日志中辨认身份的后端字段。"""
    desc = getattr(backend, "descriptor", None)
    if desc is None:
        raise BackendContractError("后端缺少 descriptor，无法在日志中标识身份")
    if hasattr(desc, "to_dict"):
        return desc.to_dict()
    return {
        "name": getattr(desc, "name", ""),
        "version": getattr(desc, "version", ""),
        "coordinate_convention": getattr(desc, "coordinate_convention", ""),
        "camera_space": getattr(desc, "camera_space", ""),
        "sampling": getattr(desc, "sampling", ""),
        "transfer_function": getattr(desc, "transfer_function", ""),
        "null_handling": getattr(desc, "null_handling", ""),
        "reference_output": getattr(desc, "reference_output", ""),
        "verified_on_gpu": bool(getattr(desc, "verified_on_gpu", False)),
        "offline_only": bool(getattr(desc, "offline_only", False)),
        "unverified_dependencies": list(
            getattr(desc, "unverified_dependencies", ()) or ()),
    }


def require_eligible_backend(backend) -> Dict[str, Any]:
    """正式采集入口闸门：离线合成或未上机核验的后端必须明确拒绝。"""
    identity = backend_identity(backend)
    if identity["offline_only"]:
        raise BackendContractError(
            "离线合成后端不可用于正式采集: %s" % identity["name"])
    if not identity["verified_on_gpu"]:
        raise BackendContractError(
            "后端尚未上机核验（坐标/采样/传递函数/空值/参考图）: %s; 未验证依赖: %s"
            % (identity["name"], ", ".join(identity["unverified_dependencies"])))
    return identity


def _emit(factory, sink, kind, timestamp, request, **payload):
    sink.emit(factory.make(
        kind, timestamp, request_id=request.request_id,
        session_id=request.session_id, input_seq=request.input_seq,
        scope="pipeline", **payload))


def _clip_payload(clip: Optional[ClipPlane]):
    return list(clip.to_tuple()) if clip is not None else None


def render_to_png(backend: VolumeRaycastBackend, accessor: VolumeAccessor,
                  camera: Camera, quality: QualityState, request: RenderRequest,
                  clock: ClockSource, sink,
                  data_ready_at: Optional[Timestamp] = None,
                  require_verified: bool = False, *, diagnostic: bool = False) -> RenderOutput:
    """调用后端 → 读回 → 编码 → PNG → 数据就绪，全程按真实事件埋点。

    require_verified=True 时在渲染前要求后端已上机核验且非离线合成；
    默认仅允许离线合成。真实诊断须显式 diagnostic=True，不能与采集模式混用。
    """
    if diagnostic and require_verified:
        raise BackendContractError("诊断和采集不能混用")
    identity = backend_identity(backend)
    if diagnostic:
        if identity["offline_only"]:
            raise BackendContractError("真实诊断拒绝合成后端")
    elif require_verified or not identity["offline_only"]:
        identity = require_eligible_backend(backend)
    if request.version.key()[:2] != (request.session_id, request.input_seq):
        raise BackendContractError("请求版本与会话或输入序号不符")
    if quality.encode_tier.lower() != "png":
        raise BackendContractError("本流水线仅支持 PNG")
    target = backend.backend if isinstance(backend, RealBackendAdapter) else backend
    kwargs = {}
    if isinstance(target, LegacyVTKBackend):
        target.validate_scene(accessor, camera, request.scene_state)
        if not isinstance(clock, HostClockSource) or clock.endpoint != Endpoint.SERVER:
            raise BackendContractError("旧后端必须使用服务端 HostClockSource")
        kwargs["transfer_function_id"] = request.scene_state.transfer_function_id
        identity["binding"] = target.verification_identity()
    clip = parse_clip_plane(getattr(request.scene_state, "clipping", None))
    if type(quality.width) is not int or type(quality.height) is not int \
            or quality.width <= 0 or quality.height <= 0:
        raise ValueError("quality 尺寸必须为正整数")
    if type(quality.sample_step) not in (int, float) \
            or not math.isfinite(quality.sample_step) or quality.sample_step <= 0:
        raise ValueError("quality.sample_step 必须为正数")

    factory = EventFactory(prefix="srv")
    base_payload = {
        "backend": identity,
        "diagnostic": diagnostic,
        "scene_signature": request.scene_state.signature(),
        "quality": quality.to_dict(),
        "version": request.version.to_dict(),
        "clipping_raw": getattr(request.scene_state, "clipping", None),
        "transfer_function_id": getattr(request.scene_state,
                                        "transfer_function_id", None),
        "field": getattr(request.scene_state, "field", None),
        "data_version": getattr(request.scene_state, "data_version", None),
    }
    started = clock.now()
    _emit(factory, sink, EventKind.SERVER_RENDER_START, started, request,
          clip=_clip_payload(clip), **base_payload)

    raw = backend.render(accessor, camera, quality, clip=clip, **kwargs)
    if raw is None or not hasattr(raw, "width") or not hasattr(raw, "height"):
        raise BackendContractError("后端未返回合法 RawFrame")
    if int(raw.width) != quality.width or int(raw.height) != quality.height:
        raise BackendContractError(
            "后端输出尺寸 %sx%s 与质量要求 %sx%s 不一致" %
            (raw.width, raw.height, quality.width, quality.height))
    frame_meta = dict(getattr(raw, "metadata", {}) or {})
    if isinstance(target, LegacyVTKBackend):
        # EGL 子进程与父进程同机 monotonic。不能用两次 RPC 返回后的读数估算绘制/读回。
        timing = frame_meta["legacy_timing"]
        drawn = replace(started, value=timing["rendered_ns"] / 1e9)
        readback = replace(started, value=timing["ready_ns"] / 1e9)
        if not started.value <= drawn.value <= readback.value <= clock.now().value:
            raise BackendContractError("工作者绘制或读回时钟异常")
    else:
        drawn, readback = clock.now(), clock.now()
    _emit(factory, sink, EventKind.SERVER_RENDER_DONE, drawn, request,
          **base_payload)
    _emit(factory, sink, EventKind.SERVER_READBACK_DONE, readback, request,
          width=int(raw.width), height=int(raw.height),
          frame_metadata=frame_meta, **base_payload)

    png = encode_png_rgb(raw.rows, int(raw.width), int(raw.height))
    encoded = clock.now()
    digest = hashlib.sha256(png).hexdigest()
    _emit(factory, sink, EventKind.SERVER_ENCODE_DONE, encoded, request,
          width=int(raw.width), height=int(raw.height),
          png_bytes=len(png), sha256=digest, payload_sha256=digest,
          **base_payload)
    ready = data_ready_at if data_ready_at is not None else clock.now()
    _emit(factory, sink, EventKind.SERVER_DATA_READY, ready, request,
          width=int(raw.width), height=int(raw.height), png_bytes=len(png),
          sha256=digest, payload_sha256=digest, **base_payload)

    return RenderOutput(
        png_bytes=png, width=int(raw.width), height=int(raw.height),
        sha256=digest, quality=quality, scene_signature=request.scene_state.signature(),
        version_key=request.version.key(), produced_at=ready,
        backend_identity=identity, frame_metadata=frame_meta,
    )
