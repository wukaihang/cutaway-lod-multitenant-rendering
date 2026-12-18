"""离线合成 WebGL2 runtime：仅作控制流功能校验，不产生实验数值。

它实现与 volume_preview.js 相同的方法面（init/uploadVolume/setTransfer/setView/
render/info/dispose），但在 CPU 上用小型合成数组走通调用与事件路径。
时间戳来自注入的 ManualClockSource，明确标注 LOGICAL / 离线合成，
不构成浏览器实测或 Mac 实测结果，也不得写入实验主表。
"""
from typing import Any, Dict, Sequence

from src.protocol import ClockDomain, Endpoint, ManualClockSource
from .webgl2_preview import PreviewRuntime, validate_assets


class _SyntheticInstance:
    def __init__(self, on_event, clock: ManualClockSource):
        self._on_event = on_event
        self._clock = clock
        self._ready = False
        self._shape = None
        self._categorical = False
        self._view: Dict[str, Any] = {"step": 0.004}

    def init(self, config):
        if not config.get("vertexSource") or not config.get("fragmentSource"):
            raise ValueError("MISSING_SHADER_SOURCE")
        self._ready = True
        return {"ok": True, "version": "synthetic-webgl2-offline"}

    def uploadVolume(self, opts):
        shape = list(opts["shape"])
        data = opts["data"]
        try:
            size = len(data)
        except TypeError:
            raise ValueError("DATA_SIZE_MISMATCH")
        if size != shape[0] * shape[1] * shape[2]:
            raise ValueError("DATA_SIZE_MISMATCH")
        self._shape = shape
        self._categorical = bool(opts.get("categorical"))
        return {"ok": True, "info": {"shape": shape,
                                     "categorical": self._categorical}}

    def setTransfer(self, stops):
        if not stops or len(stops) < 2:
            raise ValueError("BAD_TRANSFER")
        return {"ok": True}

    def setView(self, opts):
        if "step" in opts:
            self._view["step"] = float(opts["step"])
        return {"ok": True}

    def render(self):
        if not self._ready or self._shape is None:
            raise ValueError("NOT_READY")
        ts = self._clock.now()
        payload = {
            "presented_at_ms": ts.value,
            "clock_domain": ClockDomain.LOGICAL.value,
            "note": "离线合成呈现代理：仅功能校验，非实验数值、非 Mac 实测",
            "shape": self._shape,
            "categorical": self._categorical,
            "step": self._view["step"],
        }
        if self._on_event:
            self._on_event("client_proxy_presented", payload)
        return {"presentedAtMs": ts.value}

    def info(self):
        return {"version": "synthetic-webgl2-offline", "max3d": 2048,
                "floatLinear": False, "note": "离线合成，不代表任何设备实测"}

    def dispose(self):
        self._ready = False
        return {"ok": True}


class SyntheticPreviewRuntime(PreviewRuntime):
    """CPU 合成 runtime；values 为逻辑时间戳序列。

    invoke 契约与浏览器桥一致：
        invoke(module_handle, "createCh3Preview", canvas_ref, on_event) -> 实例
        invoke(instance, "init"/"uploadVolume"/..., *args) -> 方法结果
    """

    def __init__(self, presented_values: Sequence[float] = (0.0, 1.0, 2.0, 3.0)):
        validate_assets()
        values = list(presented_values)
        self._clock = ManualClockSource(
            values, host="offline-synthetic", endpoint=Endpoint.CLIENT,
            domain=ClockDomain.LOGICAL,
            notes=["离线功能校验，非实验数值"] * len(values),
        )

    def evaluate(self, js_source: str) -> str:
        for token in ("webgl2", "createCh3Preview", "texImage3D"):
            if token not in js_source:
                raise ValueError("JS 资产缺关键构造: %s" % token)
        return "synthetic-module"

    def invoke(self, module_handle: Any, method: str, *args) -> Any:
        if module_handle == "synthetic-module" and method == "createCh3Preview":
            canvas_ref, on_event = args[0], args[1]
            return _SyntheticInstance(on_event, self._clock)
        if isinstance(module_handle, _SyntheticInstance):
            fn = getattr(module_handle, method, None)
            if fn is None:
                raise AttributeError("未知预览方法: %s" % method)
            return fn(*args)
        raise ValueError("非法 runtime 调用: %s" % method)
