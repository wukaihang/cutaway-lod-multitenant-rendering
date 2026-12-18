"""WebGL2 端侧体预览的 Python 驱动与协议事件桥。

实际可调用路径：
    runtime = <实现 PreviewRuntime 的浏览器/Pyodide 桥>
    preview = WebGL2Preview.create(runtime, canvas_ref, preview_host="client-mac")
    preview.init()
    preview.upload_volume(data_float32, shape_zyx=(z, y, x), categorical=False)
    preview.set_transfer([...]); preview.set_view(camera_obj=[1.6,0,0]); preview.render()

runtime 由调用方注入，本模块不启动浏览器/服务、不操作 GPU、不联网。
离线功能校验用 SyntheticPreviewRuntime（见 synthetic_driver.py），只产软件呈现代理事件。
"""
import os
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from src.protocol import (
    ClockDomain, Endpoint, Event, EventFactory, EventKind, QualityState, Timestamp,
)
from .shaders import (
    REQUIRED_GL_TOKENS, VOLUME_FRAGMENT_GLSL, VOLUME_VERTEX_GLSL,
)

_JS_NAME = "volume_preview.js"


class PreviewAssetError(ValueError):
    """预览资产（着色器/JS）不完整或不满足 WebGL2 硬约束。"""


def load_js_source() -> str:
    """读取同目录下的 WebGL2 JS 模块源（只读，不联网）。"""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), _JS_NAME)
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


def validate_assets() -> Dict[str, bool]:
    """静态核验 GL 关键构造；任一缺失即 fail closed。

    这只是资产完整性检查；真实着色器编译/纹理上传必须在注入的 WebGL2 runtime 中完成。
    """
    js = load_js_source()
    glsl = VOLUME_VERTEX_GLSL + "\n" + VOLUME_FRAGMENT_GLSL
    corpus = js + "\n" + glsl
    result = {}
    missing = []
    for name, token in REQUIRED_GL_TOKENS.items():
        ok = token in corpus
        result[name] = ok
        if not ok:
            missing.append("%s(缺 %r)" % (name, token))
    if missing:
        raise PreviewAssetError("WebGL2 预览资产不完整: " + "; ".join(missing))
    return result


class PreviewRuntime(ABC):
    """注入式 JS 运行时契约。浏览器桥、Pyodide 或离线合成器均可实现。"""

    @abstractmethod
    def evaluate(self, js_source: str) -> Any:
        """求值模块源，返回可供 invoke 的模块句柄。"""

    @abstractmethod
    def invoke(self, module_handle: Any, method: str, *args) -> Any:
        """调用模块实例上的方法。"""


@dataclass
class PreviewEvent:
    """JS 侧回调的呈现代理事件，尚未转成协议 Event。"""
    kind: str
    payload: Dict[str, Any] = field(default_factory=dict)


class PreviewEventBridge:
    """把 WebGL2 呈现代理事件接到 src.protocol 的真实 Event 上。

    - 浏览器呈现事件标注 BROWSER_PROXY 时钟域，仅软件语义。
    - 不把代理事件写成 CLIENT_VALID_FIRST；合格性由协同层按 K_s/K_v/K_q 判定。
    """

    def __init__(self, host: str, session_id: Optional[str] = None,
                 sink: Optional[Any] = None):
        self.host = host
        self.session_id = session_id
        self.sink = sink
        self.events: List[Event] = []
        self.factory = EventFactory("px")
        self.raw = []
        self.pending = None

    def handle(self, kind: str, payload: Dict[str, Any],
               request_id: Optional[str] = None,
               input_seq: Optional[int] = None) -> Optional[Event]:
        self.raw.append({"kind": kind, "payload": dict(payload)})
        if kind != "client_proxy_presented":
            return None
        if self.pending is not None:
            request_id, input_seq = self.pending
        value = payload.get("presented_at_ms")
        if type(value) not in (int, float) or value < 0:
            raise PreviewAssetError("缺少有效的 presented_at_ms")
        domain = ClockDomain(payload.get("clock_domain", "browser_proxy"))
        if domain not in (ClockDomain.LOGICAL, ClockDomain.BROWSER_PROXY):
            raise PreviewAssetError("未知预览时钟域")
        ts = Timestamp(value if domain == ClockDomain.LOGICAL else value / 1000,
                       domain, Endpoint.CLIENT, self.host,
                       str(payload.get("note", "浏览器呈现代理，仅软件语义")))
        event = self.factory.make(
            EventKind.CLIENT_PROXY_PRESENTED, ts, request_id, self.session_id,
            input_seq, scope="preview", **payload)
        self.events.append(event)
        if self.sink is not None:
            self.sink.emit(event)
        return event


def make_proxy_quality(level: str, width: int, height: int,
                       sample_step: float) -> QualityState:
    """构造端侧代理的 K_q；is_fine=False，精帧由交付路径另行构造。"""
    return QualityState(proxy_level=level, width=int(width), height=int(height),
                        sample_step=float(sample_step), encode_tier="none",
                        is_fine=False)


class WebGL2Preview:
    """对注入 runtime 的 WebGL2 预览实例的可调用封装。"""

    def __init__(self, runtime: PreviewRuntime, module_handle: Any,
                 instance: Any, bridge: PreviewEventBridge):
        self._runtime = runtime
        self._module = module_handle
        self._instance = instance
        self.bridge = bridge

    @classmethod
    def create(cls, runtime: PreviewRuntime, canvas_ref: Any,
               preview_host: str, session_id: Optional[str] = None,
               sink: Optional[Any] = None) -> "WebGL2Preview":
        validate_assets()
        module_handle = runtime.evaluate(load_js_source())
        bridge = PreviewEventBridge(preview_host, session_id=session_id, sink=sink)
        instance = runtime.invoke(module_handle, "createCh3Preview",
                                  canvas_ref, bridge.handle)
        return cls(runtime, module_handle, instance, bridge)

    def _call(self, method: str, *args):
        return self._runtime.invoke(self._instance, method, *args)

    def init(self, transfer=None) -> dict:
        return self._call("init", {
            "vertexSource": VOLUME_VERTEX_GLSL,
            "fragmentSource": VOLUME_FRAGMENT_GLSL,
            "transfer": transfer,
        })

    def upload_volume(self, data, shape_zyx: Sequence[int],
                      categorical: bool = False) -> dict:
        return self._call("uploadVolume", {
            "data": data, "shape": list(shape_zyx), "categorical": bool(categorical),
        })

    def set_transfer(self, stops: Sequence[dict]) -> dict:
        return self._call("setTransfer", list(stops))

    def set_view(self, camera_obj: Sequence[float], **kwargs) -> dict:
        opts = dict(kwargs)
        opts["cameraObj"] = list(camera_obj)
        return self._call("setView", opts)

    def render(self, request_id: Optional[str] = None,
               input_seq: Optional[int] = None) -> dict:
        count = len(self.bridge.events)
        self.bridge.pending = (request_id, input_seq)
        try:
            result = self._call("render")
            if len(self.bridge.events) != count + 1:
                raise PreviewAssetError("缺少唯一的同步呈现回调")
            return result
        finally:
            self.bridge.pending = None

    def info(self) -> dict:
        return self._call("info")

    def dispose(self) -> dict:
        return self._call("dispose")
