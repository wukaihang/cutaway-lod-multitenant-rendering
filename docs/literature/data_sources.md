# DELEGATE-LIT-001 数据来源核验表

> 执行日期：2026-12-17 · 外部检索仅限公开数据源元信息；未下载任何原始数据、未改原始数据、未操作 GPU。
> 只读本地证据来自已存在的 `docs/audit/asset_inventory.md`、`docs/audit/missing_and_conflict_report.md`（ENG-001），本次未改动这些文件。

## D4 — AdaSemSeg Parihaka（Zenodo）

| 项目 | 核验结果 |
|---|---|
| 发布方/数据集 | Saha S, Whitaker R. AdaSemSeg Processed Seismic Facies Dataset（F3/Parihaka/Penobscot）；内部 D4 = Parihaka 全体 |
| 版本/DOI | v0.1 题录：Zenodo DOI `10.5281/zenodo.21764042`，2026，CC BY 4.0 |
| 许可原文位置 | **未能核验**：本轮 WebSearch 未命中该 DOI 的 Zenodo 记录页（登记检索缺口；WebFetch 被拒）。CC BY 4.0 来自 v0.1 题录，未独立确认 |
| 入口与访问日期 | `https://doi.org/10.5281/zenodo.21764042`（题录登记页，未直取）；访问/检索日期 2026-12-17 |
| 字段/标签来源 | 本地只读审计：D4 NPZ 含 `labels` int32 + `attribute__seismic_amplitude` float32，`axis_order=zyx`，spacing=(1,1,1)，坐标单位 sample_index；来源归档 `Parihaka_data.zip`，`source_archive_sha256=6928a0ae…5e7c` |
| 尺寸/裁剪 | 1006×782×590（Z×Y×X），464,148,280 体；`crop_xyz=x[0:590] y[0:782] z[0:1006]` |
| 文件与哈希 | 616,156,064 B（587.6 MiB）；SHA-256 `174370c1…05d7`，ENG-001 重算一致 OK |
| 原始/派生关系 | D3 是 D4 的严格子体：`D3 == D4[384:896,384:768,0:384]` 逐元素相等；D3 为调试数据，不进正式主表 |
| 核验状态 | **部分核验**：尺寸/字段/哈希由本地只读审计确认；DOI 登记页与许可原文未能外部确认 |
| 可核验哈希 | 有本地重算一致记录（ENG-001）；未重新下载 |

## D5 — USGS SFCVM v21.1

| 项目 | 核验结果 |
|---|---|
| 发布方/版本 | USGS San Francisco Bay Region 3D Seismic Velocity Model (SFCVM) v21.1 |
| DOI | `10.5066/P9TRDCHE`（v0.1 题录）；本轮 WebSearch 未命中 DOI 登记页（检索缺口） |
| 许可 | CC0-1.0（v0.1 题录）；许可原文位置未能外部核验（WebFetch 被拒） |
| 入口与访问日期 | `https://doi.org/10.5066/P9TRDCHE`（未直取）；检索日期 2026-12-17 |
| 字段/类型 | 本地只读审计：双字段确认 —— `vp` float32（连续量）+ `zone_id` uint8（类别量，36 类含空值/water）；`zone_id` 不得按连续量插值 |
| 尺寸/空间 | 187×1141×541（Z×Y×X），115,431,547 体/字段；spacing_m_xyz=(250,250,250)；origin_crs_xy=[99286.2,149980.5]；origin_local_m_xyz=[0,0,-45000]；y_azimuth_deg=323.638；区域 CRS 记录于 metadata |
| 文件与哈希 | 577,166,819 B（550.5 MiB）；SHA-256 `1ad92c37…77d`，ENG-001 重算一致 OK。461.73 MB 恰为 `vp` 单字段十进制大小（诊断第 5 条成立） |
| 核验状态 | **部分核验**：字段/空间/哈希由本地只读审计确认；DOI 登记页与许可原文未能外部确认 |

