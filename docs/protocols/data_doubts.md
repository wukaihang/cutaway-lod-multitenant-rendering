# DELEGATE-ENG-003 疑点清单（docs/protocols/data_doubts.md）

> 依据 `docs/audit/*.md`、`manifests/audit/dataset_audit.tsv`。本任务不联网、不读密钥、不改原始数据。

| 编号 | 疑点 | 审计事实 | 本任务处置 | 后续需谁确认 |
|---|---|---|---|---|
| Q1 | D7 旧缺块 | A4 记录精确键已取回，3072/3072 | 不重复下载、猜填或替换，补回块仍待独立解码 | 成品流程另行验收 |
| Q2 | D7 扩展无专属 manifest/NPY/日志 | `source_chunks` 仅符号链接指向原裁剪；初检 1343 外环块无逐块哈希，补回单块已有 SHA-256 | 不登记可用字段、不绑定场景；准入标记 False；D7 扩展缺块或缺成品均不得进入正式场景 | 扩展键已齐，另行授权后生成专属成品并复算哈希 |
| Q3 | D6 正式 vs 小样/预览口径 | 正式为 316,033,088 B 压缩 NetCDF4；预览 31,536,977 B；小样 NPZ 仅 4,137,772 B | 目录条目分离，`D6-preview`/`D6-pilot-npz` 未准入；正式体轴序 `xyz`→加载转 `zyx`、间距 100/100/0.5 m、fill=0/-127/-127 显式登记；坐标 x/y/z 不作体字段 | ENG-006 实测 M_resident/M_work/M_peak |
| Q4 | D5 约 462 MB 口径 | 461.73 MB 为 `vp` 单 float32 字段；全文件 577.16 MB / 550.5 MiB | 明确为单字段口径；`vp` 连续、`zone_id` 保持类别合法 | 论文/清单分别标注单字段与文件大小 |
| Q5 | 类别字段插值风险 | `zone_id` uint8 36 类；D6 三 int16 类别字段 | 强制 `interpolation_allowed=False`，代理用众数，`verify_proxy` 拒绝新类别并核对 fill 不参与有效聚合 | ENG-005 结构保真评价 |
| Q6 | T2/T5 绑定与性能标定 | 顶层设计 §4.3 明确 T2=D4、T5=多对象/多视图（至少 D4+L2）；性能仍待 E4-1 | 绑定已固定并写入 `scenes.py`/`scenes.json`/schema；`binding_status=bound` 与 `calibration_status=uncalibrated` 分列，不把绑定当作已标定 | ENG-006/007 完成 E4-1 标定后再填实测状态 |
| Q7 | A1–A3/L0–L2 参数未冻结 | 顶层设计只给编号，无相机矩阵/面板集合 | 只定义语义与待冻结字段表，不写入相机数值 | ENG-005 先导后冻结 |
| Q8 | 许可表述不统一 | D5=CC0-1.0；D6=NetCDF terms_of_use；D7=AWS CC BY 4.0 | 目录逐条登记，不统一写 CC BY 4.0 | 论文与公开清单分别标注原始/处理版许可 |
| Q9 | D5/D6 类别集合未逐值冻结 | D5 `zone_id` 仅确认 36 类计数；D6 三字段仅确认 fill 与有效单元 235,066,366 | 标记 `categories_unverified=True`，不臆造类别枚举；代理只做众数，不插值 | 读取正式数据后冻结类别集合与少数类别口径 |
| Q10 | 类别合法是否等于稀有薄层保真 | 众数降采样可能丢失稀有类别；`category_report` 仅计数 | 文档与自检显式区分：类别合法只保证不产生新类别/不插值，稀有薄层保留率须单独评估，不写入保真结论 | ENG-005 按任务定义计算少数类别保留率 |
| Q11 | D7 原裁剪与共享外环块混淆风险 | A4 共享目录 3072 块 = 原裁剪 1728 + 外环 1344 | 新增 `validate_d7_original()` 按自身 1728 键集判定，外环块仅记 `ignored_extra`，不改变原裁剪 PASS/覆盖判定 | 审计与后续 D7 复核复用该函数 |
