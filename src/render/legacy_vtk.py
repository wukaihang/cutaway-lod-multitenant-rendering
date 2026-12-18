"""旧仓库真实 VTK/EGL GPU 后端的最小只读适配器。

真实后端位于 /home/wukaihang/projects/multi-gpu-geological-rendering/georender/backend/
（engine.py / vtk_renderer.py / codec.py），使用 VTK vtkGPUVolumeRayCastMapper +
EGL 独立进程 + NVML 设备核验。本模块不在导入或实例化时导入旧仓库、不初始化
GPU、不修改旧仓库；只有显式调用 start()/__enter__() 才检查依赖并启动真实设备。

无法对接或依赖缺失时抛出 BackendUnavailableError，绝不回退到合成后端。
"""
import csv
import hashlib
import importlib
import importlib.util
import math
import os
import re
import socket
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Optional

from ..data.catalog import get_dataset
from ..data.fields import field_spec
from .backend import (
    BackendContractError, BackendDescriptor, BackendUnavailableError, parse_clip_plane,
    Camera, ClipPlane, RawFrame, VolumeAccessor, VolumeRaycastBackend,
)

DEFAULT_LEGACY_REPO = "/home/wukaihang/projects/multi-gpu-geological-rendering"

# 新仓库资产/字段 -> 旧后端 ResidencyKey(model_id, field) 的显式映射。
_LEGACY_KEYS = {
    **{
        asset: {
            "attribute__seismic_amplitude": (get_dataset(asset).dataset_id, "amplitude"),
            "labels": (get_dataset(asset).dataset_id, "labels"),
        } for asset in ("D3", "D1")
    },
    "D4": {
        "attribute__seismic_amplitude": ("parihaka-facies-full-z1006-y782-x590-v1", "amplitude"),
        "labels": ("parihaka-facies-full-z1006-y782-x590-v1", "labels"),
    },
    "D5": {
        "vp": ("usgs-sfcvm-v21-1-detailed-250m-v1", "vp"),
        "zone_id": ("usgs-sfcvm-v21-1-detailed-250m-v1", "zone_id"),
    },
    "D6": {
        "strat": ("geotop-v01r6s1-x144-2191-y200-2247-z0-255", "strat"),
        "lithok": ("geotop-v01r6s1-x144-2191-y200-2247-z0-255", "lithok"),
        "onz_lk": ("geotop-v01r6s1-x144-2191-y200-2247-z0-255", "onz_lk"),
    },
    "D7-original": {
        "near_angle_stack_amplitude": ("poseidon-near-z1501-y1536-x1536-v1", "amplitude"),
    },
}

_TRANSFERS = {
    "legacy-amplitude": ("amplitude", 1.0),
    "legacy-amplitude-half-density": ("amplitude", 2.0),
    "legacy-labels": ("labels", 1.0),
}


@dataclass(frozen=True)
class PilotSource:
    """只提供旧后端核对所需的目录元数据，不构造数组或改变正式准入。"""
    asset_id: str
    field_name: str
    field_kind: str
    dataset_id: str
    sha256: str
    spacing_raw: str
    spacing_zyx: tuple = (1.0, 1.0, 1.0)
    axis_order: str = "zyx"

    def shape_zyx(self):
        return get_dataset(self.asset_id).shape_zyx


