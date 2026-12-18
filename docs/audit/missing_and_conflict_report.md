# DELEGATE-ENG-001 缺失与冲突报告

> 任务编号 DELEGATE-ENG-001 · 核验日期 2026-12-17 · 只读核验，未修改任何原始资产。
> 配套文件：`docs/audit/asset_inventory.md`、`manifests/audit/dataset_audit.tsv`。
> 级别：**阻断**（不能在核验通过前用于正式实验或规模对照）、**需澄清**（需在设计稿或清单中固定口径）、**已解释**（差异有实测依据，可直接修订文字）。

## 一、阻断项

### B1 D7 扩展裁剪缺 1 个分块且无成品，不能进入 E3-5

| 项目 | 证据 |
|---|---|
| 设计稿记录 | `docs/实验顶层设计.md` §4.2：扩展裁剪 `poseidon-near-z1501-y2048-x2048-v1` “已完成下载”，源目录内有 3071 个 `.blosc`，完整性待核验 |
| 脚本预期 | `scripts/poseidon_large.py`：`CROP_XYZ=((512,2560),(1024,3072),(0,1501))`；`_chunk_keys()` 按 `range(lo//128,(hi+127)//128)` 生成 x[4:19)×y[8:23)×z[0:12) = **3072 键** |
| 实测 | 3071 个 `.blosc`；x=4–19、y=8–23、z=0–11 各轴内部连续；唯一缺失键 **`12-22-0.blosc`**；无超出预期键集的多余文件 |
| 成品 | 扩展目录中**没有** `manifest.json`、**没有** `amplitude.npy`、**没有**下载或转换日志；脚本默认输出根 `/nvme_data/.../poseidon-near-z1501-y2048-x2048-v1` 亦不存在，唯一扩展路径为 `/home/wukaihang/geo-data/poseidon/poseidon-near-z1501-y2048-x2048-v1` |
| 路径结构 | 扩展目录的 `source_chunks` 是指向**原裁剪** `source_chunks` 的符号链接；扩展裁剪并未拥有独立分块目录，3071 块与原裁剪共享 |
| 可解码性 | 3071/3071 块 Blosc 解码成功，长度均为 8,388,608 B；1728 个共享块与原裁剪 manifest 的 SHA-256/大小全一致；1343 个外环块无哈希记录 |
| 缺失块性质 | 缺失键 (12,22,0)，z=0 层；邻域 x=10–13, y=20–23, z=0 现存块均为 1,072 B 常量块。离线无法判断是源端未存 fill chunk 还是下载中断；设计稿“3071 个文件”计数正确，但 `3071 ≠ 3072`，且无扩展专属 manifest、NPY 或日志可证明完整性 |

**处置**：E3-5 与 T4 扩展裁剪压力条件暂缓。补齐 `12-22-0.blosc` 或取得源端无该对象的可核验证据后，以 `poseidon_large.py` 生成扩展裁剪 `manifest.json` 与 `amplitude.npy`，重算并登记 3072 块哈希和 NPY 哈希；通过前只能使用原裁剪（1728/1728，已全核验）作为正式数据。

## 2 其他缺失与冲突

| 编号 | 类型 | 设计稿/清单表述 | 实测结果 | 影响与建议 |
|---|---|---|---|---|
| C-02 | 数值口径冲突 | v0.2 诊断第 5 条：D5 表列约 462 MB“仅相当于一个同规模 float32 字段，双字段类型待核” | NPZ 同时含 `vp` float32 与 `zone_id` uint8；文件 577,166,819 B（550.5 MiB）；461.73 MB 恰为 `vp` 单字段十进制大小 | **已解决**：按双字段登记，禁止把 `zone_id` 当连续量插值。修订表格时把 462 MB 明确标为单字段口径。 |
| C-03 | 存储形态未写清 | v0.2 §4.1 称 D6 为“GeoTOP，256×2048×2048 大块，多属性地质类别块体”，v0.1 目标显存 8–16 GiB | 正式大块是 316,033,088 B 的压缩 NetCDF4（三 int16 字段 + fill），加载时解码；`datasets/processed/geotop/` 下只有 128×160×160（4,137,772 B）小样 NPZ | 不能用 NetCDF 文件大小推算驻留显存；M_resident/M_work/M_peak 必须实测。文档需注明“原始 NetCDF + 加载期解码”，小样 NPZ 仅作先导。 |
| C-04 | 清单路径与版本 | v0.1 §3.3 与旧 README 指向 `/nvme_data/wukaihang/multi-gpu-geological-rendering/manifests/datasets.tsv` | 该路径**不存在**；实际在 `/nvme_data/.../formal-worktree-20261116/manifests/datasets.tsv`（8 条、2026-11-07）和 `/home/.../projects/multi-gpu-geological-rendering/manifests/datasets.tsv`（9 条、2026-12-14） | 以 9 条清单为基准；8 条清单缺 Parihaka、Poseidon、SFCVM，仅作历史记录。文档更正清单路径。 |
| C-05 | 数据集编号歧义 | v0.1/v0.2 的“D1 F3 配对体”未明确是 AdaSemSeg F3 还是 F3 Demo C-tier | 旧清单中 F3 相关有 6 类资产：AdaSemSeg F3（255×512×401）、F3 masks（128×256×128 / 256×512×512）、F3 Demo 全振幅（462×951×651）、small/medium 与 LOD v2、对齐层位网格 | D1 应明确映射到 `f3-adasemseg-facies-z255-y512-x401-v1.npz`；F3 Demo C-tier 另列先导资产，不混用标签与振幅。 |
| C-06 | 分块数量口径 | 旧清单称 Poseidon near “1,728 块与最终 NPY 逐值核对通过” | 原裁剪目录现有 3,071 块：1,728 原裁剪键 + 1,343 扩展裁剪外环键 | 1,728 指原裁剪键集，正确；“多余”1,343 块不是损坏，属于扩展裁剪，勿据此判定原裁剪异常。 |
| C-07 | 缺块规则未文档化 | `poseidon_large.py` 无“缺块时如何处理”的显式规则；`_download_one` 对无效块抛错 | 扩展裁剪缺 1 键且无日志；z=0 邻块为常量块，源端 fill chunk 可能性存在 | 需把“预期键全集 = 裁剪范围按 128 上取整的块笛卡尔积；边界块按半开裁剪取子集；缺任一预期键即判定不完整，除非有源元数据证明该对象不存在”写入数据规范（ENG-003）。 |
| C-08 | 许可表述不一致 | v0.1 D7 标 CC BY 4.0；旧清单同；但 SFCVM/GeoTOP 许可各异 | D5=CC0-1.0；D6=NetCDF terms_of_use（个人非商业研究、禁止再分发原始）；F3 Demo=CC BY-SA 3.0；AdaSemSeg 处理版=CC BY 4.0 | 论文与公开清单分别标注“原始数据许可”与“处理版许可”，不得统一写 CC BY 4.0。 |

## 3 本次审计未发现的问题

- D1–D6 全部冻结产物的 SHA-256 重算与清单一致（8/8 OK）；D7 原裁剪 1,728 块哈希/大小/解码与 NPY 哈希全部一致。
- D3 裁剪体与 D4 完整体逐元素一致，来源归档哈希相同，可无失真互相推导。
- D5 双字段、D6 存储形态、D7 两种裁剪均已分别登记；当前仓库的 GPU 占位脚本可从旧项目直接复用（哈希相同），Poseidon 扩展脚本仅为裁剪常量不同的同源代码。
- 未发现原文件被迁移、删除、覆盖或改写；本次写入仅 `docs/audit/`、`manifests/audit/` 三份交付物。
