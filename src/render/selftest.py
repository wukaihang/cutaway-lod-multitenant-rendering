"""B1 离线功能自检（仅 CPU 小型合成样本，不读取原始数据、不初始化真实 GPU）。

运行：python3 -B -m src.render.selftest
"""
import hashlib
import importlib.util
import io
import json
import math
import sys
from dataclasses import asdict, dataclass, replace
from time import monotonic_ns
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from src.protocol.clock import (
    ClockDomain, Endpoint, HostClockSource, ManualClockSource, Timestamp,
)
from src.protocol.events import EventKind
from src.protocol.request import RenderRequest
from src.protocol.states import ProxyLevel, QualityState, RequestVersion, SceneState
from src.render.backend import (
    BackendContractError, BackendRegistry, BackendUnavailableError,
    Camera, ClipPlane, RealBackendAdapter, SyntheticRaycastBackend,
    VolumeAccessor, parse_clip_plane,
)
from src.render.legacy_vtk import LegacyVTKBackend, pilot_accessor, _check_worker
from src.render.pipeline import render_to_png, require_eligible_backend
from src.render.png import decode_png_rgb, encode_png_rgb, png_info

_CHECKS = []


def check(cond, name):
    _CHECKS.append((bool(cond), name))
    print("%s %s" % ("PASS" if cond else "FAIL", name))


def _raises(exc_type, fn, *args, **kwargs):
    try:
        fn(*args, **kwargs)
    except exc_type:
        return True
    return False


