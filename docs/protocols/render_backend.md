# B1 体绘制后端与 PNG 交付验收（docs/protocols/render_backend.md）

> 任务 B1（ENG-004 后端）· 2026-12-17。依据 `docs/第三章实验设计.md` 的 E3-0、E3-1，以及 `src/data/loading.py`、`src/render/backend.py`、`src/render/pipeline.py`、`src/render/png.py` 和 A2 已冻结事件定义。
> 本任务只写 `src/render/` 与本文件；只读核对旧仓库，不修改旧仓库、`src/data/` 或 `src/protocol/`。未读取原始体数据、未联网安装依赖、未在导入或测试时初始化真实 GPU。
> **验收状态：部分通过**。真实 GPU 后端已存在且已做最小只读适配，但尚未上机核验；当前可复现的是适配器 + CPU 离线合成路径，不能作为正式采集路径。

## 0 结论摘要

| 路径/对象 | 位置 | 判定 | 可调用状态 |
|---|---|---|---|
| 真实 GPU 后端 | 旧仓库 `georender/backend/engine.py`、`vtk_renderer.py`、`codec.py` | 已存在，VTK `vtkGPUVolumeRayCastMapper` + EGL 独立进程 + NVML 设备核验；审计列为可复用候选 | 本机缺少 `numpy`/`vtk`/`pynvml`/`netCDF4` 等依赖，且未上机核验；`LegacyVTKBackend.start()` 明确失败 |
| 真实后端最小适配器 | `src/render/legacy_vtk.py` `LegacyVTKBackend` | 新增，只读懒加载旧仓库，仅在显式 `start()` 后启动设备 | 导入/实例化不导入旧仓库、不初始化 GPU；`render()` 未 `start()` 直接拒绝 |
| 抽象接口 | `src/render/backend.py` `VolumeRaycastBackend` / `BackendDescriptor` | 统一契约，强制 `render(accessor, camera, quality, clip)` | 可用 |
| 通用契约适配器 | `src/render/backend.py` `RealBackendAdapter` | 校验契约并转发；`require_gpu_verification()` 是采集闸门 | 可用；不自动选择或回退后端 |
| 合成后端 | `src/render/backend.py` `SyntheticRaycastBackend` | CPU 最大强度投影，仅索引空间功能校验；`offline_only=True`、`verified_on_gpu=False` | 仅离线小样本；正式采集入口必须明确拒绝 |
| 注册表 | `src/render/backend.py` `BackendRegistry` | 仅按显式注册名创建，未知名称抛 `KeyError` | **无静默回退到合成后端** |

结论：**只有适配器与离线合成路径可执行，故本任务标记部分通过**。E3-0/E3-1 的真实渲染、读回、编码耗时、设备映射与参考图一致性均未验证。

## 1 从数据读取到编码完成的实际调用链

### 1.1 离线 CPU 功能链（已实际执行）

```
open_volume(asset_id, field_names)                     # src/data/loading.py；BLOCKED 直接拒绝
  -> VolumeView.load()                                 # 惰性；npz/netcdf4/npy/npy_chunks
  -> VolumeAccessor.from_volume_view(view, field_name) # ZYX 数组 + 间距 + 掩码 + field_kind
  -> render_to_png(backend, accessor, camera, quality, request, clock, sink)
       1) parse_clip_plane(request.scene_state.clipping)
       2) SERVER_RENDER_START
       3) backend.render(accessor, camera, quality, clip=clip)   # 合成后端返回 RawFrame
       4) SERVER_RENDER_DONE
       5) 校验尺寸 -> SERVER_READBACK_DONE                        # RGB 读回就绪
       6) encode_png_rgb(raw.rows, width, height)                 # 真正编码 PNG
       7) SERVER_ENCODE_DONE（携带 png_bytes / payload_sha256）   # 主实验服务端终点
       8) SERVER_DATA_READY                                       # 交付数据就绪分项
  -> decode_png_rgb(out.png_bytes) / png_info()        # 独立解码校验
```

离线自检没有使用真实原始体数据：D6 NetCDF 路径用只读伪造 `netCDF4.Dataset`（小样本 `xyz=(3,2,2)`）核对 `src/data/loading.py` 的 `xyz -> zyx` 转置、`fill=0` 掩码元数据与间距；PNG 用标准库与 PIL 双重解码核对。真实数据读取所需的 `numpy`/`netCDF4`/`blosc` 在本机均缺失，因此真实大体数据读取未在本任务执行（`loading.py` 本身未改动）。

