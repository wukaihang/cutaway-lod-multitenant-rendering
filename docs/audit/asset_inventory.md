# DELEGATE-ENG-001 现有工程与数据资产核验清单

> 任务编号 DELEGATE-ENG-001 · 核验日期 2026-12-17 · 只读审计，未复制大体数据、未迁移或修改原文件、未执行渲染、未操作 GPU。
> 允许写入范围：`docs/audit/`、`manifests/audit/`。机器可读逐行记录见 `manifests/audit/dataset_audit.tsv`；缺失与冲突见 `docs/audit/missing_and_conflict_report.md`。
> 哈希方法：SHA-256，按 16–32 MiB 分块流式重算，与旧清单 `processed_sha256` 或 D7 `manifest.json` 中的记录逐字节比较。“OK”表示本次重算一致。

## 1 核验范围与路径拓扑

| 角色 | 实际路径 | 说明 |
|---|---|---|
| 当前仓库 | `/home/wukaihang/projects/geo-cloud-rendering` | 仅 `docs/`（两份设计稿）和 `scripts/`（GPU 占位、Poseidon 扩展裁剪脚本）。审计前无 `docs/audit/`、`manifests/audit/`。 |
| 旧项目（代码与清单） | `/home/wukaihang/projects/multi-gpu-geological-rendering` | Git HEAD `8704a2e3837ab59cd76eed4dc1680fd0ca41a46e`（2026-12-17）。清单位于 `manifests/datasets.tsv`（9 条）与 `manifests/README.md`。 |
| 旧项目（数据根） | `/nvme_data/wukaihang/multi-gpu-geological-rendering` | `datasets/raw|interim|processed|checksums/`；清单副本位于 `formal-worktree-20261116/manifests/datasets.tsv`。数据文件本体不在此仓库 Git 内。 |
| D7 扩展裁剪路径 | `/home/wukaihang/geo-data/poseidon/poseidon-near-z1501-y2048-x2048-v1` | **仅含一个符号链接** `source_chunks → /nvme_data/.../poseidon-near-z1501-y1536-x1536-v1/source_chunks`；无 `manifest.json`、无 `amplitude.npy`、无下载日志。 |

清单版本差异：`/home/.../manifests/datasets.tsv`（9 行、2026-12-14）覆盖 D1–D7 全部对象，`/nvme_data/.../formal-worktree-.../datasets.tsv`（8 行、2026-11-07）只覆盖 F3/GemPy/GeoTOP 小样/C-tier，未含 Parihaka、Poseidon、SFCVM。**以含 9 条的清单为核验基准**。

## 2 D1–D6 实测资产

尺寸记号均为 `Z×Y×X`。十进制 MB/GB 与二进制 MiB/GiB 分别标注。NPZ 内嵌 `metadata_utf8`/`metadata` 已解码核对来源、`axis_order=zyx` 与裁剪区间。