## D6 — TNO GeoTOP v01r6s1

| 项目 | 核验结果 |
|---|---|
| 发布方/版本 | TNO / Geologische Dienst Nederland（荷兰地质调查局），BRO GeoTOP v01r6s1 |
| 入口 | `https://www.dinoloket.nl/en/detailing-the-upper-layers-with-geotop`（v0.1 题录）；本轮未命中公开页（WebFetch 被拒，检索缺口） |
| 许可 | NetCDF `terms_of_use`（个人非商业研究、禁止再分发原始数据）——来自本地只读审计记录；许可原文位置未能外部核验 |
| 字段/类型 | 本地审计：NetCDF4 变量 `strat` int16(fill 0)、`lithok` int16(fill −127)、`onz_lk` int16(fill −127)，坐标 x/y int32、z float32 |
| 尺寸/空间 | 256×2048×2048（Z×Y×X），xyz=2048×2048×256；x 144–2191、y 200–2247、z 0–255；间距 (100 m,100 m,0.5 m)；有效体素 235,066,366；EPSG 7415 边界见元数据 |
| 文件与哈希 | 316,033,088 B（301.4 MiB，压缩 NetCDF4）；SHA-256 `01e59e8f…89c`，ENG-001 重算一致 OK；128 个 parts 共 6.1 GiB 留存 |
| 核验状态 | **部分核验**：字段/空间/哈希由本地只读审计确认；公开入口与许可原文未能外部确认 |

## D7 — TGS/Geoscience Australia Poseidon near_stack（重点：源端与稀疏规则）

### 4.1 源端公开元信息（本次实际检索到）

| 项目 | 原始证据（公开来源） | 来源 |
|---|---|---|
| 数据集与发布方 | Poseidon 3D Seismic, Australia；Managed By **TGS**；数据由 **ConocoPhillips 与 Geoscience Australia** 提供 | AWS Open Data Registry `registry.opendata.aws/tgs-opendata-poseidon`；AWS Marketplace 产品页 |
| 许可 | **CC BY 4.0**（MDIO 转换版）；原始 SEG-Y 为 CC BY 3.0 AU | 同上（registry 与 Marketplace 均标注 License CC BY 4.0） |
| 资源类型/入口 | S3 Bucket `arn:aws:s3:::tgs-opendata-poseidon`，Region `us-west-2`，无需 AWS 账户（`aws s3 ls --no-sign-request s3://tgs-opendata-poseidon/`）；静态数据集 | 同上 |
| 坐标/范围 | GDA94 / MGA Zone 51；测区约 2,900 km²；near/mid/far/full stack (with AGC) + 抽稀 stacking velocity field | 同上 |
| 规模与分块（源 schema） | full-stack：`seismic (inline, crossline, time) float32`，维度 **3437 × 5053 × 1501**；`seismic` 以各向同性 **128³（约 8 MB）** 分块存储；`createdOn=2024-12-11T16:38:01Z`；含 `trace_mask`（bool，标记 live traces）坐标 | TGS《MDIO v1: schematizing seismic data for AI and processing》公开 PDF（IMAGE 2025 投稿） |
| 与脚本一致性 | 脚本 `BASE=https://tgs-opendata-poseidon.s3.amazonaws.com/near_stack.mdio`、`SOURCE_SHAPE_XYZ=(3437,5053,1501)`、`SOURCE_CHUNK_XYZ=(128,128,128)`、dtype `<f4`、Blosc —— **与公开源 schema 一致**（维度、分块、dtype、压缩器均可对应） | `scripts/poseidon_large.py`（只读）；TGS MDIO v1 PDF |

### 4.2 稀疏规则（公开规范 + 本地只读审计）