### 1.2 真实 GPU 链（已建立但未上机验证）

```
open_volume(...).load()
  -> VolumeAccessor.from_volume_view(...)              # 传递 spacing_zyx/fill/field_kind
  -> LegacyVTKBackend(..., device=0, step=...)
       .start() / with LegacyVTKBackend() as backend:  # 显式闸门；缺依赖/设备则 BackendUnavailableError
  -> backend.render(accessor, camera, quality, clip)   # 懒导入旧仓库 engine/vtk_renderer
       -> RenderBackend.__enter__()                    # 旧仓库检查 GPU 空闲/NVML/EGL，启动子进程
       -> RenderBackend.prepare(device, ResidencyKey)  # 旧后端按旧 manifests/catalog 读源并校验哈希
       -> RenderBackend.submit(device, FrameRequest(png=False, ...)) -> RGB 读回
  -> 统一 pipeline 用标准库 encode_png_rgb 编码 PNG，并埋点
```

真实链路当前被显式阻断/约束的点见 §5：依赖缺失、旧后端 `SetSpacing(1,1,1)` 不支持非单位/非等距间距、固定 `ViewUp=(0,0,1)` 与 30° FOV、构造时固定采样步长、旧后端自行从旧 catalog 读源而非使用 `VolumeAccessor.array`。这些都**明确抛错**，不会静默丢弃或回退。

## 2 数据读取与访问器核对（不改 `src/data/`）

| 检查项 | 实际事实 | 处理/结果 |
|---|---|---|
| `loading.py` 轴序 | `_load_netcdf4` 对 `D6`（`axis_order="xyz"`）执行 `arr.transpose(2,1,0)` 转成内部 `zyx`，并校验 `spec.shape_zyx` | 小样本伪造 NetCDF 核对：`xyz` 值 `[x=2,y=0,z=1]=201` 经转置后 `value(x=2,y=0,z=1)==201`，形状 `(2,2,3)` |
| D6 空值元数据 | `_load_netcdf4` 写 `meta["mask_rule"]="valid = (value != fill_value)"`、`meta["mask_value"]=fs.fill_value`，但不生成 `field_mask` | `VolumeAccessor.from_volume_view` 读取 `mask_value` / `fill_value` / 显式 `field_mask`；`masked()` 跳过空值/掩码体素；小样本验证 `strat fill=0` 被识别为无效 |
| 非等距间距 | `D6` 登记串同时含 `spacing_m_xyz=(100,100,0.5)` 与 `spacing_m_zyx=(0.5,100,100)` | 原解析会误取 xyz 当 zyx；现有 `_parse_spacing` 优先 `zyx` 标签，D6 得到 `(0.5,100,100)`，并保留 `spacing_raw` |
| XYZ 反转 | `D5` 登记 `spacing_m_xyz=(250,250,250)`；测试另用 `(100,200,300)` | 仅含 xyz 标签时反转成 ZYX `(300,200,100)`；`spacing_zyx_m=(0.5,100,100)` 正确解析 |
| ZYX 取值 | `VolumeAccessor.value(x,y,z)` 按 `array[z,y,x]` 最近邻取值 | 小样本核对 `value(2,0,1)==22`、`value(0,1,0)==13` |
| 多字段/未 load | 多字段必须显式 `field_name`；`loaded=False` 拒绝 | 保留并自检通过 |
| 类别字段 | `meta["kind"]` 进入 `field_kind`；合成后端始终最近邻，不插值 | 真实旧后端按字段列表处理 `labels/zone_id/strat/lithok/onz_lk` 最近邻；未做类别保真定量核验 |
| 旧后端间距缺口 | 旧 `vtk_renderer.py` `_volume()` 写死 `image.SetSpacing(1,1,1)` | `LegacyVTKBackend.render` 对任何非 `(1,1,1)` 间距显式抛 `BackendContractError`；因此 D5/D6 正式物理间距当前不能走旧后端 |

## 3 冻结条件传递矩阵

