# DELEGATE-ENG-003 数据完整性复核（初核与 A4 快照）

> 只读 `manifests/audit/dataset_audit.tsv` 与 `configs/scenes/scenes.json`，键集按初核与 [A4 后续记录](../literature/primary/dataset_checks.md)合成，未实时盘点。
> 本报告可由 `python3 -B -m scripts.data.check_integrity` 复现。

## 复核结果

| 检查项 | 结果 |
|---|---|
| 审计资产 ID 与目录逐行一致 | PASS |
| 审计 hash_status=OK 行数 | 9 / 11 |
| 审计 TSV 记录 D7 缺失键 12-22-0.blosc | 是 |
| D5 vp 连续 / zone_id 类别（36 类，不插值） | continuous / categorical |
| D6 正式体轴序/间距 | xyz；spacing_m_xyz=(100,100,0.5); spacing_m_zyx=(0.5,100,100); EPSG 7415; fill: strat=0, lithok=-127, onz_lk=-127; valid_cells=235066366 |
| D6 三字段 fill 与掩码 | strat=0, lithok=-127, onz_lk=-127；有效单元 235066366 |
| D6 坐标 x/y/z 非体字段、小样/预览未准入 | PASS |
| T1/T2/T3/T4 绑定 | D5 / D4 / D6 / D7-original |
| T5 合法实例 | S-D4-A1-T5-L2（D4 + L2） |
| 场景可绑定/性能标定状态 | 全部 bound；全部 uncalibrated（独立状态） |
| D7 原裁剪预期键 | 1728 键 |
| D7 原裁剪按自身键集核验 | PASS（缺失 0，忽略外环 1344 块） |
| 初核合成负例 | 3071/3072，缺 12-22-0 |
| A4 记录重建 | 预期 3072 键，记录 3072 键 |
| D7 扩展裁剪整体验证 | FAIL_CLOSED |
| D7 缺失键 | 无 |
| 按相邻块推填 | 禁止，未提供该路径 |
| 场景配置解析 | PASS（6 条） |

## D7 扩展 fail-closed 理由

- 扩展裁剪无专属 manifest.json / amplitude.npy / 日志，无法端到端哈希校验

## 阻断与口径

- D7 扩展键齐，仍无专属 manifest/NPY/日志，不得进入 E3-5、T4 扩展压力条件或任何正式场景。
- 仅 D7 原裁剪（1728/1728）可用；共享目录中的 1344 个外环块不参与原裁剪判定。
- 类别字段合法只保证不产生新类别/不按连续量插值，不等同于稀有薄层已经保真；少数类别保留率须在正式口径下单独计算。
- 补回键仍待独立解码，扩展须另行授权后生成专属 manifest.json 与 amplitude.npy 并复算哈希，方可重审。
