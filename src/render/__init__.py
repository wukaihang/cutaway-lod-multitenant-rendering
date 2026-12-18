"""B1 渲染接口层：统一的体光线投射后端适配与 PNG 交付。

本包不运行 GPU 实验；真实后端通过契约校验后以适配器接入，旧仓库
VTK/EGL 后端由 LegacyVTKBackend 显式懒加载（未 start 不接触 GPU），
离线仅用纯 Python 合成后端做功能校验。所有冻结条件见 BackendDescriptor。
"""
from .png import encode_png_rgb, decode_png_rgb, png_info
from .backend import (
    BackendDescriptor, BackendContractError, BackendUnavailableError,
    VolumeRaycastBackend, BackendRegistry, RawFrame, Camera, ClipPlane,
    VolumeAccessor, parse_clip_plane, verify_backend_contract,
    RealBackendAdapter, SyntheticRaycastBackend,
)
from .pipeline import (
    RenderOutput, render_to_png, backend_identity, require_eligible_backend,
)
from .legacy_vtk import LegacyVTKBackend, pilot_accessor

__all__ = [
    "encode_png_rgb", "decode_png_rgb", "png_info",
    "BackendDescriptor", "BackendContractError", "BackendUnavailableError",
    "VolumeRaycastBackend", "BackendRegistry", "RawFrame", "Camera",
    "ClipPlane", "parse_clip_plane", "VolumeAccessor",
    "verify_backend_contract", "RealBackendAdapter", "SyntheticRaycastBackend",
    "RenderOutput", "render_to_png", "backend_identity",
    "require_eligible_backend", "LegacyVTKBackend", "pilot_accessor",
]