| 设计编号 | 数据集 ID | 真实路径（相对数据根 `/nvme_data/wukaihang/multi-gpu-geological-rendering`） | 来源/版本/许可 | 字段与类型 | 尺寸 | 空间信息 | 文件大小 | SHA-256 状态 |
|---|---|---|---|---|---|---|---|---|
| D1 | `f3-adasemseg-facies-z255-y512-x401-v1` | `datasets/processed/f3/f3-adasemseg-facies-z255-y512-x401-v1.npz` | Zenodo 21764042，F3_data.zip/F3/train；CC BY 4.0（处理版） | `labels` int32；`attribute__seismic_amplitude` float32；`spacing` float64；`metadata_utf8` | 255×512×401（52,354,560 体） | `crop_xyz = x[0:401] y[94:606] z[0:255]`；`coordinate_unit=sample_index`；spacing=(1,1,1) | 193,959,427 B（185.0 MiB） | 清单 `03159c92…d2dab` → 重算一致 OK |
| D2 | `penobscot-facies-z806-y320-x320-v1` | `datasets/processed/penobscot/penobscot-facies-z806-y320-x320-v1.npz` | Zenodo 21764042，Penobscot_data.zip；CC BY 4.0（处理版） | `labels` int32；`attribute__seismic_amplitude` float32；`spacing` float64；`metadata_utf8` | 806×320×320（82,534,400 体） | `crop_xyz = x[70:390] y[80:400] z[64:870]`；sample_index；spacing=(1,1,1) | 101,191,096 B（96.5 MiB） | `dcebddbf…6595` → OK |
| D3 | `parihaka-facies-z512-y384-x384-v1` | `datasets/processed/parihaka/parihaka-facies-z512-y384-x384-v1.npz` | Zenodo 21764042，Parihaka_data.zip/train pair；CC BY 4.0 | 同 D1（`labels` int32 + 振幅 float32） | 512×384×384（75,497,472 体） | `crop_xyz = x[0:384] y[384:768] z[384:896]`；sample_index | 100,492,801 B（95.9 MiB） | `78e5d951…4b3` → OK |
| D4 | `parihaka-facies-full-z1006-y782-x590-v1` | `datasets/processed/parihaka/parihaka-facies-full-z1006-y782-x590-v1.npz` | 与 D3 同一归档，全量 train pair；CC BY 4.0 | 同 D3 | 1006×782×590（464,148,280 体） | `crop_xyz = x[0:590] y[0:782] z[0:1006]`；sample_index | 616,156,064 B（587.6 MiB） | `174370c1…05d7` → OK |
| D5 | `usgs-sfcvm-v21-1-detailed-250m-v1` | `datasets/processed/sfcvm/usgs-sfcvm-v21-1-detailed-250m-v1.npz` | USGS SFCVM v21.1，DOI 10.5066/P9TRDCHE；CC0-1.0 | **`vp` float32（纵波速度 m/s）+ `zone_id` uint8（地质分区编号）+ `metadata`**（双字段确认） | 187×1141×541（115,431,547 体/字段） | `spacing_m_xyz=(250,250,250)`；`origin_crs_xy=[99286.2,149980.5]`；`origin_local_m_xyz=[0,0,-45000]`；`y_azimuth_deg=323.638`；区域 CRS 记录于 `metadata` | 577,166,819 B（550.5 MiB） | `1ad92c37…77d` → OK |
| D6（大块，对应设计稿 D6） | `geotop-v01r6s1-x144-2191-y200-2247-z0-255` | `datasets/raw/geotop-large/geotop-v01r6s1-x144-2191-y200-2247-z0-255.nc4` | TNO/Geologische Dienst Nederland，GeoTOP v01r6s1；NetCDF `terms_of_use`（个人非商业研究、禁止再分发原始数据） | NetCDF4 变量 `strat` int16(fill 0)、`lithok` int16(fill −127)、`onz_lk` int16(fill −127)，坐标 `x` int32、`y` int32、`z` float32 | 256×2048×2048（1,073,741,824 体/字段），xyz 为 2048×2048×256 | x 144–2191、y 200–2247、z 0–255；间距 (100 m, 100 m, 0.5 m)；有效体素 235,066,366；EPSG 7415 坐标边界见 NPZ 元数据 | 316,033,088 B（301.4 MiB，压缩 NetCDF4） | `01e59e8f…89c` → OK；128 个 parts 共 6.1 GiB 与 `…z0-255.json`（52,891 B）留存 |
| D6（预览子区，与 D6 大块重叠） | `geotop-v01r6s1-x1428-1939-y902-1413-z0-191` | `datasets/raw/geotop/geotop-v01r6s1-x1428-1939-y902-1413-z0-191.nc4` | 同上；闭区间 OPeNDAP 子集 | 同上三字段；每字段有效 25,207,229 体 | 192×512×512 | x 1428–1939、y 902–1413、z 0–191；间距 (100,100,0.5) m | 31,536,977 B（30.1 MiB） | `609dddeb…607` → OK |
| D6（小样 NPZ，仅先导） | `geotop-v01r6s1-z128-y160-x160-v1` | `datasets/processed/geotop/geotop-v01r6s1-z128-y160-x160-v1.npz` | 同上，从预览子区 `z[0:128] y[0:160] x[0:160]` 转换 | `labels` int32（0–8）、`attribute__model_uncertainty` float32（0–100）、`spacing` float64 | 128×160×160 | `spacing_zyx_m=[0.5,100,100]`；EPSG 7415 边界入元数据 | 4,137,772 B（3.9 MiB） | `c5c63729…a02` → OK |

