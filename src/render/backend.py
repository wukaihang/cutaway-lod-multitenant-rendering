"""体光线投射后端适配：真实后端以契约接入，离线用纯 Python 合成后端校验。

冻结条件（设计 §2.2）由 BackendDescriptor 记录：统一坐标、采样、传递函数、
空值与参考图输出。未上机验证的依赖显式登记，不默认认为已验证。
"""
import math
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Tuple

from .png import encode_png_rgb
from ..protocol.states import QualityState


@dataclass(frozen=True)
class BackendDescriptor:
    name: str
    version: str
    coordinate_convention: str = "zyx"   # 体数组轴序
    camera_space: str = "xyz"             # 相机参数空间
    sampling: str = ""
    transfer_function: str = ""
    null_handling: str = ""
    reference_output: str = ""
    verified_on_gpu: bool = False
    offline_only: bool = False
    unverified_dependencies: Tuple[str, ...] = ()

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "version": self.version,
            "coordinate_convention": self.coordinate_convention,
            "camera_space": self.camera_space,
            "sampling": self.sampling,
            "transfer_function": self.transfer_function,
            "null_handling": self.null_handling,
            "reference_output": self.reference_output,
            "verified_on_gpu": self.verified_on_gpu,
            "offline_only": self.offline_only,
            "unverified_dependencies": list(self.unverified_dependencies),
        }


class BackendContractError(RuntimeError):
    """真实后端不满足适配契约。"""


class BackendUnavailableError(BackendContractError):
    """真实后端或其依赖不可用；必须显式失败，禁止回退到合成后端。"""

    def __init__(self, message: str, missing=()):
        super().__init__(message)
        self.missing = tuple(missing)


@dataclass
class RawFrame:
    rows: Any                 # 可迭代的 RGB 行
    width: int
    height: int
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class Camera:
    # 默认沿 +z 穿过 6³ 合成体中心；真实相机由调用方按后端约定提供。
    eye: Tuple[float, float, float] = (2.5, 2.5, -1.0)
    target: Tuple[float, float, float] = (2.5, 2.5, 2.5)
    up: Tuple[float, float, float] = (0.0, 1.0, 0.0)
    fov_deg: float = 45.0

    def basis(self) -> Tuple[Tuple[float, float, float],
                             Tuple[float, float, float],
                             Tuple[float, float, float]]:
        """返回正交归一 (forward, right, up)，并拒绝退化相机。"""
        if len(self.eye) != 3 or len(self.target) != 3 or len(self.up) != 3:
            raise ValueError("相机 eye/target/up 必须为三维")
        if not all(math.isfinite(float(v)) for v in (*self.eye, *self.target, *self.up)):
            raise ValueError("相机参数必须有限")
        if not (math.isfinite(float(self.fov_deg)) and 0.0 < float(self.fov_deg) < 180.0):
            raise ValueError("相机 fov_deg 必须在 (0, 180) 内")
        forward = _sub(self.target, self.eye)
        length = _norm(forward)
        if length <= 1e-12:
            raise ValueError("相机 eye 与 target 重合")
        forward = _scale(forward, 1.0 / length)
        up_norm = _norm(self.up)
        if up_norm <= 1e-12:
            raise ValueError("相机 up 不能为零向量")
        up_in = _scale(self.up, 1.0 / up_norm)
        up_orth = _sub(up_in, _scale(forward, _dot(up_in, forward)))
        up_len = _norm(up_orth)
        if up_len <= 1e-9:
            raise ValueError("相机 up 与视线平行，无法建立基向量")
        up_orth = _scale(up_orth, 1.0 / up_len)
        right = _normalize(_cross(forward, up_orth))
        up = _cross(right, forward)
        return forward, right, up


@dataclass(frozen=True)
class ClipPlane:
    """半空间裁剪：normal 在数组索引 xyz 坐标下，nx*x+ny*y+nz*z >= offset。"""
    nx: float
    ny: float
    nz: float
    offset: float

    def contains(self, x: float, y: float, z: float) -> bool:
        return self.nx * x + self.ny * y + self.nz * z >= self.offset

    def to_tuple(self) -> Tuple[float, float, float, float]:
        return (self.nx, self.ny, self.nz, self.offset)


