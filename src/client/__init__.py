"""DELEGATE-ENG-005 端侧包：WebGL2 体预览与呈现代理事件。

硬约束（设计 §2.2、§6.1、§8.1）：
- 端侧预览为 WebGL2 三维纹理体绘制；浏览器呈现事件只报告软件呈现代理时延，
  不推断物理显示时间，不冒充 Mac 实测。
- 本包不运行实验、不启动服务、不操作 GPU；离线功能校验只用 CPU 小型合成样本。
- 所有对外事件经 src.protocol 的真实数据结构产生，供 ENG-004 直接对接。
"""
from .shaders import VOLUME_VERTEX_GLSL, VOLUME_FRAGMENT_GLSL, REQUIRED_GL_TOKENS
from .webgl2_preview import (
    PreviewAssetError, WebGL2Preview, PreviewEventBridge,
    load_js_source, validate_assets, make_proxy_quality,
)
from .synthetic_driver import SyntheticPreviewRuntime

__all__ = [
    "VOLUME_VERTEX_GLSL", "VOLUME_FRAGMENT_GLSL", "REQUIRED_GL_TOKENS",
    "PreviewAssetError", "WebGL2Preview", "PreviewEventBridge",
    "load_js_source", "validate_assets", "make_proxy_quality",
    "SyntheticPreviewRuntime",
]