| 条件 | 规范 | 已核对行为 |
|---|---|---|
| 体数组轴序 | `VolumeAccessor.axis_order="zyx"`；数组形状 `(z,y,x)` | D6 加载转置与访问器取值小样本一致 |
| 间距 | `spacing_zyx=(dz,dy,dx)`，正的有限数；原始登记保留在 `spacing_raw` | D6 `(0.5,100,100)`、XYZ 反转、`spacing_zyx_m` 均通过；合成后端把 `spacing_zyx` 写入 `RawFrame.metadata` 并由 pipeline 落到事件 `frame_metadata`；真实适配器拒绝非单位间距 |
| 掩码/空值 | `masked(x,y,z)==True` 表示有效；空值/显式掩码均跳过 | `mask_value`/`fill_value`/`field_mask` 小样本通过；真实适配器不向旧后端传 `VolumeAccessor` 掩码，仅依赖旧后端自身字段规则（未验证，已登记） |
| 相机基向量 | `Camera.basis()` 返回正交归一 `(forward,right,up)`；默认 `forward=+z,right=-x,up=+y`；对非正交 `up` 正交化；`eye==target`、零 `up`、`up∥forward`、非法 `fov` 拒绝 | 小样本全部通过；合成后端使用基向量与 `fov_deg`/宽高比构造透视射线，`RawFrame.metadata` 记录基向量与 `fov_deg` |
| 裁剪 | 规范形式：四元组 `(nx,ny,nz,d)` 或 dict `{"normal":[nx,ny,nz],"offset":d}`（亦接受 `n`/`d`）；索引 xyz 坐标下 `nx*x+ny*y+nz*z >= d` 为保留半空间；零法向/非法维度拒绝 | `render_to_png` 从 `SceneState.clipping` 解析并传入 `backend.render(clip=...)`，事件 `SERVER_RENDER_START` 记录解析后 `clip` 与原始 `clipping_raw`；合成后端裁剪排除全部体素时输出全黑；不透明标签（如 `{"axis":"y"}`）不误当裁剪面但保留原样日志 |
| 采样设定 | `QualityState.width/height/sample_step`；`sample_step` 必须为正 | pipeline 校验并传给后端；合成后端按 `sample_step` 步进并记录到 `frame_metadata`；真实适配器要求 `quality.sample_step == 构造 step`，否则显式拒绝 |
| 传递函数 | `SceneState.transfer_function_id` 与后端 `BackendDescriptor.transfer_function` | pipeline 每条事件记录 `transfer_function_id` 和后端描述；合成后端固定线性灰窗；旧后端使用自身按字段调色板/窗，不按 `transfer_function_id` 驱动（未对齐，登记未验证依赖） |
| 参考图输出 | `BackendDescriptor.reference_output` | 真实后端/合成后端均 `"none"`；离线参考图一致性未验证 |

## 4 事件依赖与 PNG 交付

事件定义沿用 A2（`src/protocol/events.py`），未新增/改名事件类型。`render_to_png` 固定产生 5 个事件：

| 顺序 | 事件 | 产生条件 | 关键 payload |
|---|---|---|---|
| 1 | `SERVER_RENDER_START` | 调用 `backend.render` 前 | `backend`（完整 descriptor 身份）、`quality`、`version`、`clip`、`clipping_raw`、`transfer_function_id`、`field`、`data_version` |
| 2 | `SERVER_RENDER_DONE` | `backend.render` 正常返回后 | 同上 |
| 3 | `SERVER_READBACK_DONE` | RawFrame 尺寸校验通过、RGB 已读回后 | 同上 + `width`/`height`/`frame_metadata` |
| 4 | `SERVER_ENCODE_DONE` | `encode_png_rgb` 真正返回 PNG 字节后 | 同上 + `png_bytes`/`payload_sha256`/`sha256`；**主实验服务端终点** |
| 5 | `SERVER_DATA_READY` | 数据就绪时间（注入时钟或 `data_ready_at`） | 同编码完成内容；仅交付格式/RGB 就绪分项 |

依赖与失败语义：

- 修复了旧实现“`SERVER_ENCODE_DONE` 在 `encode_png_rgb()` 之前发出”的缺陷。离线自检用延迟消费的 `rows` 生成器证明顺序为：`RENDER_START -> RENDER_DONE -> READBACK_DONE -> (真正遍历像素编码) -> ENCODE_DONE -> DATA_READY`。
- 绘制异常：只记录 `SERVER_RENDER_START`，不伪造 `RENDER_DONE/READBACK_DONE/ENCODE_DONE/DATA_READY`。
- 编码异常（行宽/行数/像素非法）：可保留 `RENDER_START/RENDER_DONE/READBACK_DONE`，但**不产生** `ENCODE_DONE`/`DATA_READY`。
- 输出尺寸与 `quality.width/height` 不一致时在渲染完成事件前以 `BackendContractError` 失败。
- 每条事件带 `backend` 身份（`name/version/offline_only/verified_on_gpu/unverified_dependencies/...`），日志可直接辨别真实/合成后端；离线合成事件明确含 `"offline_only": true, "verified_on_gpu": false`。
- `RenderOutput` 同时返回 `backend_identity` 与 `frame_metadata`，并保留原有 `png_bytes/width/height/sha256/quality/scene_signature/version_key/produced_at`。