def parse_clip_plane(clipping: Any) -> Optional[ClipPlane]:
    """解析场景裁剪；规范形式见 docs/protocols/render_backend.md。

    仅识别四元组 (nx,ny,nz,d) 或 dict(normal/offset 或 n/d)。其他不透明
    JSON（如仅含布局标签的 {"axis": "y"}）不含几何裁剪面，返回 None 但
    由调用方保留原始 clipping 供场景签名与日志使用。
    """
    if clipping is None:
        return None
    values = None
    if isinstance(clipping, (tuple, list)):
        if len(clipping) != 4:
            raise ValueError("裁剪四元组必须为 (nx,ny,nz,offset)")
        values = clipping
    elif isinstance(clipping, dict):
        if "normal" in clipping:
            normal = clipping.get("normal")
            offset = clipping.get("offset", clipping.get("d"))
        elif "n" in clipping:
            normal = clipping.get("n")
            offset = clipping.get("d", clipping.get("offset"))
        else:
            return None
        if not isinstance(normal, (tuple, list)) or len(normal) != 3:
            raise ValueError("裁剪 normal 必须为三维")
        if offset is None:
            raise ValueError("裁剪缺少 offset/d")
        values = (normal[0], normal[1], normal[2], offset)
    else:
        raise ValueError("无法解析的裁剪对象: %r" % (clipping,))
    try:
        nx, ny, nz, offset = (float(v) for v in values)
    except (TypeError, ValueError):
        raise ValueError("裁剪参数必须为数值")
    if not all(math.isfinite(v) for v in (nx, ny, nz, offset)):
        raise ValueError("裁剪参数必须有限")
    if math.sqrt(nx * nx + ny * ny + nz * nz) <= 1e-12:
        raise ValueError("裁剪法向量不能为零")
    return ClipPlane(nx, ny, nz, offset)


def _first_attr(obj, names):
    for name in names:
        value = getattr(obj, name, None)
        if value is not None:
            return value
    return None


_SPACING_ITEM = re.compile(
    r"(spacing(?:_[A-Za-z]+)*)\s*=\s*[\(\[]\s*([^\)\]]*)[\)\]]")
