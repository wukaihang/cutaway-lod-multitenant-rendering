# DELEGATE-ENG-003 数据与代理公开接口（docs/protocols/data.md）

> 任务 DELEGATE-ENG-003 · 2026-12-17 · 实现包 `src.data`（从仓库根执行 `python3`）。
> 一切数据事实以 `docs/audit/*.md` 与 `manifests/audit/dataset_audit.tsv` 为准；本文件只定义**接口与规则**，不登记任何实验数值。
> 本接口供 ENG-004/005/006/008 直接衔接；实现文件见 `src/data/`，离线自检见 `scripts/data/selftest.py`。

## 0 范围与硬约束

- 只读审计结果，不改原始测区、不写共享源目录、不下载/不联网、不装依赖、不操作 GPU、不跑正式或先导实验。
- 本包**默认不读取原始体数据**；`open_volume()` 只在调用方显式给出真实路径时才读，且对 BLOCKED 数据集直接抛错。
- 功能校验只允许 CPU 小型合成数组；不得把合成结果写成实验数据。无 numpy 时 `proxy.py` 用最小嵌套列表路径完成合成自检，不联网安装依赖。
- 以 [A4 后续记录](../literature/primary/dataset_checks.md) 区分键集与成品。原裁剪核验自身 1728 键，其余 1344 键不参与判定。历史审计的 1343 是补块前外环数。
- D7 扩展裁剪 **fail closed**：半开网格 `x[4,20) y[8,24) z[0,12)`，缺任意预期键或无专属 manifest/NPY 即不完整，**禁止按相邻块推填**。
- 任务类绑定与性能标定是两个独立状态：`binding_status`/`frozen` 只表示绑定已固定，`calibration_status=uncalibrated` 表示性能尚未由 E4-1 实测。

## 1 公开接口（尽早冻结）

```python
from src.data import (
    # 目录与审计事实
    DATASET_CATALOG, DatasetSpec, HashInfo, get_dataset,
    # 字段类型
    FieldKind, FieldSpec, FIELD_SPECS, field_spec, is_volume_field,
    validate_field_spec, validate_all_field_specs,
    # 哈希与完整性
    sha256_file, sha256_bytes, hash_matches,
    # D7 分块网格（半开 + fail closed）
    CHUNK_XYZ, D7_ORIGINAL_CROP, D7_EXTENDED_CROP, D7_MISSING_KEY,
    chunk_key_range, expected_chunk_keys, validate_chunk_inventory,
    validate_d7_original, validate_d7_extended, ChunkReport,
    # 代理
    ProxySpec, plan_proxy, build_proxy, verify_proxy, category_report,
    # 场景与编号
    TRAJECTORIES, TASK_CLASSES, LAYOUTS, TASK_ASSET_BINDING,
    TASK_ALLOWED_ASSETS, MULTI_VIEW_LAYOUTS, Scene,
    validate_identifiers, validate_scenes, load_scene_config,
    # 数据读入（惰性）
    open_volume, VolumeView, resolve_source_path, assert_no_write_to_shared_source,
)
```

## 2 数据结构

| 对象 | 关键字段 | 说明 |
|---|---|---|
| `DatasetSpec` | `asset_id, dataset_id, design_role, admitted, storage, source_path, shape_zyx, fields, crop_xyz, spacing, axis_order, size_bytes, hash, coverage, forbidden_use, notes` | 11 条资产，逐行对应审计 TSV；`admitted=False` 表示不得进入正式/规模使用；`axis_order` 记录原生轴序（D6=`xyz`，其余=`zyx`） |
| `HashInfo` | `algorithm, recorded, status, note` | `recorded` 允许审计中的截断写法（`前…后`），`hash_matches()` 按前后缀比对 |
| `FieldSpec` | `name, kind, dtype, fill_value, categories, category_count, categories_unverified, units, interpolation_allowed, note` | `kind ∈ {continuous, categorical, spatial_coord, metadata, mask}`；仅 continuous/categorical 可作为体字段 |
| `ProxySpec` | `proxy_id, source_asset_id, field_name, field_kind, source_shape_zyx, proxy_shape_zyx, downsample_zyx, aggregation, origin_zyx, fill_value, notes` | 记录代理体素到源半开区间的映射，保证空间可追溯 |
| `ChunkReport` | `asset_id, expected_count, present_count, missing, extra, ignored_extra, coverage, complete, status, reasons` | `status ∈ {PASS, FAIL_CLOSED}`；原裁剪的 `ignored_extra` 为外环块 |
| `Scene` | `scene_id, asset_id, fields, trajectory, task_class, layout, quality_tiers, binding_status, calibration_status, notes` | 场景唯一键；`Scene.from_dict()` 与 `scene.schema.json` 同构 |

## 3 关键函数契约