补充先导资产（不进正式主表）：`datasets/processed/f3/f3-masks-z128-y256-x128-v1.npz`、`f3-masks-z256-y512-x512-v1.npz`、`datasets/processed/gempy/gempy-faulted-{64,128,256}-v1.npz`、`datasets/processed/chapter4/ctier/f3-original-amplitude-{full,small,medium}-v1/amplitude.npy`、`f3-demo-2023-horizons-full-grid-v1`、`f3-original-amplitude-full-lod-v2`。C-tier 完整振幅 NPY 为 462×951×651 float32（1,144,098,776 B），带 600,515 有效道/18,586 填零道掩膜，可作 D1 之外的协议与代价先导。

### 2.1 D5 双字段核验（验收项）

- 实测字段恰为 `vp` float32 与 `zone_id` uint8，形状均 (187,1141,541)；`zone_ids` 字典含 36 类（含空值/`null`/water），`zone_counts` 长度 36，`outside=0`。
- 体素总数 115,431,547：单 float32 字段 461,726,188 B ≈ **461.73 MB（十进制）**，uint8 字段 115,431,547 B ≈ 115.43 MB；两字段合计 577,157,735 B，加元数据后文件 577,166,819 B ≈ **577.16 MB / 550.5 MiB**。
- 结论：设计稿诊断第 5 条指出的“约 462 MB 仅相当于一个 float32 字段”成立；462 MB 是**单字段**数值，不是 D5 全文件大小。D5 双字段类型已核实，`vp` 为连续量、`zone_id` 为类别量，后续规范不得把 `zone_id` 当连续量插值。

### 2.2 D6 存储核验（验收项）

- 正式 D6 大块以**原始压缩 NetCDF4** 存储，不以前处理 NPZ 形式存在；`netCDF4.Dataset` 只读打开成功，维度 x=2048、y=2048、z=256，三字段均为 int16，加载时解码 fill mask 与类别索引（`georender.data.geotop`）。
- 已下载的 128 个 OPeNDAP 分块（6.1 GiB）与合并文件、来源 JSON、字段有效数记录并存；合并文件 SHA-256 与 9 条清单一致。
- 全稠密展开量级提示：1,073,741,824 体 × 3 字段 × 2 B = 6.0 GiB（十进制 6.44 GB），若转为 R8 索引另计掩膜；这与 `datasets/processed/geotop/` 下 128×160×160 小样（4 MB）不是同一量级，规模对照不应引用小样。

### 2.3 D3/D4 重叠与可复用能力（验收项）

- 两者来源同为 Zenodo 21764042 的 `Parihaka_data.zip`，`source_archive_sha256` 均为 `6928a0ae…5e7c`；`axis_order=zyx`、`coordinate_unit=sample_index`、spacing=(1,1,1) 一致。
- 逐元素比对 `D3 == D4[384:896, 384:768, 0:384]`：`labels` 与 `attribute__seismic_amplitude` 两个数组均 `array_equal=True`，最大绝对差 0。
- 结论：D3 是 D4 的**严格子体**，可由 D4 半开区间切片无失真复现；D4 可同时覆盖 D3 的代理/轨迹/链路调试用途，但两者训练/测试分组须保持一致，且 D3 不进入正式性能主表。

## 3 D7 Poseidon：两种裁剪分别登记

共用源：`https://tgs-opendata-poseidon.s3.amazonaws.com/near_stack.mdio`，Zarr v2 `seismic`，源形状 xyz=(3437,5053,1501)，分块 xyz=(128,128,128)，dtype `<f4`，Blosc 压缩；源 `.zmetadata` 记录 SHA-256 `04a55583…8467`（下载时记录，本次未联网复核）。分块键规则来自脚本：`key=(x,y,z)`，三轴取 `range(lo//128, (hi+127)//128)`，文件名 `x-y-z.blosc`；域内取 `max/min` 半开裁剪，写入 NPY 时转置为 zyx。