def pilot_accessor(asset_id="D3", field_name="attribute__seismic_amplitude", *,
                   legacy_repo=None) -> PilotSource:
    """核对两份清单，体文件的实际验证留给旧后端 prepare。"""
    if asset_id not in ("D3", "D1") or field_name not in _LEGACY_KEYS[asset_id]:
        raise BackendContractError("S0 仅支持 D3/D1 的振幅与标签")
    spec = get_dataset(asset_id)
    repo = Path(legacy_repo or os.environ.get("GEORENDER_LEGACY_REPO", DEFAULT_LEGACY_REPO))
    try:
        with (repo / "manifests/datasets.tsv").open(encoding="utf-8") as stream:
            rows = [r for r in csv.DictReader(stream, delimiter="\t")
                    if r.get("proposed_dataset_id") == spec.dataset_id]
    except OSError as exc:
        raise BackendUnavailableError("旧数据清单不可读: %s" % exc) from exc
    shape = "x".join(map(str, spec.shape_zyx))
    crop = spec.crop_xyz.replace("[", "=").replace("]", "").replace(" ", ",")
    if (len(rows) != 1 or not spec.hash.recorded or spec.axis_order != "zyx"
            or spec.spacing != "sample_index; spacing=(1,1,1)"
            or rows[0].get("processed_artifact") != spec.source_path
            or rows[0].get("processed_sha256") != spec.hash.recorded
            or rows[0].get("upstream_shape") != spec.upstream_shape_xyz + " xyz"
            or not rows[0].get("planned_or_actual_shape_zyx", "").startswith(shape + " zyx;")
            or not rows[0].get("conversion", "").endswith("; " + crop + "; xyz-to-zyx")):
        raise BackendContractError("%s 旧清单与登记的版本、路径、轴序、裁剪或哈希不符" % asset_id)
    return PilotSource(asset_id, field_name, field_spec(asset_id, field_name).kind.value,
                       spec.dataset_id, spec.hash.recorded, spec.spacing)


def _check_worker(info, device, expected_uuid, worker_pid):
    mapping = info["mapping"]
    if (info["device"] != device or info["diagnostic"] is not False
            or mapping["mapping_verified"] is not True
            or mapping["mapping_evidence"] != "nvml_graphics_process_pid"
            or mapping["mapping_pid"] != worker_pid or not worker_pid
            or mapping["gpu_uuid"] != expected_uuid
            or info["context"]["gpu_uuid"] != expected_uuid):
        raise BackendContractError("EGL/NVML 工作者 PID、设备或 UUID 与目标不符")


_REQUIRED_MODULES = ("numpy", "vtk", "PIL", "pynvml", "netCDF4")
_UNVERIFIED = (
    "真实 GPU/EGL/VTK/NVML 设备路径未在离线环境执行",
    "旧后端 vtk_renderer.py 硬编码 vtkImageData.SetSpacing(1,1,1)，非单位/非等距物理间距会被显式拒绝",
    "旧后端相机固定 ViewUp=(0,0,1)、视场角 30°，不支持任意 roll/FOV",
    "旧后端 mapper 采样步长在构造时固定，QualityState.sample_step 必须与构造 step 一致",
    "旧后端相机/裁剪坐标按 xyz 索引处理，未实现 ZYX 物理坐标与 spacing 统一",
    "旧后端通过旧 manifests/catalog 自行读入冻结源并校验哈希，不直接使用 VolumeAccessor 数组",
    "旧后端原生 PNG 写入路径（png=True）未接入统一管道，当前只取其 RGB 读回由本层编码 PNG",
    "传递函数与参考图一致性未与冻结参考图逐像素核验",
)