PNG 验证（`src/render/png.py`）：

- `encode_png_rgb()`：仅标准库 `zlib/struct`；拒绝非 RGB 三元组、非整数/越界 0..255、行宽/行数不匹配，不再静默 `& 0xff`。
- `decode_png_rgb()`：严格解析块 CRC、IHDR（仅 8-bit RGB、非隔行）、IDAT 解压长度与五种扫描线滤波器，返回 `(width, height, rows)`。
- `png_info()`：校验块 CRC/块序后返回尺寸与格式字段。
- 离线自检：3×2 变值样本经标准库编码/解码逐像素一致；PIL 独立解码逐像素一致；篡改中间字节被 CRC 拒绝；管道输出的 6×4 PNG 解码像素与后端帧逐像素一致。

## 5 真实后端不可用、身份日志与设备隔离

- `LegacyVTKBackend.availability()` 只做文件路径与 `importlib.util.find_spec` 检查，**不导入** `numpy/vtk/PIL/pynvml/netCDF4`、不触碰 GPU。
- 缺少依赖或旧仓库时，`start()` 抛出 `BackendUnavailableError`（`BackendContractError` 子类），消息明确含缺失项与“拒绝回退到合成后端”。本机自检结果见 §7。
- `LegacyVTKBackend` 构造、导入、`availability()`、未 `start()` 的 `render()` 均不导入旧仓库、不初始化设备。
- 正式采集显式闸门：
  - `RealBackendAdapter.require_gpu_verification()`：拒绝 `offline_only` 与 `verified_on_gpu=False`。
  - `pipeline.require_eligible_backend()` / `render_to_png(..., require_verified=True)`：渲染前拒绝离线/未核验后端。
- `BackendRegistry` 不包含任何默认或自动回退逻辑；显式注册真实工厂失败时异常向上抛出。
- 必须读取的日志身份字段：每条服务端事件的 `payload.backend.name/version/offline_only/verified_on_gpu`；`CALL` 级可读 `capabilities()`（真实适配器含 `available/missing/started/device/legacy_info`）。

## 6 旧仓库真实后端核对（只读，未修改）

| 文件 | 现有关键实现 | 对接/缺口 |
|---|---|---|
| `georender/backend/engine.py` | `RenderBackend` 显式设备列表、`spawn` 独立进程、共享内存 slot、`FrameRequest`/`Camera`、`prepare/submit/release`；RGB 或 PNG 返回 | `LegacyVTKBackend` 复用其 `RenderBackend.prepare/submit`，当前只取 `png=False` 的 RGB；旧 PNG writer 路径未接入统一管道 |
| `georender/backend/vtk_renderer.py` | `vtkGPUVolumeRayCastMapper`、EGL offscreen、NVML 映射/占用核验、按字段调色板、裁剪、清屏/纹理校验、读回与阶段计时 | 写死 `SetSpacing(1,1,1)`、`SetViewUp(0,0,1)`、`SetViewAngle(30)`、构造级 `step`；不消费 `SceneState.transfer_function_id`；这些限制在适配器显式拒绝/记录 |
| `georender/backend/codec.py` | `vtkPNGWriter` 内存写出 + 单帧签名检查；PIL 解码 | 未在本次运行；统一管道改用新 `encode_png_rgb` |
| `georender/backend/check.py` | 双卡验收、跨设备图像一致、裁剪/瓦片/PNG 会话检查 | 需显式 `GEORENDER_GPU_TESTS=idle/shared` 才运行；本任务未运行、未占用 GPU |
| `georender/backend/gl_metrics.py` / `gpu_metrics.py` | OpenGL 纹理与设备映射证据 | 依赖 NVIDIA EGL/NVML 真实设备，未验证 |

适配器没有另起渲染引擎：它只把新 `VolumeAccessor/Camera/QualityState/clip` 映射到旧后端 `ResidencyKey/Camera/FrameRequest`，并复用旧后端的真实 GPU 管线；`SyntheticRaycastBackend` 明确标注为离线功能校验，不冒充真实后端。