### 3.1 原裁剪 `poseidon-near-z1501-y1536-x1536-v1`（正式主表）

| 项目 | 实测 |
|---|---|
| 输出目录 | `/nvme_data/wukaihang/multi-gpu-geological-rendering/datasets/processed/poseidon/poseidon-near-z1501-y1536-x1536-v1/` |
| 脚本/元数据 | `georender/data/poseidon.py`；`manifest.json`（`crop_xyz=[[640,2176],[1024,2560],[0,1501]]`） |
| 输出 | `amplitude.npy`：14,165,213,312 B，形状 (1501,1536,1536)，float32，理论净数据 14,165,213,184 B = 13.1924 GiB，余 128 B 为 NPY 头 |
| 字段 | `near_angle_stack_amplitude` 单振幅；`geological_labels_available=false`；spacing=`sample_index`；最小 −206152.125、最大 228205.25、非零体比例 0.793565 |
| 预期分块键 | x∈[5,16]、y∈[8,19]、z∈[0,11] → 12×12×12 = **1728 键**；x/y 裁剪边界恰为 128 的整数倍，z 上界 1501 落在第 11 块内部（末块仅用前 93 个样本），因此 z=11 整面为边界块（144 块），全部齐全 |
| 缺失/多余 | 1728 键全部存在；manifest 记录 1728 条。当前 `source_chunks/` 共 3071 个 `.blosc`，其中 1343 个**超出原裁剪键集**（属于下方扩展裁剪范围），对原裁剪为“多余”，但不影响原裁剪输出 |
| 解码与哈希 | 1728 个键逐块 SHA-256、字节大小与 manifest 全部一致（0 不符）；3071 个现存块（含 1343 额外块）Blosc 解码均成功且长度均为 128³×4=8,388,608 B（0 失败）；`amplitude.npy` 重算 SHA-256 `f6882cd6…52af` 与 manifest 一致 |
| 覆盖范围 | 100%（1728/1728）；下载日志 `download2.log` 记录 download/convert 均到 1728/1728 |
| 结论 | **原裁剪可用**：分块、转置、最终 NPY、哈希与范围均通过。单字段振幅体无解释标签，只做振幅结构/梯度评价，不得据此声称地层解释准确率。 |

### 3.2 扩展裁剪 `poseidon-near-z1501-y2048-x2048-v1`（E3-5 规模对照候选）

| 项目 | 实测 |
|---|---|
| 声明路径 | `/home/wukaihang/geo-data/poseidon/poseidon-near-z1501-y2048-x2048-v1/`；实际只有 `source_chunks` 符号链接指向原裁剪的 `source_chunks/`（解析目标为 `/nvme_data/.../poseidon-near-z1501-y1536-x1536-v1/source_chunks`） |
| 规范来源 | 当前仓库 `scripts/poseidon_large.py` 与原项目 `georender/data/poseidon.py` **仅两行不同**：`CROP_XYZ=((512,2560),(1024,3072),(0,1501))`、`DATASET_ID=poseidon-near-z1501-y2048-x2048-v1`；其余下载/校验/转换逻辑逐字节一致 |
| 预期输出（未生成） | 形状 (1501,2048,2048) float32，净数据 25,181,260,216 B = 23.4531 GiB，加头 25,181,260,344 B；应生成 `amplitude.npy` 与 `manifest.json`，两者均**不存在** |
| 预期分块键 | 按同一规则：x∈[4,19]、y∈[8,23]、z∈[0,11] → 16×16×12 = **3072 键**；x/y 边界仍与 128 对齐，z=11 为边界块整面（256 块） |
| 实际分块 | 3071 个 `.blosc`（经符号链接共享），无一个超出预期键集；x 覆盖 4–19、y 覆盖 8–23、z 覆盖 0–11，各轴内部无空洞 |
| 缺失 | **1 个键：`12-22-0.blosc`**。其邻域（x=10–13、y=20–23、z=0）现存块均为 1,072 B 常量/近零块，因此既可能是源端未存 fill chunk，也可能是下载中断；离线审计无法区分，需联网 HEAD 或扩展裁剪专属日志确认。该文件在 z=0 层，不是 z=11 边界块 |
| 多余 | 0（相对于 3072 键）；相对于原裁剪 1728 键，多出的 1343 块正是扩展裁剪所需的外环块 |
| 解码 | 3071 个现存块全部 Blosc 解码成功，长度均为 8,388,608 B；0 失败 |
| 哈希与校验 | 扩展裁剪**无自身 manifest**：1343 个外环块无 SHA-256 记录；1728 个共享块沿用原裁剪 manifest 且重算一致。无法对 3072 键做端到端哈希校验 |
| 覆盖范围 | 3071/3072 = 99.967%；**不满足完整覆盖** |
| 结论 | **不可直接进入 E3-5**。设计稿“已完成下载、3071 个文件”的计数属实，但 `3071 ≠ 3072`，缺 1 键且无 manifest/NPY/专属日志。必须先补齐或证明源端无该块、再按 `poseidon_large.py` 生成 `manifest.json` 与 `amplitude.npy` 并复算哈希。 |

