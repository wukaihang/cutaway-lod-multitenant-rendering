# 文献与数据证据索引

<a id="baseline"></a>

## P0　第三、四章近期对比方法

[A5 · LIT-BASELINE-001](../CodeAgent任务提示词.md#a5) 四项材料已交付，2026-12-17 已补检。新增 11 条记录，其中 10 条具有可定位的方法全文。原 11 条 C 级候选补齐 CH3-07，余下 10 条与新增 CH4-18 仍缺单篇方法全文。详见[证据与适配边界](baseline_reproducibility.md#followup)。适配范围已审定，正式实现与版本仍待 P4 冻结。

| A5 交付路径 | 验收用途 |
|---|---|
| [第三章候选与补检](baseline_ch3_candidates.md#followup) | [第三章](../第三章实验设计.md)渐进体绘制、混合渲染与自适应交付的检索、筛选和实验映射 |
| [第四章候选与补检](baseline_ch4_candidates.md#followup) | [第四章](../第四章实验设计.md)驻留放置、云渲染调度与公平方法的检索、筛选和实验映射 |
| [复现审阅](baseline_reproducibility.md#followup) | 各算法的原文定位、核心步骤、最小适配、可比条件和阻断 |
| [机读表](../../manifests/literature/baseline_candidates.tsv) | 按章节、文献键、算法键关联三份报告，能复核去重、版本、证据等级与纳排理由 |

### 选型字段

[机读表](../../manifests/literature/baseline_candidates.tsv)保留前 35 列和首轮 `selection_status`。末尾三列为本次研究审阅，`review_status` 表示入选范围，`review_role` 说明使用边界，`review_experiments` 给出本轮映射。历史 `experiment_ids` 是初筛可关联实验。`adaptation_candidate` 每章四项，均未完成正式复现。其余为 `classic` 经典补充、`prediction_only` 预测备选、`background` 背景、`pending_fulltext` 待单篇全文和 `excluded` 排除项。NA 表示未在本轮指定适配实验。

### 可复用的专项记录

- [A3 补证任务](../CodeAgent任务提示词.md#a3)已有[五篇原文记录](primary/methods.md)及[逐项表](../../manifests/literature/primary/methods.tsv)。R3、R2 缺全文。R14 仅见预印本，研究审阅按 B 级使用。R13、R1 作为经典补充，已有记录不重复检索。
- A4 已有[D7、D4 来源记录](primary/dataset_checks.md)及[逐项表](../../manifests/literature/primary/dataset_checks.tsv)，已采信 D4 版本关系和 D7 补块后键集，扩展成品待验。A5 不承担数据下载或资产处置。

## DELEGATE-LIT-001 文献与数据证据包（历史首版）

> 研究验收提示（2026-12-17）：本包为历史首版，原始逐条记录保留。下文部分 B 级标记仅依据摘要、检索片段或二手解读，与主方案的全文要求不符，审阅时不按 B 级采信。以 [研究综合与证据审阅](../研究综合与证据审阅.md) 的结论和边界为准，不依据本包确认新颖性或直接更改数据 DOI。

> 任务编号：DELEGATE-LIT-001 · 执行日期：2026-12-17 · 独立完成，未派子代理。
> 允许写入范围：`docs/literature/`、`manifests/literature/`。未修改顶层设计、审计文件、v0.1 备份；未运行实验、未操作 GPU、未下载任何原始数据块、未读取密钥。
> 外部检索仅限论文与公开数据源元信息，未上传任何内部文件。本文件为索引，具体证据见各分表。

### 首版交付物清单

| 文件 | 内容 |
|---|---|
| `manifests/literature/literature_main.tsv` | 可机读主表：R1–R32、D4–D7 逐条核验状态、题录与证据等级 |
| `docs/literature/evidence_cards.md` | 原文证据卡：逐条记录题录、方法事实、原文定位、重合/差异/反例、访问限制 |
| `docs/literature/innovation_matrix.md` | 创新点比较矩阵：六项机制 C3-1/2/3、C4-1/2/3 与最近方法、反例、差异 |
| `docs/literature/conflicts.md` | 冲突记录：题录错误、主张冲突、检索缺口、检索受阻逐项登记 |
| `docs/literature/data_sources.md` | 数据来源核验表：D4、D5、D6、D7 发布方、版本、许可、字段、哈希与 D7 分块核实 |
| `docs/literature/search_log.md` | 检索日志：平台、检索式、日期、纳排理由、去重依据、受阻项 |

## 证据等级口径（沿用任务书 §返回字段 6）

- **A**：正式原文与元数据均核验且方法可定位（含章节/页码/公式/图表）。
- **B**：完整公开稿与元数据可核验，已实际阅读相关方法并能定位，但存在版本风险。摘要与片段不满足该等级。
- **C**：仅有摘要或元数据，方法事实不可定位到原文细节。
- **D**：信息冲突、无法确认或未找到可靠来源。

## 本次工具条件与总体限制（重要）

- 仅 `WebSearch`（联网检索摘要/元数据/索引片段）可用。
- `WebFetch`（直取 DOI 注册 API、出版社页面、公开 PDF、S3 对象）被权限拒绝；`Bash`（HEAD/HTTP 请求、目录读取）被权限拒绝。
- 因此：凡需“逐页读公开 PDF/出版社正文”“DOI 注册元数据 API 直查”“对 S3 对象做 HEAD 判断存在性”的项目，均**无法在本次完成**，按任务书“检索受阻逐项登记”写入 `conflicts.md` 与 `search_log.md`，相关方法事实只按已读到的公开摘要/索引片段记录，标为 B 或 C，绝不把题录当全文、不编造页码与性能数字。
- D7 的 `12-22-0.blosc` 源端存在性与稀疏规则只能依据脚本公开源、本地只读审计记录和可检索到的公开注册表元信息作**有限核验**，未能取得源端 HEAD 原始证据者明确标注阻断。

## 数据字典（`literature_main.tsv` 列）

| 列 | 含义 |
|---|---|
| `id` | 内部编号（R1–R32、D4–D7） |
| `category` | 文献 / 数据 |
| `title` | 公开检索到的完整标题 |
| `authors` | 作者（公开元数据） |
| `venue_year` | 发表来源、卷期页、年份 |
| `doi` | 公开登记的 DOI；未核实留空并记冲突 |
| `official_url` | 官方入口（公开） |
| `oa_url` | 公开全文入口；无则记 N/A |
| `pub_status` | 出版状态（正式/预印本/未知） |
| `version_relation` | 预印本与正式版关系 |
| `evidence_level` | A/B/C/D |
| `verify_status` | 已核验/部分核验/未能核验/题录冲突 |
| `method_facts` | 公开摘要或原文可定位的方法事实（限已读内容） |
| `relevance` | 对应机制/研究问题 |
| `key_source` | 本次核验所用公开来源 |
| `access_limit` | 访问限制与受阻说明 |