## 7 可复现离线命令与实际结果

在仓库根执行：

```bash
python3 -B -m src.render.selftest
python3 -B -m src.protocol.selftest
python3 -B -m src.protocol.selftest --offline
python3 -B -m scripts.data.selftest
```

实际结果（2026-12-17，本机）：

- `python3 -B -m src.render.selftest`：**47/47 passed**（PNG 编解码/CRC/PIL 对照、D6 ZYX/非等距间距/空值、伪造 NetCDF 转置、相机基向量、裁剪、采样、事件顺序与失败语义、真实后端缺依赖明确失败、无静默回退、未导入 vtk/numpy/georender）。
- `python3 -B -m src.protocol.selftest`：**47/47 passed**（A2 完整入口未被破坏；离线合成后端 5 事件与 PNG 仍通过）。
- `python3 -B -m src.protocol.selftest --offline`：**40/40 passed**。
- `python3 -B -m scripts.data.selftest`：**10/10 passed**（仅只读核对，未改 `src/data/`）。

`LegacyVTKBackend.availability()` 本机登记缺失：旧仓库路径存在（只读可见），但当前 Python 环境缺少 `numpy`、`vtk`、`pynvml`、`netCDF4`（`importlib.util.find_spec` 为 None），`PIL` 存在。`start()` 因此抛出 `BackendUnavailableError`，消息含“拒绝回退到合成后端”。

## 8 未验证的设备依赖与边界

1. 真实 GPU 路径：NVIDIA EGL 上下文、VTK 9.7.1 GPU 体积映射、NVML 设备映射/占用/显存、双卡或单卡运行均未在本任务执行；`verified_on_gpu=False`。
2. 真实后端读取与渲染一致性：旧后端自行从旧 `manifests/datasets.tsv` 与原始数据路径读源并复核 SHA-256；未与 `src.data.loading.VolumeView` 数组逐元素比对，也未核验 D3/D4/D6/D7 真实体加载。
3. 正式数据的物理间距：旧后端硬编码 `SetSpacing(1,1,1)`；D5（`250m` 等距）与 D6（`0.5/100/100m` 非等距）在旧后端下会明确失败，需要旧后端升级或新的间距契约实现；本任务不另起渲染引擎。
4. 相机/裁剪/采样对齐：旧后端固定 `up=+z`、`fov=30°`、构造时固定 `step`；任意 `Camera.up/fov` 或逐请求 `sample_step` 会被拒绝。裁剪四元组坐标约定与旧后端 `FrameRequest.clip` 一致（xyz 索引），但未上机核验像素一致。
5. 传递函数与参考图：旧后端按字段生成调色板/灰窗，未消费 `transfer_function_id`；无统一参考图比对，`reference_output="none"`。
6. 旧后端 PNG 路径：`vtkPNGWriter` 输出未接入统一管道；当前统一链路只取 RGB 后由 `encode_png_rgb` 编码，未与旧后端原生 PNG 做字节/像素对照。
7. 端侧 WebGL2 呈现与跨机时钟：不在本任务范围；A2 已登记未验证。
8. 真实大数据读取依赖 `numpy/netCDF4/blosc` 缺失，本任务只用伪造 NetCDF/合成数组核对接口。

## 9 下游接口摘要

```python
from src.render import (
    BackendDescriptor, BackendContractError, BackendUnavailableError,
    VolumeRaycastBackend, RealBackendAdapter, SyntheticRaycastBackend,
    LegacyVTKBackend, BackendRegistry,
    VolumeAccessor, Camera, ClipPlane, RawFrame, parse_clip_plane,
    encode_png_rgb, decode_png_rgb, png_info,
    render_to_png, RenderOutput, backend_identity, require_eligible_backend,
)
```

- 真实采集前必须调用 `require_eligible_backend()`（或 `render_to_png(..., require_verified=True)`）；当前真实后端 `verified_on_gpu=False`，会明确拒绝。
- `render_to_png` 保持 A2 事件类型不变，新增的 payload 字段（`backend`、`clip`、`transfer_function_id`、`png_bytes`、`payload_sha256` 等）与现有 `event.schema.json` 兼容，A2 指标按 `payload_sha256` / `SERVER_ENCODE_DONE` 消费。
- 若需接入正式 D5/D6 非等距间距或逐请求采样，必须先扩展真实后端契约并重新上机核验；不得用合成结果替代。