```python
get_dataset(asset_id) -> DatasetSpec                    # 未知 id 抛 DataSpecError
field_spec(asset_id, field_name) -> FieldSpec
is_volume_field(spec) -> bool                           # 仅 continuous/categorical
validate_field_spec(spec) -> None                       # 类别字段 interpolation_allowed=True 即抛错

sha256_file(path, chunk_bytes=16*1024*1024) -> (hexdigest, size_bytes)
hash_matches(recorded, computed) -> bool                # 支持 "前…后" 截断

chunk_key_range(crop_xyz, chunk_xyz=CHUNK_XYZ) -> dict[str, range]
expected_chunk_keys(crop_xyz, chunk_xyz=CHUNK_XYZ) -> frozenset[str]
validate_chunk_inventory(expected, present) -> ChunkReport
validate_d7_original(present_keys) -> ChunkReport       # 按原裁剪 1728 键集，外环块仅 ignored_extra
validate_d7_extended(present_keys) -> ChunkReport       # 缺 12-22-0 或无成品即 FAIL_CLOSED

plan_proxy(shape_zyx, factors_zyx, field_spec, proxy_id, source_asset_id) -> ProxySpec
build_proxy(array, spec) -> ndarray                     # 连续=块均值；类别=块内众数(忽略 fill)，禁止插值
verify_proxy(array, proxy, spec) -> dict                 # 形状/dtype/类别值域/无新类别/fill 不参与有效聚合
category_report(source, proxy, spec) -> dict             # 分类别计数，支撑少数类别保留率

open_volume(spec, field_names=None) -> VolumeView        # 惰性；BLOCKED 直接抛 BlockedDatasetError
resolve_source_path(spec, root=None) -> str             # 只返回记录路径，不写
assert_no_write_to_shared_source(path) -> None           # 拒绝写入 D7 共享源目录
validate_identifiers() -> None / validate_scenes(scenes) -> None
load_scene_config(path) -> tuple[Scene, ...]             # 解析 configs/scenes/scenes.json 并校验
```

## 4 规则摘要

1. **连续 vs 类别**：`vp`、`amplitude`、`attribute__model_uncertainty` 为连续量；`labels`、`zone_id`、`strat`、`lithok`、`onz_lk` 为类别量。类别量只做保持合法类别的聚合（众数/最近），不得插值产生新值。空值（fill）不参与连续均值或类别众数；全空块输出 fill。
2. **D5**：`zone_id` uint8 为 36 类分区（含空值/water，类别集合未逐值冻结），保持类别合法；`vp` 为连续速度。`462 MB` 是 `vp` 单字段十进制口径，不是文件大小。合法类别只保证不产生新类别，不等于稀有薄层/少数类别已保真。
3. **D6**：正式大块为压缩 NetCDF4，原生轴序 `xyz`，加载时校验变量维名、维数、类型及 _FillValue，转内部 `zyx` 并保留掩码。坐标须为同名一维变量，方向写入 `step_m_zyx`（带符号米制步长），单元素轴步长为 None；物理间距 `x=100m, y=100m, z=0.5m`（zyx=(0.5,100,100)）；`strat` fill=0、`lithok` fill=-127、`onz_lk` fill=-127，各字段有效单元 235066366。`x/y/z` 为坐标，不是体字段；`D6-preview`、`D6-pilot-npz` 未准入，禁止当作正式体或用于规模/显存主张。
4. **D7**　原裁剪 1728/1728。A4 已记录扩展 3072/3072 键，补回对象未独立解码，扩展尚缺清单、成品与完整哈希，维持 `FAIL_CLOSED`。目录和报告分别标记初核与 A4 记录。报告生成器复算两个快照的合成键集。
5. **任务类与场景**：`T1=D5`、`T2=D4`、`T3=D6` 正式大块、`T4=D7-original`、`T5=多对象或多视图组合`（至少 `D4+L2` 合法实例）。场景 `binding_status=bound` 与 `calibration_status=uncalibrated` 分开记录；`calibration_status` 只有在 E4-1 实测后才能改为 `calibrated`。

## 5 运行（仓库根）

```bash
python3 -B -m scripts.data.selftest          # 合成样本功能、T2/T5、schema 一致性、D7 与代理校验
python3 -B -m scripts.data.selftest_io       # 真实文件加载路径：合成 NPZ / NetCDF4 / Blosc 夹具，隔离于正式输入
python3 -B -m scripts.data.check_integrity   # 依据审计 TSV 与场景配置做复核，更新完整性报告
python3 -B -m scripts.data.make_proxy --demo # 合成代理演示
```

`selftest_io` 需本机具备 `numpy`、`netCDF4`、`blosc`、`jsonschema`；安装命令（隔离环境）：

```bash
python3 -m venv /tmp/eng003-venv
/tmp/eng003-venv/bin/pip install numpy netCDF4 blosc jsonschema
```

覆盖 `src/data/loading.py` 的三条加载路径：`_load_npz`（字段与元数据登记）、`_load_netcdf4`（原生 `xyz`→内部 `zyx` 转置、`fill_value` 解码为掩码、掩码规则登记）、`_load_npy_chunks`（真实 Blosc 解码、转置与原裁剪缺块 fail closed）。Blosc 用例以 `unittest.mock` 把裁剪缩为 4×4×4，避开 14 GB 全量装配；解码/转置/缺块逻辑不变。夹具只写入 `tempfile` 临时目录，不读原始测区、不写共享源目录，不产生实验数值。