def test_png():
    rows = [
        [(255, 0, 0), (0, 255, 0), (1, 2, 3)],
        [(10, 20, 30), (40, 50, 60), (250, 251, 252)],
    ]
    data = encode_png_rgb(rows, 3, 2)
    info = png_info(data)
    w, h, decoded = decode_png_rgb(data)
    check(w == 3 and h == 2 and decoded == rows,
          "PNG 字节实际可解码且像素逐点一致")
    check(info["width"] == 3 and info["height"] == 2 and
          info["bit_depth"] == 8 and info["color_type"] == 2 and
          info["interlace"] == 0,
          "PNG IHDR 尺寸与 8-bit RGB 口径一致")
    check(len(hashlib.sha256(data).hexdigest()) == 64, "PNG 字节可计算 SHA-256")

    corrupt = bytearray(data)
    corrupt[len(corrupt) // 2] ^= 0xFF
    check(_raises(ValueError, decode_png_rgb, bytes(corrupt)),
          "PNG 块 CRC/IDAT 损坏被拒绝")
    check(_raises(ValueError, encode_png_rgb, [[(1, 2)]], 1, 1),
          "PNG 编码拒绝非 RGB 三元组")
    check(_raises(ValueError, encode_png_rgb, [[(256, 0, 0)]], 1, 1),
          "PNG 编码拒绝超出 8-bit 的像素")
    check(_raises(ValueError, encode_png_rgb, rows[:1], 3, 2),
          "PNG 编码拒绝行数不足")

    try:
        from PIL import Image
        with Image.open(io.BytesIO(data)) as image:
            pil_rows = [[image.getpixel((x, y)) for x in range(3)]
                        for y in range(2)]
        check(pil_rows == rows, "PIL 独立解码与标准库编码像素一致")
    except ImportError:
        pass


def test_spacing_mask_and_loading_view():
    # D6 登记同时含 xyz/zyx 间距时必须取 zyx，不能误取 xyz。
    class _Spec:
        asset_id = "D6"
        spacing = ("spacing_m_xyz=(100,100,0.5); spacing_m_zyx=(0.5,100,100); "
                   "EPSG 7415; fill: strat=0, lithok=-127, onz_lk=-127")

    vol = [[[10, 0, 12], [13, 14, -127]],
           [[20, 21, 22], [23, 24, 25]]]  # shape (z=2,y=2,x=3)

    class _View:
        loaded = True
        field_names = ("strat",)
        arrays = {"strat": vol}
        meta = {"strat": {"kind": "categorical", "fill_value": 0,
                          "mask_rule": "valid = (value != fill_value)"}}
        spec = _Spec()

    acc = VolumeAccessor.from_volume_view(_View())
    check(acc.shape_zyx() == (2, 2, 3) and acc.spacing_zyx == (0.5, 100.0, 100.0) and
          "spacing_m_zyx" in acc.spacing_raw and acc.axis_order == "zyx",
          "D6 ZYX 形状与 (0.5,100,100) 非等距间距正确传递")
    check(acc.value(2, 0, 1) == 22 and acc.value(0, 1, 0) == 13,
          "ZYX 数组 value(x,y,z) 按 z,y,x 取最近邻值")
    check(not acc.masked(1, 0, 0) and acc.masked(2, 0, 0) and
          acc.masked(0, 0, 0),
          "meta mask_value/fill_value 空值在访问器中被识别为无效")

    class _SpecXyz:
        asset_id = "D5"
        spacing = "spacing_m_xyz=(100,200,300); spacing=(1,1,1)"

    class _ViewXyz(_View):
        field_names = ("vp",)
        arrays = {"vp": vol}
        meta = {"vp": {"kind": "continuous"}}
        spec = _SpecXyz()

    acc_xyz = VolumeAccessor.from_volume_view(_ViewXyz())
    check(acc_xyz.spacing_zyx == (300.0, 200.0, 100.0),
          "仅登记 xyz 间距时反转为 ZYX")

    class _SpecPilot:
        asset_id = "D6-pilot-npz"
        spacing = "spacing_zyx_m=(0.5,100,100)"

    class _ViewPilot(_View):
        spec = _SpecPilot()

    check(VolumeAccessor.from_volume_view(_ViewPilot()).spacing_zyx ==
          (0.5, 100.0, 100.0), "spacing_zyx_m 标签解析为 ZYX")

    explicit_mask = [[[True, False, True], [True, True, True]],
                     [[True, True, True], [True, True, True]]]
    acc_mask = VolumeAccessor(vol, (1.0, 1.0, 1.0), field_mask=explicit_mask)
    check(not acc_mask.masked(1, 0, 0) and acc_mask.masked(0, 0, 0),
          "显式 field_mask 优先传递并阻止遮挡体素")

    if all(importlib.util.find_spec(m) for m in ("numpy", "netCDF4")):
        test_loading_view()
    else:
        print("SKIP 完整依赖环境下的 D6 合成 NetCDF 加载检查")

    class _ViewUnloaded(_View):
        loaded = False

    check(_raises(ValueError, VolumeAccessor.from_volume_view, _ViewUnloaded()),
          "未 load 的 VolumeView 拒绝隐式读取")


def test_loading_view():
    # 与 A1-R 的真实加载接口对齐。内存中构造小型 NetCDF，禁止触碰共享源。
    import netCDF4
    import numpy as np
    from src.data.catalog import get_dataset
    from src.data.loading import VolumeView

    dataset = netCDF4.Dataset("fixture", "w", diskless=True, persist=False)
    for axis, length, dtype, step in (("x", 3, "i4", 100), ("y", 2, "i4", 100),
                                       ("z", 2, "f4", -0.5)):
        dataset.createDimension(axis, length)
        coord = dataset.createVariable(axis, dtype, (axis,))
        coord[:] = np.arange(length) * step
    var = dataset.createVariable("strat", "i2", tuple("xyz"), fill_value=0)
    var[:] = np.arange(12).reshape(3, 2, 2)
    with patch.object(netCDF4, "Dataset", return_value=dataset):
        spec = replace(get_dataset("D6"), shape_zyx=(2, 2, 3), source_path="fixture")
        view = VolumeView(spec, ("strat",)).load()
    acc = VolumeAccessor.from_volume_view(view)
    check(acc.shape_zyx() == (2, 2, 3) and acc.spacing_zyx == (0.5, 100, 100)
          and acc.value(2, 0, 1) == 9 and not acc.masked(0, 0, 0)
          and acc.masked(2, 0, 1) and view.meta["strat"]["axis_order"] == "zyx",
          "A1-R D6 内存 NetCDF xyz->zyx 转置/空值与访问器对齐")


def test_camera_and_clip():
    cam = Camera()
    forward, right, up = cam.basis()
    check(abs(forward[2] - 1.0) < 1e-9 and abs(right[0] + 1.0) < 1e-9 and
          abs(up[1] - 1.0) < 1e-9,
          "默认相机基向量 forward=+z, right=-x, up=+y")
    tilted = Camera(eye=(0, 0, -5), target=(0, 0, 0), up=(0, 1, 1))
    f2, r2, u2 = tilted.basis()
    dot = lambda a, b: sum(x * y for x, y in zip(a, b))
    check(abs(dot(r2, u2)) < 1e-9 and abs(dot(r2, f2)) < 1e-9 and
          abs(math.sqrt(dot(u2, u2)) - 1.0) < 1e-9,
          "非正交 up 经正交化后基向量仍正交归一")
    check(_raises(ValueError, Camera(eye=(0, 0, 0), target=(0, 0, 0)).basis),
          "eye==target 退化相机被拒绝")
    check(_raises(ValueError, Camera(eye=(0, 0, -5), target=(0, 0, 0),
                                     up=(0, 0, 1)).basis),
          "up 与视线平行被拒绝")
    check(_raises(ValueError, Camera(eye=(0, 0, -5), target=(0, 0, 0),
                                     up=(0, 0, 0)).basis),
          "零向量 up 被拒绝")
    check(_raises(ValueError, Camera(fov_deg=0).basis), "非法 fov 被拒绝")

    clip = parse_clip_plane((1, 0, 0, 2))
    check(clip is not None and clip.contains(2, 0, 0) and not clip.contains(1.9, 0, 0),
          "四元组裁剪平面 (nx*x+ny*y+nz*z>=d) 解析与判定正确")
    clip_dict = parse_clip_plane({"normal": [0, 1, 0], "offset": 1.5})
    check(clip_dict is not None and clip_dict.contains(5, 1.5, 5) and
          not clip_dict.contains(5, 1.4, 5), "dict normal/offset 裁剪平面正确传递")
    check(parse_clip_plane({"axis": "y"}) is None,
          "不透明场景 clipping 标签不误当几何裁剪面")
    check(_raises(ValueError, parse_clip_plane, (0, 0, 0, 1)),
          "零法向裁剪被拒绝")
    check(_raises(ValueError, parse_clip_plane, (1, 0, 0)),
          "非法裁剪维度被拒绝")


def test_synthetic_and_pipeline():
    vol = [[[float((z + y + x) % 5) / 4.0 for x in range(5)]
            for y in range(5)] for z in range(5)]
    accessor = VolumeAccessor(vol, (0.5, 100.0, 100.0),
                              asset_id="synthetic", field_name="f",
                              field_kind="continuous")
    backend = RealBackendAdapter(SyntheticRaycastBackend())
    camera = Camera(eye=(2.0, 2.0, -2.0), target=(2.0, 2.0, 2.0),
                    up=(0, 1, 0), fov_deg=45.0)
    quality = QualityState(ProxyLevel.P0.value, 6, 4, 0.5, "png", False)
    clip = ClipPlane(0.0, 0.0, 1.0, 0.0)
    raw = backend.render(accessor, camera, quality, clip=clip)
    meta = raw.metadata
    check(raw.width == 6 and raw.height == 4 and
          len(raw.rows) == 4 and all(len(r) == 6 for r in raw.rows),
          "合成后端输出尺寸与像素行结构正确")
    check(meta["sample_step"] == 0.5 and meta["clip"] == (0.0, 0.0, 1.0, 0.0) and
          meta["spacing_zyx"] == (0.5, 100.0, 100.0) and meta["fov_deg"] == 45.0,
          "采样步长、裁剪与 ZYX 非等距间距传入后端元数据")
    check(meta["camera_basis"]["forward"][2] == 1.0 and
          meta["camera_basis"]["right"][0] == -1.0,
          "相机基向量实际传入渲染计算")

    raw_clipped = backend.render(accessor, camera, quality,
                                 clip=ClipPlane(0.0, 0.0, 1.0, 999.0))
    check(all(px == (0, 0, 0) for row in raw_clipped.rows for px in row),
          "裁剪平面排除全部体素时输出全黑")

    bad_step = QualityState(ProxyLevel.P0.value, 4, 4, 0.0, "png", False)
    check(_raises(ValueError, backend.render, accessor, camera, bad_step),
          "非正采样步长被拒绝")

    class _SceneReq:
        pass

    scene = SceneState("v1", "near_angle_stack_amplitude",
                       {"eye": [2, 2, -2], "target": [2, 2, 2]},
                       {"normal": [0, 0, 1], "offset": 0},
                       "tf-a", "L0", ("main",))
    req = RenderRequest("r1", "s1", 1, "t1", scene,
                        RequestVersion("s1", 1, 0), quality, quality,
                        "continuous", Timestamp(0.0, ClockDomain.HOST_MONOTONIC,
                                                Endpoint.SERVER, "cpu"))

    shared_trace = []

    class _TraceSink:
        def __init__(self):
            self.events = []
            self.trace = shared_trace

        def emit(self, event):
            self.events.append(event)
            shared_trace.append(("event", event.kind.value))

    class _TracingBackend(SyntheticRaycastBackend):
        def render(self, accessor, camera, quality, clip=None):
            raw = super().render(accessor, camera, quality, clip=clip)
            original = raw.rows

            def rows():
                shared_trace.append(("rows_consumed", None))
                for row in original:
                    yield row

            raw.rows = rows()
            return raw

    tracing = RealBackendAdapter(_TracingBackend())
    clock = ManualClockSource([0.0, 1.0, 2.0, 3.0, 4.0], "cpu",
                              Endpoint.SERVER)
    sink = _TraceSink()
    out = render_to_png(tracing, accessor, camera, quality, req, clock, sink)
    events = sink.events
    trace = shared_trace
    expected_trace = [
        ("event", EventKind.SERVER_RENDER_START.value),
        ("event", EventKind.SERVER_RENDER_DONE.value),
        ("event", EventKind.SERVER_READBACK_DONE.value),
        ("rows_consumed", None),
        ("event", EventKind.SERVER_ENCODE_DONE.value),
        ("event", EventKind.SERVER_DATA_READY.value),
    ]
    check(trace == expected_trace and len(events) == 5,
          "事件顺序为 绘制->读回->PNG编码->编码完成->数据就绪")
    check(events[3].timestamp.value == 3.0 and
          events[3].payload.get("payload_sha256") == out.sha256 and
          events[3].payload.get("png_bytes") == len(out.png_bytes),
          "SERVER_ENCODE_DONE 在真实 PNG 编码完成后记录字节数与哈希")
    check(all(e.payload.get("backend", {}).get("name") == "synthetic-cpu-mip"
              and e.payload.get("backend", {}).get("offline_only") is True
              and e.payload.get("backend", {}).get("verified_on_gpu") is False
              for e in events) and
          events[0].payload.get("transfer_function_id") == "tf-a",
          "日志事件可辨别后端身份、离线/未上机标记与传递函数标识")
    check(out.frame_metadata.get("sample_step") == 0.5 and
          out.frame_metadata.get("clip") == (0.0, 0.0, 1.0, 0.0) and
          out.frame_metadata.get("spacing_zyx") == (0.5, 100.0, 100.0) and
          out.backend_identity.get("name") == "synthetic-cpu-mip",
          "输出/日志保留采样、裁剪、间距与后端身份")
    w, h, decoded = decode_png_rgb(out.png_bytes)
    check(w == 6 and h == 4 and decoded == [list(r) for r in raw_expected_rows(tracing, accessor, camera, quality)],
          "管道输出 PNG 可解码且像素与后端帧一致")
    second = replace(req, request_id="r2", input_seq=2, version=RequestVersion("s1", 2))
    out2 = render_to_png(tracing, accessor, camera, quality, second,
                         ManualClockSource(range(5, 10), "cpu", Endpoint.SERVER), sink)
    check(len({e.event_id for e in events}) == len(events) == 10 and
          [e.request_id for e in events] == ["r1"] * 5 + ["r2"] * 5 and
          all(e.input_seq == e.payload["version"]["input_seq"] for e in events)
          and decode_png_rgb(out2.png_bytes)[2] == decoded and
          events[8].payload["payload_sha256"] == out2.sha256,
          "连续两请求共 10 个唯一事件，版本、哈希和解码像素一致")
    check(all(_raises(BackendContractError, render_to_png, tracing, accessor,
                      camera, quality, replace(req, version=v), clock, sink)
              for v in (RequestVersion("other", 1), RequestVersion("s1", 2)))
          and len(events) == 10, "跨会话和错误输入版本在绘制前拒绝")
    check(_raises(BackendContractError, render_to_png, tracing, accessor, camera,
                  quality, req, clock, sink, diagnostic=True),
          "真实诊断拒绝 CPU 合成后端")
    check(_raises(BackendContractError, require_eligible_backend, tracing) and
          _raises(BackendContractError, tracing.require_gpu_verification),
          "离线合成后端被正式采集闸门明确拒绝")
    check(_raises(BackendContractError, render_to_png, tracing, accessor,
                  camera, quality, req, clock, _TraceSink(),
                  require_verified=True),
          "require_verified=True 时离线后端在渲染前失败")

    class _BadRowsBackend(SyntheticRaycastBackend):
        def render(self, accessor, camera, quality, clip=None):
            return type("R", (), {"rows": [[(0, 0, 0)]], "width": 6,
                                  "height": 4, "metadata": {}})()

    bad_events = []
    sink = _TraceSink()
    try:
        render_to_png(RealBackendAdapter(_BadRowsBackend()), accessor, camera,
                      quality, req, ManualClockSource([0, 1, 2, 3, 4], "cpu",
                                                     Endpoint.SERVER), sink)
        failed = False
    except ValueError:
        failed = True
        bad_events = sink.events
    check(failed and [e.kind for e in bad_events] ==
          [EventKind.SERVER_RENDER_START, EventKind.SERVER_RENDER_DONE,
           EventKind.SERVER_READBACK_DONE],
          "编码失败时不产生 SERVER_ENCODE_DONE/DATA_READY")

    class _FailBackend(SyntheticRaycastBackend):
        def render(self, accessor, camera, quality, clip=None):
            raise RuntimeError("draw failed")

    fail_sink = _TraceSink()
    check(_raises(RuntimeError, render_to_png, RealBackendAdapter(_FailBackend()),
                  accessor, camera, quality, req,
                  ManualClockSource([0, 1, 2], "cpu", Endpoint.SERVER),
                  fail_sink) and
          [e.kind for e in fail_sink.events] == [EventKind.SERVER_RENDER_START],
          "绘制失败时不伪造 RENDER_DONE/ENCODE_DONE/DATA_READY")


def raw_expected_rows(backend, accessor, camera, quality):
    # 用同样的合成后端重算期望像素，仅用于与管道 PNG 输出核对。
    del backend
    raw = SyntheticRaycastBackend().render(
        accessor, camera, quality, clip=parse_clip_plane([0, 0, 1, 0]))
    return raw.rows


def test_real_backend_unavailable():
    status = LegacyVTKBackend.availability()
    backend = LegacyVTKBackend(legacy_repo="/path/that/does/not/exist")
    missing_status = LegacyVTKBackend.availability("/path/that/does/not/exist")
    check(not missing_status["available"] and
          any("engine.py" in item for item in missing_status["missing"]),
          "真实后端可用性检查只读且缺仓库路径明确登记")
    check(_raises(BackendUnavailableError,
                  LegacyVTKBackend(legacy_repo="/path/that/does/not/exist").start),
          "真实后端不可用时显式抛出 BackendUnavailableError")
    check("vtk" not in sys.modules and "pynvml" not in sys.modules and
          "georender" not in sys.modules,
          "导入/自检未导入 vtk/pynvml/旧仓库，未初始化 GPU")
    if not status["available"]:
        try:
            LegacyVTKBackend().start()
            start_failed = False
            message = ""
        except BackendUnavailableError as exc:
            start_failed = True
            message = str(exc)
        check(start_failed and "拒绝回退" in message and
              any(item in message for item in ("numpy", "vtk", "engine.py")),
              "本机真实后端依赖缺失时明确失败且说明禁止回退")
    else:
        check(True, "真实后端依赖在本机齐全但自检不启动 GPU（需显式上机验收）")

    registry = BackendRegistry()
    registry.register("real", lambda **kw: LegacyVTKBackend(
        legacy_repo="/path/that/does/not/exist"))
    try:
        registry.create("real").start()
        no_fallback = False
    except BackendUnavailableError:
        no_fallback = True
    check(no_fallback and _raises(KeyError, registry.create, "unknown"),
          "后端注册表无静默回退到合成后端的路径")

    class _StartedlessAccessor:
        asset_id = "D4"
        field_name = "labels"
        axis_order = "zyx"
        spacing_zyx = (1.0, 1.0, 1.0)
        spacing_raw = "spacing=(1,1,1)"

        def shape_zyx(self):
            return (2, 2, 2)

    check(_raises(BackendUnavailableError,
                  LegacyVTKBackend().render,
                  _StartedlessAccessor(), Camera(), QualityState(
                      ProxyLevel.P0.value, 4, 4, 1.0, "png", False)),
          "真实适配器未 start() 时拒绝 render，不自动初始化设备")


def test_pilot_adapter():
    # 只读清单和小型 CPU 工作者替身，绝不导入旧后端或打开真实体文件。
    check(_raises(ValueError, LegacyVTKBackend, device=0)
          and LegacyVTKBackend().device == 1, "第三章仅允许物理 GPU1")
    check(_raises(BackendContractError, pilot_accessor, "D4")
          and _raises(BackendContractError, pilot_accessor, "D3", "spacing"),
          "S0 拒绝其他资产和非体字段")
    if any("旧仓库" in item for item in LegacyVTKBackend.availability()["missing"]):
        print("SKIP 缺旧仓库，无法核对先导清单和工作者替身")
        return
    acc = pilot_accessor()
    check(acc.shape_zyx() == (512, 384, 384) and acc.field_kind == "continuous"
          and pilot_accessor("D1", "labels").shape_zyx() == (255, 512, 401)
          and pilot_accessor("D3", "labels").field_kind == "categorical",
          "D3、D1 清单版本、ZYX、裁剪、路径、哈希及字段相符")

    @dataclass
    class LegacyCamera:
        azimuth: float
        elevation: float
        zoom: float
        target: tuple

    class RGB(bytearray):
        shape = (2, 2, 3)

        def __iter__(self):
            for i in (0, 6):
                yield (tuple(self[i:i+3]), tuple(self[i+3:i+6]))

    uuid = "GPU-offline-fixture"
    mapping = dict(mapping_verified=True, mapping_pid=99, gpu_uuid=uuid,
                   mapping_evidence="nvml_graphics_process_pid")
    info = dict(device=1, diagnostic=False, mapping=mapping, context={"gpu_uuid": uuid},
                vtk="fixture", opengl="fixture", renderer="fixture", hardware={"driver": "fixture"})
    check(_raises(BackendContractError, _check_worker, info, 1, "GPU-other", 99)
          and _raises(BackendContractError, _check_worker, info, 1, uuid, 100),
          "工作者 UUID 或 PID 不匹配时拒绝")
    record = dict(model_id=acc.dataset_id, shape_zyx=acc.shape_zyx(), field="amplitude",
                  sha256=acc.sha256, step=1.0)
    rgb = RGB(range(12))
    runtime = MagicMock()
    runtime.info = {1: info}
    runtime._lanes[1].process.pid = 99
    runtime.prepare.return_value.result.return_value = record

    def submit(device, request):
        now = monotonic_ns()
        result = SimpleNamespace(device=device, request=request, gpu_uuid=uuid, rgb=rgb,
                                 timing={"rendered_ns": now, "ready_ns": now}, telemetry={})
        return SimpleNamespace(result=lambda: result)

    runtime.submit.side_effect = submit
    engine = MagicMock()
    engine.RenderBackend.return_value = runtime
    engine.Camera = LegacyCamera
    engine.FrameRequest.side_effect = lambda *a, **kw: SimpleNamespace(**kw)
    residency = SimpleNamespace(ResidencyKey=lambda *args: args)
    metrics = MagicMock()
    metrics.NvmlSampler.return_value.__enter__.return_value.sample.return_value = {"gpu_uuid": uuid}
    b = LegacyVTKBackend(device=1, expected_gpu_uuid=uuid)
    engine.__file__ = b.legacy_repo + "/georender/backend/engine.py"
    cam = Camera((1277.5, 0, 0), (0, 0, 0), (0, 0, 1), 30)
    scene = SceneState(acc.dataset_id, acc.field_name, asdict(cam), None, "legacy-amplitude", "L0")
    q = QualityState("P0", 2, 2, 1.0, "png", True)
    clock = HostClockSource("fixture", Endpoint.SERVER)
    req = RenderRequest("r1", "s", 1, "t", scene, RequestVersion("s", 1), q, q,
                        "static", clock.now())
    sink = MagicMock()
    with patch.object(b, "availability", return_value={"available": True}), \
            patch.object(sys, "path", list(sys.path)), \
            patch.object(importlib, "import_module", side_effect=[engine, residency, metrics]), b:
        options = engine.RenderBackend.call_args.kwargs
        check(options["devices"] == (1,) and options["diagnostic"] is False,
              "工作者仅传 devices=(1,)，保留旧后端独占核验")
        check(_raises(BackendContractError, render_to_png, b, acc, cam, q, req, clock, sink)
              and _raises(BackendContractError, b.validate_scene, acc, cam,
                          replace(scene, transfer_function_id="unknown"))
              and _raises(BackendContractError, b.validate_scene, acc, cam, replace(scene, field="labels"))
              and _raises(BackendContractError, b.validate_scene, acc, Camera(), scene)
              and _raises(BackendContractError, b.render, acc, cam, replace(q, sample_step=2)),
              "未核验采集、未知传递函数、错误字段、相机和步长拒绝")
        runtime.prepare.return_value.result.return_value = dict(record, sha256="0" * 64)
        check(_raises(BackendContractError, b.render, acc, cam, q) and not runtime.submit.called,
              "实载哈希不符在提交帧前拒绝")
        runtime.prepare.return_value.result.return_value = record
        out = render_to_png(b, acc, cam, q, req, clock, sink, diagnostic=True)
        changed = replace(scene, transfer_function_id="legacy-amplitude-half-density")
        render_to_png(b, acc, cam, q, replace(req, request_id="r2", scene_state=changed),
                      clock, sink, diagnostic=True)
        frames = [c.args[1] for c in runtime.submit.call_args_list]
        check([r.opacity_unit_distance for r in frames] == [1.0, 2.0]
              and all(r.camera.zoom == 1.0 and not r.png for r in frames)
              and all(c.args[0] == 1 for c in runtime.submit.call_args_list),
              "CPU 工作者替身收到 GPU1、正确距离、两档不透明度与 RGB 请求")
        pixels = decode_png_rgb(out.png_bytes)[2]
        decoded = hashlib.sha256(bytes(v for row in pixels for px in row for v in px)).hexdigest()
        check(decoded == out.frame_metadata["rgb_sha256"]
              and all(c.args[0].payload["diagnostic"] for c in sink.emit.call_args_list),
              "CPU 替身 RGB 与 PNG 解码像素逐字节一致，诊断事件隔离")
        evidence = dict(stage="G1", identity=b.verification_identity(), mapping=mapping,
                        frame_metadata=out.frame_metadata, png_sha256=out.sha256,
                        decoded_rgb_sha256=decoded, reference_sha256=out.sha256,
                        orientation_ok=True, camera_ok=True, reference_ok=True)
        b.require_g1(json.loads(json.dumps(evidence)))
        check(_raises(BackendContractError, b.require_g1, dict(evidence, reference_ok=False))
              and _raises(BackendContractError, b.require_g1,
                          dict(evidence, identity=dict(evidence["identity"], version="other")))
              and _raises(BackendContractError, require_eligible_backend, b),
              "G1 证据回读拒绝缺参考和版本漂移，诊断通过仍无采集资格")


def main():
    _CHECKS.clear()
    test_png()
    test_spacing_mask_and_loading_view()
    test_camera_and_clip()
    test_synthetic_and_pipeline()
    test_real_backend_unavailable()
    test_pilot_adapter()
    failed = [name for ok, name in _CHECKS if not ok]
    print("\n%d/%d passed" % (len(_CHECKS) - len(failed), len(_CHECKS)))
    if failed:
        print("FAILED: " + ", ".join(failed))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