## 4 当前仓库与旧项目可复用工程能力

| 资产 | 路径 | 可复用判断 |
|---|---|---|
| GPU 占位脚本 | `scripts/gpu_idle_keeper.py`（当前仓库） | SHA-256 `edd8ee06…93a5`，与旧项目 `scripts/gpu_idle_keeper.py` **逐字节相同**；配套 `scripts/README_gpu_idle_keeper.md`、`scripts/test_gpu_idle_keeper.py`（83 行）可直接复用，遵守“占卡前暂停、结束恢复、不终止他人任务”约定。本次未运行。 |
| Poseidon 扩展裁剪转换器 | `scripts/poseidon_large.py`（当前仓库） | 207 行；与旧项目 `georender/data/poseidon.py` 仅裁剪常量与数据集 ID 两处不同。可复用于补齐 3072 键后的下载/解码/转置/清单生成；本次未执行下载或转换。 |
| 旧项目设计文档 | 两份 `docs/实验顶层设计*.md`（当前仓库） | 审计的输入基线，未修改。 |
| 体数据后端与适配器 | 旧项目 `georender/backend/`、`georender/data/{catalog,convert_pair,convert_f3,geotop,sfcvm,poseidon,seismic_pair,npz,provenance,inventory}.py` | 可作为统一体光线投射与数据加载的候选复用模块；需按 v0.2 §2.2 冻结条件（坐标、采样、传递函数、空值、参考图）复核后才能成为主线后端。 |
| 会话/调度与测量 | 旧项目 `geosession/{scheduling,placement,dispatcher,workload,replay,gates,measure}.py`、`geoview/{transport,dispatch,analysis,footprint,sector}/` | 覆盖请求终态、驻留/迁移、双卡调度与日志分析的既有实现，是 ENG-004/006/007/008 的候选起点；本任务只登记路径，不迁移代码。 |
| 既有清单与校验脚本 | 旧项目 `manifests/datasets.tsv`、`manifests/README.md`、`georender/data/catalog.py`、`georender/tests/test_real_inputs.py` | 提供 SHA-256 冻结版本、真实输入重建与数组级对账方法；D3/D4 与 D1–D6 的哈希复核采用了同一口径。 |

旧项目数据本体散落在 `/nvme_data/wukaihang/multi-gpu-geological-rendering/datasets/{raw,interim,processed,checksums}` 与 `/home/wukaihang/geo-data/poseidon/`，不属于当前仓库；本次未复制、未迁移、未删除任何原始数据。

## 5 核验方法与局限

- 只读操作：`find`/`ls`/`stat`/`du`、文本读取、Python `np.load(mmap_mode='r')`、`netCDF4.Dataset`、`Blosc().decode`、SHA-256 重算。所有写入仅限本任务三份交付物。
- 未联网：源 `.zmetadata` 哈希、Zenodo/OPeNDAP 原始归档哈希仅沿用清单记录并做本地归档交叉核对；未重新下载。`12-22-0.blosc` 是否源端存在无法离线判定。
- 未执行渲染、未查询或操作 GPU、未运行占用脚本、未改动任何原文件或旧项目仓库。