_NUMBER = re.compile(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?")


def _nums_in(text: str) -> Tuple[float, ...]:
    return tuple(float(v) for v in _NUMBER.findall(text))


def _parse_spacing(text: str) -> Tuple[float, float, float]:
    """把登记字符串解析为 ZYX 间距（z,y,x）。

    优先级：显式 zyx 标签 > 显式 xyz 标签（反转成 zyx）> 无轴标签的 spacing。
    D6 同时登记 spacing_m_xyz 与 spacing_m_zyx 时必须取 zyx，不能误取 xyz。
    """
    entries = [(m.group(1).lower(), _nums_in(m.group(2)))
               for m in _SPACING_ITEM.finditer(str(text))]
    zyx = [nums for label, nums in entries if "zyx" in label and len(nums) == 3]
    xyz = [nums for label, nums in entries if "xyz" in label and len(nums) == 3]
    generic = [nums for label, nums in entries
               if "zyx" not in label and "xyz" not in label and len(nums) == 3]
    if zyx:
        result = zyx[0]
    elif xyz:
        result = tuple(reversed(xyz[0]))
    elif generic:
        result = generic[0]
    elif entries and any("spacing" in label for label, _ in entries):
        raise ValueError("无法从登记字符串解析三维间距: %r" % (text,))
    else:
        result = (1.0, 1.0, 1.0)
    if len(result) != 3 or any(not math.isfinite(v) or v <= 0 for v in result):
        raise ValueError("间距必须为三个正的有限数: %r" % (text,))
    return float(result[0]), float(result[1]), float(result[2])


def _shape_of(arr):
    shape = getattr(arr, "shape", None)
    if shape is not None:
        return tuple(shape)
    result = []
    cur = arr
    while True:
        try:
            n = len(cur)
        except (TypeError, AttributeError):
            break
        result.append(n)
        if n == 0:
            break
        cur = cur[0]
    return tuple(result)


def _is_missing(value, fill_value) -> bool:
    if value is None:
        return True
    if fill_value is None:
        return False
    if isinstance(value, float) and math.isnan(value) \
            and isinstance(fill_value, float) and math.isnan(fill_value):
        return True
    try:
        return value == fill_value
    except Exception:
        return False


@dataclass
class VolumeAccessor:
    """ZYX 体数组 + 字段掩码 + 间距，对接 ENG-003 的 VolumeView。

    类别字段（field_kind='categorical'）不得插值，真实后端须读取该标记。
    spacing_raw 保留源登记字符串，避免把 D5 的 xyz 间距误当作 zyx。
    """
    array: Any
    spacing_zyx: Tuple[float, float, float]
    field_mask: Any = None
    asset_id: str = ""
    field_name: str = ""
    field_kind: str = ""
    spacing_raw: str = ""
    fill_value: Any = None
    mask_rule: str = ""
    axis_order: str = "zyx"

    def __post_init__(self):
        if self.spacing_zyx is None or len(tuple(self.spacing_zyx)) != 3:
            raise ValueError("spacing_zyx 必须为三个数值")
        self.spacing_zyx = tuple(float(v) for v in self.spacing_zyx)
        if any(not math.isfinite(v) or v <= 0 for v in self.spacing_zyx):
            raise ValueError("spacing_zyx 必须为三个正的有限数")

    def shape_zyx(self) -> Tuple[int, int, int]:
        shape = _shape_of(self.array)
        if len(shape) != 3:
            raise ValueError("体数组需为 ZYX 三维，实际 shape=%r" % (shape,))
        return shape[0], shape[1], shape[2]

    def value(self, x: int, y: int, z: int):
        """最近邻取值；顺序为数组轴序 z,y,x。"""
        try:
            return self.array[z, y, x]
        except Exception:
            return self.array[z][y][x]

    def masked(self, x: int, y: int, z: int) -> bool:
        """返回 True 表示该体素有效可参与绘制；False 表示掩码/空值跳过。"""
        raw_mask = getattr(self.array, "mask", None)
        if raw_mask is not None:
            try:
                if bool(raw_mask[z, y, x]):
                    return False
            except Exception:
                try:
                    if bool(raw_mask[z][y][x]):
                        return False
                except Exception:
                    pass
        if self.field_mask is not None:
            try:
                valid = bool(self.field_mask[z, y, x])
            except Exception:
                valid = bool(self.field_mask[z][y][x])
            if not valid:
                return False
        try:
            value = self.value(x, y, z)
        except Exception:
            return False
        return not _is_missing(value, self.fill_value)

    @classmethod
    def from_volume_view(cls, view, field_name: Optional[str] = None) -> "VolumeAccessor":
        """对接 ENG-003 的 VolumeView（spec/arrays/meta/loaded，惰性已 load）。

        不写共享源；未 load 的视图直接拒绝，避免隐式触发原始数据读入。
        """
        if not getattr(view, "loaded", False):
            raise ValueError("VolumeView 未 load，拒绝隐式读取原始数据")
        arrays = getattr(view, "arrays", None) or {}
        if not arrays:
            raise ValueError("VolumeView.arrays 为空")

        chosen = field_name
        if chosen is None:
            names = list(getattr(view, "field_names", ()) or ())
            candidates = names or list(arrays.keys())
            if len(candidates) != 1:
                raise ValueError("存在多个字段，必须显式指定 field_name: %r" % candidates)
            chosen = candidates[0]
        if chosen not in arrays:
            raise ValueError("字段未加载: %s" % chosen)

        arr = arrays[chosen]
        meta = (getattr(view, "meta", None) or {}).get(chosen, {})
        spec = getattr(view, "spec", None)
        asset = getattr(spec, "asset_id", None) or _first_attr(view, ("asset_id", "dataset_id"))
        spacing_raw = str(getattr(spec, "spacing", "") or "")
        field_mask = meta.get("field_mask")
        if field_mask is None:
            field_mask = _first_attr(view, ("field_mask", "mask"))
        fill_value = meta.get("mask_value", meta.get("fill_value"))
        mask_rule = str(meta.get("mask_rule", "") or "")
        axis_order = str(meta.get("axis_order", "zyx") or "zyx")
        return cls(
            array=arr,
            spacing_zyx=_parse_spacing(spacing_raw),
            field_mask=field_mask,
            asset_id=str(asset or ""),
            field_name=str(chosen),
            field_kind=str(meta.get("kind", "") or ""),
            spacing_raw=spacing_raw,
            fill_value=fill_value,
            mask_rule=mask_rule,
            axis_order=axis_order,
        )


class VolumeRaycastBackend(ABC):
    descriptor: BackendDescriptor

    @abstractmethod
    def render(self, accessor: VolumeAccessor, camera: Camera,
               quality: QualityState, clip: Optional[ClipPlane] = None) -> RawFrame:
        raise NotImplementedError

    def capabilities(self) -> Dict[str, Any]:
        desc = self.descriptor
        return {"descriptor": desc.to_dict() if hasattr(desc, "to_dict") else vars(desc)}


_REQUIRED_ATTRS = ("descriptor", "render", "capabilities")


def verify_backend_contract(obj) -> list:
    """只检查契约，不执行渲染、不操作 GPU。返回问题列表，空表示通过。"""
    issues = []
    for name in _REQUIRED_ATTRS:
        if not hasattr(obj, name):
            issues.append("缺少属性 %s" % name)
    if hasattr(obj, "render") and not callable(obj.render):
        issues.append("render 不可调用")
    if hasattr(obj, "capabilities") and not callable(obj.capabilities):
        issues.append("capabilities 不可调用")
    desc = getattr(obj, "descriptor", None)
    if desc is not None and not hasattr(desc, "coordinate_convention"):
        issues.append("descriptor 缺少 coordinate_convention")
    return issues


class RealBackendAdapter:
    """把满足契约的真实后端接入统一调用；不上机则不标记已验证。"""
    def __init__(self, backend):
        issues = verify_backend_contract(backend)
        if issues:
            raise BackendContractError("后端契约不通过: " + "; ".join(issues))
        self.backend = backend
        self.descriptor = backend.descriptor

    def require_gpu_verification(self) -> None:
        """真实采集前必须完成的显式闸门；未验证则拒绝。"""
        if self.descriptor.offline_only:
            raise BackendContractError("离线合成后端不可用作实验后端: " + self.descriptor.name)
        if not self.descriptor.verified_on_gpu:
            raise BackendContractError(
                "后端尚未上机核验（坐标/采样/传递函数/空值/参考图）: " +
                ", ".join(self.descriptor.unverified_dependencies))

    def render(self, accessor: VolumeAccessor, camera: Camera,
               quality: QualityState, clip: Optional[ClipPlane] = None, **kwargs) -> RawFrame:
        return self.backend.render(accessor, camera, quality, clip=clip, **kwargs)

    def capabilities(self) -> Dict[str, Any]:
        return self.backend.capabilities()


class BackendRegistry:
    def __init__(self):
        self._factories: Dict[str, Any] = {}

    def register(self, name: str, factory) -> None:
        self._factories[name] = factory

    def names(self) -> Tuple[str, ...]:
        return tuple(self._factories.keys())

    def create(self, name: str, **kwargs):
        if name not in self._factories:
            raise KeyError("未注册后端: %s" % name)
        return self._factories[name](**kwargs)


# ---- 纯 Python 合成后端：仅用于离线功能校验，不是实验后端 ----

def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _scale(a, s):
    return (a[0] * s, a[1] * s, a[2] * s)


def _add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _norm(a):
    return math.sqrt(_dot(a, a))


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


def _normalize(a):
    n = _norm(a)
    return (a[0] / n, a[1] / n, a[2] / n) if n else (0.0, 0.0, 1.0)


def _intersect_box(origin, direction, lo, hi):
    t_enter = -float("inf")
    t_exit = float("inf")
    for axis in range(3):
        o = origin[axis]
        d = direction[axis]
        if abs(d) <= 1e-15:
            if o < lo[axis] or o > hi[axis]:
                return None
            continue
        t1 = (lo[axis] - o) / d
        t2 = (hi[axis] - o) / d
        if t1 > t2:
            t1, t2 = t2, t1
        t_enter = max(t_enter, t1)
        t_exit = min(t_exit, t2)
        if t_enter > t_exit:
            return None
    t_enter = max(t_enter, 0.0)
    if t_exit < t_enter:
        return None
    return t_enter, t_exit


class SyntheticRaycastBackend(VolumeRaycastBackend):
    """CPU 最大强度投影合成后端，仅在体素索引空间做功能校验。

    不产生实验数值；descriptor.offline_only=True 且 verified_on_gpu=False。
    支持相机基向量/fov、采样步长、裁剪与 ZYX 间距传递校验，但间距只作为
    元数据传递并在索引空间步进，不是物理间距渲染器。
    """
    MAX_PIXELS = 256 * 256

    def __init__(self, window_lo: float = 0.0, window_hi: float = 1.0):
        if not window_hi > window_lo:
            raise ValueError("window_hi 必须大于 window_lo")
        self.window_lo = window_lo
        self.window_hi = window_hi
        self.descriptor = BackendDescriptor(
            name="synthetic-cpu-mip", version="0.2-offline",
            coordinate_convention="zyx", camera_space="xyz-index",
            sampling="nearest-neighbour MIP, quality.sample_step in index space",
            transfer_function="linear gray window",
            null_handling="masked/fill voxels skipped",
            reference_output="none",
            verified_on_gpu=False, offline_only=True,
            unverified_dependencies=(
                "real GPU raycast backend", "transfer-function parity",
                "reference image output", "cross-machine clock sync",
            ))

    def render(self, accessor: VolumeAccessor, camera: Camera,
               quality: QualityState, clip: Optional[ClipPlane] = None) -> RawFrame:
        sz, sy, sx = accessor.shape_zyx()
        width, height = int(quality.width), int(quality.height)
        if width <= 0 or height <= 0:
            raise ValueError("渲染尺寸必须为正: %sx%s" % (width, height))
        if width * height > self.MAX_PIXELS:
            raise ValueError("CPU 合成后端仅支持小样本（<= %d 像素）" % self.MAX_PIXELS)
        step = float(quality.sample_step)
        if not math.isfinite(step) or step <= 0:
            raise ValueError("quality.sample_step 必须为正的有限数: %r" % quality.sample_step)
        if clip is not None and not isinstance(clip, ClipPlane):
            clip = parse_clip_plane(clip)
        forward, right, upv = camera.basis()
        distance = _norm(_sub(camera.target, camera.eye))
        half_height = distance * math.tan(math.radians(float(camera.fov_deg)) / 2.0)
        half_width = half_height * (float(width) / float(height))
        lo = (0.0, 0.0, 0.0)
        hi = (float(sx - 1), float(sy - 1), float(sz - 1))
        extent_len = max(_norm(_sub(hi, lo)), 1.0)
        max_steps = int(math.ceil(extent_len / step)) + 1
        rows = []
        span = self.window_hi - self.window_lo
        for py in range(height):
            v = 1.0 - (py + 0.5) / height * 2.0
            row = []
            for px in range(width):
                u = (px + 0.5) / width * 2.0 - 1.0
                ray_dir = _normalize(_add(
                    _scale(forward, distance),
                    _add(_scale(right, u * half_width),
                         _scale(upv, v * half_height))))
                hit = _intersect_box(camera.eye, ray_dir, lo, hi)
                best = None
                if hit is not None:
                    t_enter, t_exit = hit
                    t = t_enter
                    count = 0
                    while t <= t_exit + 1e-12 and count <= max_steps:
                        p = _add(camera.eye, _scale(ray_dir, t))
                        gx, gy, gz = int(round(p[0])), int(round(p[1])), int(round(p[2]))
                        if 0 <= gx < sx and 0 <= gy < sy and 0 <= gz < sz:
                            if clip is None or clip.contains(gx, gy, gz):
                                if accessor.masked(gx, gy, gz):
                                    value = accessor.value(gx, gy, gz)
                                    try:
                                        value = float(value)
                                    except (TypeError, ValueError):
                                        value = None
                                    if value is not None and math.isfinite(value) \
                                            and (best is None or value > best):
                                        best = value
                        t += step
                        count += 1
                if best is None:
                    gray = 0
                else:
                    gray = int(max(0, min(255, (best - self.window_lo)
                                    / (span + 1e-12) * 255)))
                row.append((gray, gray, gray))
            rows.append(row)
        metadata = {
            "backend_name": self.descriptor.name,
            "sample_step": step,
            "clip": clip.to_tuple() if clip is not None else None,
            "spacing_zyx": tuple(accessor.spacing_zyx),
            "spacing_raw": accessor.spacing_raw,
            "field_kind": accessor.field_kind,
            "field_name": accessor.field_name,
            "fov_deg": float(camera.fov_deg),
            "camera_basis": {"forward": forward, "right": right, "up": upv},
            "quality": quality.to_dict(),
        }
        return RawFrame(rows, width, height, metadata=metadata)