| 项目 | 证据 |
|---|---|
| Zarr v2 稀疏规则（公开规范） | Zarr 官方：格式为**稀疏**——数据等于 `fill_value`（通常为 0）的分块可不写入存储，读取时按空块假定；Zarr-Python 2.11 起 `write_empty_chunks` 默认 `False`，即分块若整体等于 fill_value 则不存储；设为 `True` 时所有分块均存储。`fill_value` 用于未初始化区域 |
| 对本数据的适用条件 | `12-22-0.blosc` 是否在源端存在取决于：源 `seismic` 数组的 `fill_value`、`write_empty_chunks` 设置、以及该分块是否整体等于 fill_value。**本次未能从源端 `.zmetadata/.zarray` 读到 `fill_value`，也未能对对象做 HEAD，故不能判定** |
| 脚本对稀疏的处理缺口 | `scripts/poseidon_large.py::_verify_metadata()` 只校验 `shape/chunks/dtype/compressor`，**不校验 `fill_value`**；`_download_one()` 对预期键逐个请求，块无效即抛错。脚本隐含假设“预期键在源端全部存在”，未实现 fill chunk 缺失时的补零逻辑 |
| 本地只读事实（ENG-001） | 扩展裁剪预期键集：x∈[4,19)、y∈[8,23)、z∈[0,12) = **3072 键**；z=11 为边界块整面（256 块）。源目录实际 **3071 个 `.blosc`**；唯一缺失键 **`12-22-0.blosc`**（位于 z=0 层，非边界块）；各轴内部无空洞；3071/3071 现存块 Blosc 解码成功且长度均 8,388,608 B（128³×4） |
| 缺失块邻域性质 | 邻域 x=10–13、y=20–23、z=0 现存块均为 **1,072 B 常量/近零块**——说明源端**存储了**这类近常量块（与“fill chunk 一概不存”的朴素假设不同）；但既可能是源端未存 fill chunk，也可能是下载中断，离线无法区分 |
| 路径结构 | 扩展目录 `source_chunks` 是指向**原裁剪** `source_chunks` 的符号链接；扩展裁剪无独立分块目录、无 `manifest.json`、无 `amplitude.npy`、无下载/转换日志 |

### 4.3 `12-22-0.blosc` 存在性核实结论

- **未能取得源端 HEAD 原始证据**：`Bash` 与 `WebFetch` 均被权限拒绝，无法对 `https://tgs-opendata-poseidon…/near_stack.mdio/seismic/12/22/0` 做 HTTP HEAD/GET，也无法读取源 `.zmetadata` 的 `fill_value`。
- **公开检索的边界**：AWS registry、TGS MDIO v1 论文确认了源 schema、分块规则与许可，但公开索引不逐对象列出 S3 分块，因此**无法从公开网页确认单个 `12/22/0` 对象是否存在**。
- **结论（阻断，沿用 ENG-001 B1）**：`3071 ≠ 3072`，缺 1 键且无扩展专属 manifest/NPY/日志；在取得源端存在性证据或补齐之前，**D7 扩展裁剪不可进入 E3-5**；正式实验只能用原裁剪（1728/1728 全核验）。
- **建议的后续核验动作（本任务未执行）**：在允许联网/命令行的委派中，用 `aws s3api head-object --no-sign-request --bucket tgs-opendata-poseidon --key near_stack.mdio/seismic/12/22/0` 判断对象是否存在；若 404 则读取 `.zmetadata` 的 `fill_value` 证明是否为 fill chunk，并在 `poseidon_large.py` 补“fill chunk 按 fill_value 补零”逻辑；若 200 则补齐下载并生成扩展 manifest/NPY 后复算哈希。**禁止下载块**的要求在本任务中已遵守（未下载任何块）。

### 4.4 与顶层设计的口径核对

- 设计稿 §4.2 原裁剪理论净数据 13.19 GiB、扩展裁剪 23.45 GiB、扩展为原裁剪 16/9 倍 —— 与本地只读审计的字节数（14,165,213,184 B≈13.1924 GiB；25,181,260,216 B≈23.4531 GiB）一致。
- 设计稿“扩展裁剪已完成下载、3071 个 `.blosc`”计数属实，但完整性待核验（ ENG-001 B1 阻断）。