class LegacyVTKBackend(VolumeRaycastBackend):
    """最小化接入旧仓库 VTK/EGL 后端；只在显式 start() 后接触真实设备。"""

    def __init__(self, device: int = 1, *, legacy_repo: Optional[str] = None,
                 expected_gpu_uuid: Optional[str] = None,
                 max_size=(3840, 2160), step: float = 1.0,
                 mapper_mib: int = 4096, timeout: float = 120.0):
        if type(device) is not int or device != 1:
            raise ValueError("第三章预验证仅允许物理 GPU1")
        if not math.isfinite(float(step)) or float(step) <= 0:
            raise ValueError("step 必须为正的有限数")
        self.device = device
        self.expected_gpu_uuid = expected_gpu_uuid
        self.legacy_repo = str(legacy_repo or os.environ.get(
            "GEORENDER_LEGACY_REPO", DEFAULT_LEGACY_REPO))
        self.max_size = tuple(max_size)
        self.step = float(step)
        self.mapper_mib = int(mapper_mib)
        self.timeout = float(timeout)
        self._runtime = None
        self._started = False
        self._identity = None
        self._g1_source = None
        self._prepared = {}
        self._key_cls = None
        self._camera_cls = None
        self._frame_request_cls = None
        self.descriptor = BackendDescriptor(
            name="legacy-vtk-egl",
            version="georender-8704a2e-b1-r1",
            coordinate_convention="zyx",
            camera_space="xyz-index (VTK up=+z, fov=30)",
            sampling="fixed mapper step (constructor); QualityState.sample_step must match",
            transfer_function="legacy per-field palette/window in vtk_renderer.py",
            null_handling="legacy palette/mask rules by field; VolumeAccessor mask not re-passed",
            reference_output="none",
            verified_on_gpu=False,
            offline_only=False,
            unverified_dependencies=_UNVERIFIED,
        )

    @classmethod
    def availability(cls, legacy_repo: Optional[str] = None) -> dict:
        """只读检查旧仓库与 Python 依赖，不导入模块、不初始化 GPU。"""
        repo = Path(legacy_repo or os.environ.get(
            "GEORENDER_LEGACY_REPO", DEFAULT_LEGACY_REPO))
        missing = []
        for path in ("georender/backend/engine.py", "georender/backend/vtk_renderer.py",
                     "georender/gpu_metrics.py", "georender/data/catalog.py",
                     "manifests/datasets.tsv"):
            if not (repo / path).is_file():
                missing.append("旧仓库 %s 不存在: %s" % (path, repo))
        for name in _REQUIRED_MODULES:
            try:
                spec = importlib.util.find_spec(name)
            except (ImportError, ValueError, ModuleNotFoundError):
                spec = None
            if spec is None:
                missing.append("缺少 Python 依赖: %s" % name)
        return {
            "available": not missing,
            "missing": tuple(missing),
            "legacy_repo": str(repo),
            "required_modules": _REQUIRED_MODULES,
        }

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *exc):
        self.close()

    def start(self) -> None:
        if self._started:
            return
        status = self.availability(self.legacy_repo)
        if not status["available"]:
            raise BackendUnavailableError(
                "真实 VTK/EGL 后端不可用，拒绝回退到合成后端: " +
                "; ".join(status["missing"]), missing=status["missing"])
        if not self.expected_gpu_uuid or not self.expected_gpu_uuid.startswith("GPU-"):
            raise BackendUnavailableError("启动前须指定已核实的物理 GPU1 expected_gpu_uuid")
        repo = str(Path(self.legacy_repo).resolve())
        if repo not in sys.path:
            sys.path.insert(0, repo)
        try:
            engine = importlib.import_module("georender.backend.engine")
            residency = importlib.import_module("georender.residency")
            metrics = importlib.import_module("georender.gpu_metrics")
            if Path(engine.__file__).resolve() != Path(repo) / "georender/backend/engine.py":
                raise BackendContractError("已导入的 georender 与所选旧仓库不符")
        except Exception as exc:
            raise BackendUnavailableError(
                "真实 VTK/EGL 后端导入失败: %s: %s" % (type(exc).__name__, exc),
                missing=("georender.backend.engine",)) from exc
        try:
            with metrics.NvmlSampler(self.device) as nvml:
                if nvml.sample()["gpu_uuid"] != self.expected_gpu_uuid:
                    raise BackendContractError("NVML 索引与预检 UUID 不符，拒绝启动 EGL")
            runtime = engine.RenderBackend(
                devices=(self.device,),
                max_size=self.max_size,
                step=self.step,
                mapper_mib=self.mapper_mib,
                max_pending=1,
                timeout=self.timeout,
                diagnostic=False,
            )
            runtime.__enter__()
            try:
                _check_worker(runtime.info[self.device], self.device, self.expected_gpu_uuid,
                              runtime._lanes[self.device].process.pid)
            except Exception:
                runtime.close()
                raise
        except Exception as exc:
            raise BackendUnavailableError(
                "真实 VTK/EGL 后端启动失败（设备/依赖）: %s: %s"
                % (type(exc).__name__, exc)) from exc
        self._runtime = runtime
        self._key_cls = residency.ResidencyKey
        self._camera_cls = engine.Camera
        self._frame_request_cls = engine.FrameRequest
        self._prepared = {}
        self._started = True

    def close(self) -> None:
        runtime, self._runtime = self._runtime, None
        self._started = False
        self._identity = None
        self._g1_source = None
        self._prepared = {}
        if runtime is not None:
            runtime.close()

    def capabilities(self):
        result = super().capabilities()
        status = self.availability(self.legacy_repo)
        result.update({
            "available": status["available"],
            "missing": list(status["missing"]),
            "started": self._started,
            "device": self.device,
        })
        if self._runtime is not None:
            result["legacy_info"] = getattr(self._runtime, "info", {})
        return result

    def verification_identity(self):
        """进程重启后可比较的设备及运行代码身份，工作者 PID 另存。"""
        if not self._started:
            raise BackendUnavailableError("未启动真实工作者，无法提供核验身份")
        if self._identity is None:
            repo = Path(self.legacy_repo)
            info = self._runtime.info[self.device]
            digest = hashlib.sha256()
            for root in (repo / "georender", Path(__file__).parent):
                for path in sorted(root.rglob("*.py")):
                    digest.update(str(path.relative_to(root.parent)).encode())
                    digest.update(hashlib.sha256(path.read_bytes()).digest())
            digest.update((repo / "manifests/datasets.tsv").read_bytes())
            self._identity = {
                "host": socket.gethostname(), "device": self.device,
                "gpu_uuid": info["mapping"]["gpu_uuid"],
                "version": self.descriptor.version, "source_sha256": digest.hexdigest(),
                "vtk": info["vtk"], "opengl": info["opengl"], "renderer": info["renderer"],
                "driver": str(info["hardware"]["driver"]), "step": self.step,
                "mapper_mib": self.mapper_mib,
            }
        return dict(self._identity)

    def require_g1(self, evidence):
        """S0 诊断前核对已审阅的 G1 记录。绝不签发正式采集资格。"""
        identity = self.verification_identity()
        mapping = evidence.get("mapping", {})
        meta = evidence.get("frame_metadata", {})
        record = meta.get("legacy_prepare", {})
        pid = mapping.get("mapping_pid")
        digests = (evidence.get("png_sha256"), evidence.get("decoded_rgb_sha256"),
                   evidence.get("reference_sha256"))
        if (evidence.get("stage") != "G1" or evidence.get("identity") != identity
                or mapping.get("mapping_verified") is not True
                or mapping.get("mapping_evidence") != "nvml_graphics_process_pid"
                or type(pid) is not int or pid <= 0 or pid != meta.get("worker_pid")
                or mapping.get("gpu_uuid") != identity["gpu_uuid"]
                or meta.get("gpu_uuid") != identity["gpu_uuid"] or meta.get("device") != 1
                or meta.get("backend_identity") != identity
                or any(not isinstance(d, str) or not re.fullmatch("[0-9a-f]{64}", d)
                       for d in digests)
                or meta.get("rgb_sha256") != evidence["decoded_rgb_sha256"]
                or any(evidence.get(k) is not True for k in
                       ("orientation_ok", "camera_ok", "reference_ok"))):
            raise BackendContractError("G1 设备、版本、工作者或图像证据不全或不符")
        source = pilot_accessor(meta.get("asset_id"), meta.get("field_name"),
                                legacy_repo=self.legacy_repo)
        if (record.get("sha256") != source.sha256 or record.get("model_id") != source.dataset_id
                or record.get("field") != _LEGACY_KEYS[source.asset_id][source.field_name][1]
                or tuple(record.get("shape_zyx", ())) != source.shape_zyx()
                or record.get("step") != self.step):
            raise BackendContractError("G1 输入、哈希或采样不符")
        self._g1_source = source

    def validate_scene(self, accessor, camera, scene):
        """拒绝将旧后端不能执行的场景状态写成成功输出。"""
        if self._g1_source is not None and accessor != self._g1_source:
            raise BackendContractError("S0 输入与 G1 已核验来源不符")
        model_id, field = _LEGACY_KEYS.get(accessor.asset_id, {}).get(
            accessor.field_name, (None, None))
        if (model_id is None or scene.data_version != model_id or scene.field != accessor.field_name
                or scene.layout != "L0" or len(scene.view_set) > 1
                or _TRANSFERS.get(scene.transfer_function_id, (None,))[0] != field
                or (scene.clipping is not None and parse_clip_plane(scene.clipping) is None)):
            raise BackendContractError("旧后端场景版本、字段、单视图、裁剪或传递函数不符")
        if not isinstance(scene.camera, dict) or set(scene.camera) != set(asdict(camera)):
            raise BackendContractError("旧后端需完整 camera 记录")
        for key, value in asdict(camera).items():
            supplied = scene.camera[key]
            if isinstance(supplied, list):
                supplied = tuple(supplied)
            if isinstance(value, list):
                value = tuple(value)
            if supplied != value:
                raise BackendContractError("请求相机与实际相机不符")

    def _legacy_key(self, accessor: VolumeAccessor):
        mapping = _LEGACY_KEYS.get(accessor.asset_id)
        if mapping is None:
            raise BackendContractError(
                "旧 VTK 后端未登记资产 %r，拒绝渲染（不得当作合成输入）" %
                accessor.asset_id)
        if accessor.field_name not in mapping:
            raise BackendContractError(
                "旧 VTK 后端不支持 %s/%s 字段映射" %
                (accessor.asset_id, accessor.field_name))
        if accessor.axis_order != "zyx":
            raise BackendContractError("旧 VTK 适配器要求 ZYX 体数组，实际 %r" %
                                       accessor.axis_order)
        model_id, field = mapping[accessor.field_name]
        return self._key_cls(model_id, field), model_id, field

    def _legacy_camera(self, camera: Camera, shape_zyx):
        if abs(float(camera.fov_deg) - 30.0) > 1e-9:
            raise BackendContractError(
                "旧 VTK 后端固定视场角 30°，拒绝 fov_deg=%r" % camera.fov_deg)
        up = camera.up
        up_norm = math.sqrt(sum(float(v) * float(v) for v in up))
        if up_norm <= 1e-12:
            raise BackendContractError("相机 up 不能为零向量")
        up_unit = tuple(float(v) / up_norm for v in up)
        if abs(up_unit[0]) > 1e-9 or abs(up_unit[1]) > 1e-9 or up_unit[2] <= 0:
            raise BackendContractError(
                "旧 VTK 后端固定 ViewUp=(0,0,1)，拒绝 up=%r" % (camera.up,))
        forward, _, _ = camera.basis()
        if abs(forward[2]) > 1.0 - 1e-9:
            raise BackendContractError("旧 VTK 相机不允许视线与 ViewUp 平行")
        dx = float(camera.eye[0]) - float(camera.target[0])
        dy = float(camera.eye[1]) - float(camera.target[1])
        dz = float(camera.eye[2]) - float(camera.target[2])
        distance = math.sqrt(dx * dx + dy * dy + dz * dz)
        if distance <= 1e-12:
            raise BackendContractError("相机 eye 与 target 重合")
        azimuth = math.atan2(dy, dx)
        elevation = math.asin(max(-1.0, min(1.0, dz / distance)))
        # 旧 _set_camera 使用 actor.GetBounds()[1::2]，末索引比尺寸少一。
        zoom = max((max(shape_zyx) - 1) * 2.5, 1.0) / distance
        return self._camera_cls(
            azimuth, elevation, zoom,
            target=(float(camera.target[0]), float(camera.target[1]),
                    float(camera.target[2])))

    def render(self, accessor: VolumeAccessor, camera: Camera,
               quality, clip: Optional[ClipPlane] = None, *,
               transfer_function_id=None) -> RawFrame:
        if not self._started or self._runtime is None:
            raise BackendUnavailableError(
                "真实 VTK/EGL 后端尚未 start()，禁止回退到合成后端")
        shape_zyx = accessor.shape_zyx()
        if any(abs(float(v) - 1.0) > 1e-9 for v in accessor.spacing_zyx):
            raise BackendContractError(
                "旧 VTK 后端硬编码 SetSpacing(1,1,1)，拒绝非单位间距 "
                "spacing_zyx=%r（asset=%s, raw=%r）；D5/D6 物理间距未支持" %
                (accessor.spacing_zyx, accessor.asset_id, accessor.spacing_raw))
        key, model_id, field = self._legacy_key(accessor)
        spec = get_dataset(accessor.asset_id)
        if (shape_zyx != spec.shape_zyx or model_id != spec.dataset_id
                or accessor.field_kind != field_spec(accessor.asset_id, accessor.field_name).kind.value
                or getattr(accessor, "field_mask", None) is not None):
            raise BackendContractError("旧后端形状、来源、字段类型或掩码不符")
        if accessor.asset_id in ("D1", "D3") and not isinstance(accessor, PilotSource):
            raise BackendContractError("D3/D1 仅允许使用 pilot_accessor 核对后的先导来源")
        if not math.isclose(float(quality.sample_step), self.step, rel_tol=0, abs_tol=1e-9):
            raise BackendContractError(
                "旧 VTK 后端采样步长构造时固定为 %r，拒绝 QualityState.sample_step=%r" %
                (self.step, quality.sample_step))
        width, height = int(quality.width), int(quality.height)
        if width > self.max_size[0] or height > self.max_size[1]:
            raise BackendContractError(
                "请求尺寸 %sx%s 超过旧后端 max_size=%r" %
                (width, height, self.max_size))
        if clip is not None and not isinstance(clip, ClipPlane):
            clip = parse_clip_plane(clip)
        if transfer_function_id is None:
            opacity_unit_distance = 1.0
        else:
            tf_field, opacity_unit_distance = _TRANSFERS.get(transfer_function_id, (None, None))
            if tf_field != field:
                raise BackendContractError("传递函数不支持该字段")
        legacy_camera = self._legacy_camera(camera, shape_zyx)
        cold = key not in self._prepared
        if key not in self._prepared:
            if isinstance(accessor, PilotSource) and accessor != pilot_accessor(
                    accessor.asset_id, accessor.field_name, legacy_repo=self.legacy_repo):
                raise BackendContractError("先导输入与工作者清单不一致")
            record = self._runtime.prepare(self.device, key).result()
            if (record.get("sha256") != spec.hash.recorded or record.get("model_id") != model_id
                    or record.get("field") != field
                    or not math.isclose(record["step"], self.step, rel_tol=1e-6)):
                raise BackendContractError("旧后端实载资产、哈希、字段或采样不符")
            if tuple(record.get("shape_zyx", ())) != tuple(shape_zyx):
                raise BackendContractError(
                    "旧后端读取的源形状 %r 与 VolumeAccessor %r 不一致" %
                    (record.get("shape_zyx"), shape_zyx))
            self._prepared[key] = record
        request = self._frame_request_cls(
            key, width, height, camera=legacy_camera, png=False,
            opacity_unit_distance=opacity_unit_distance,
            clip=clip.to_tuple() if clip is not None else None)
        result = self._runtime.submit(self.device, request).result()
        if (result.device != self.device or result.gpu_uuid != self.expected_gpu_uuid
                or result.request != request):
            raise BackendContractError("实际帧与目标设备或请求不符")
        if result.rgb is None:
            raise BackendContractError(
                "旧后端未返回 RGB 读回（png=True 路径未接入统一管道）")
        shape = tuple(getattr(result.rgb, "shape", ()))
        if shape != (height, width, 3):
            raise BackendContractError(
                "旧后端 RGB 形状 %r != 期望 %r" % (shape, (height, width, 3)))
        metadata = {
            "backend_name": self.descriptor.name,
            "asset_id": accessor.asset_id,
            "field_name": accessor.field_name,
            "legacy_model_id": model_id,
            "legacy_field": field,
            "legacy_prepare": self._prepared[key],
            "prepared_this_request": cold,
            "transfer_function_id": transfer_function_id,
            "opacity_unit_distance": opacity_unit_distance,
            "camera": asdict(camera),
            "legacy_camera": asdict(legacy_camera),
            "worker_pid": self._runtime.info[self.device]["mapping"]["mapping_pid"],
            "backend_identity": self.verification_identity(),
            "rgb_sha256": hashlib.sha256(result.rgb).hexdigest(),
            "sample_step": self.step,
            "clip": clip.to_tuple() if clip is not None else None,
            "spacing_zyx": tuple(accessor.spacing_zyx),
            "device": result.device,
            "gpu_uuid": result.gpu_uuid,
            "legacy_timing": result.timing,
            "legacy_telemetry": result.telemetry,
        }
        return RawFrame(result.rgb, width, height, metadata=metadata)
