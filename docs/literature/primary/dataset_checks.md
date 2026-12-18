# 来源争议专项核验：D7 缺块与 D4 Zenodo DOI

> 核验日期：2026-12-17。范围：只读复核 `docs/audit/missing_and_conflict_report.md`、`scripts/poseidon_large.py`、`docs/literature/conflicts.md`、本地清单，以及公开源元数据与官方 DOI 记录。
> 本记录包含两个阶段。初核仅查本地清单与公开元数据。后续按交付记录另行授权取回一个对象，写入共享分块目录。详见下方 SHA-256 和键集差异。未转换扩展体，未变更原裁剪成品或准入状态。
> 文档与机读记录见本文件及 [dataset_checks.tsv](../../../manifests/literature/primary/dataset_checks.tsv)。本文的 HEAD 对照与邻块检查发生在补块前。

---

## D7 扩展裁剪缺块 `12-22-0.blosc`

### 事实

1. **当前本地目录与键集**
   - 扩展目录 `/home/wukaihang/geo-data/poseidon/poseidon-near-z1501-y2048-x2048-v1` 顶层只有 `source_chunks` 一个符号链接；`find -L ... -maxdepth 1 -type f` 为空。
   - `source_chunks` 指向 `/nvme_data/wukaihang/multi-gpu-geological-rendering/datasets/processed/poseidon/poseidon-near-z1501-y1536-x1536-v1/source_chunks`；扩展裁剪没有独立分块目录。
   - 历史核验时共享分块目录有 3071 个 `.blosc`，按脚本预期 `x[4,20) × y[8,24) × z[0,12)` 共 3072 键，缺 `(12,22,0)`、无预期外多余键；**经研究负责人指示补下载后**，已按精确远端键取回并原子写入 `source_chunks/12-22-0.blosc`：1072 B、MD5 `40bc8ca855168fdb9f1fb2ebaace092c`、SHA-256 `a9ab9ef860a0047ec37aecc1e2b31d3c15a7bc0195ccd46ba345c784ea5c674d`，与本地 `12-21-0.blosc`、`13-22-0.blosc` 逐字节相同；当前键集 **3072/3072**，无缺失、无多余。
   - 原裁剪 `manifest.json` 有 1728 条 `source_chunks`，不含 `12-22-0.blosc`；原裁剪 `amplitude.npy` 与 manifest 仍为 2026-12-14 产物。
   - 扩展目录无 `manifest.json`、无 `amplitude.npy`、无下载/转换日志、无 `.incomplete`；脚本默认输出根 `/nvme_data/wukaihang/multi-gpu-geological-rendering/datasets/processed/poseidon/poseidon-near-z1501-y2048-x2048-v1` 不存在；**未执行转换，未生成扩展成品**。
   - **下载记录**：`/tmp/poseidon-large.log`（3,545 B，mtime `2026-12-17 17:00:42 +0800`）显示扩展下载以 `total=3072` 启动，进度记录到 `complete=1700` 后在 `scripts/poseidon_large.py:68` 的 `_read_url(url)` 因 `http.client.RemoteDisconnected` 异常终止，未进入转换阶段。共享目录 3,071 个历史文件中，1,343 个 mtime 为 `2026-12-17 15:41:56–17:00:42`（扩展外环新增块），其余 1,728 个为 `2026-12-12/14` 的原裁剪块；外环应有 1,344 键，历史仅缺 `12-22-0.blosc`，现已补齐。
   - 当前无扩展 `manifest.json`、`amplitude.npy` 或 `.incomplete` 成品差异；相对历史审计的变化是 `/tmp/poseidon-large.log` 下载中断记录、源端 HEAD 证据，以及补齐 `12-22-0.blosc` 后本地键集达到 3072/3072。

2. **公开源、对象键、分隔符与维度顺序**
   - `scripts/poseidon_large.py` 给出 `BASE=https://tgs-opendata-poseidon.s3.amazonaws.com/near_stack.mdio`，URL 构造为 `.../seismic/{key[0]}/{key[1]}/{key[2]}`，本地缓存文件名由 `"-".join(map(str,key))+".blosc"` 生成。
   - 公开 `.zmetadata` 只读取得 200，7308 B；`seismic/.zarray` 为：
     `chunks=[128,128,128]`、`dtype="<f4"`、`shape=[3437,5053,1501]`、`zarr_format=2`、`dimension_separator="/"`、`fill_value="NaN"`、`compressor.id="blosc"`（`cname="zstd"`，`clevel=5`）。
   - 因此远端对象键按 x/y/z 块索引顺序和 `/` 分隔构造为 `near_stack.mdio/seismic/12/22/0`，完整 URL 为 `https://tgs-opendata-poseidon.s3.amazonaws.com/near_stack.mdio/seismic/12/22/0`。本地 `12-22-0.blosc` 只是缓存命名，不是远端键。
   - S3 ListBucket 只读查询 `prefix=near_stack.mdio/seismic/12/22/` 返回 200、`KeyCount=12`，键为 `near_stack.mdio/seismic/12/22/0` 至 `/11`，明确同时确认了 `/` 分隔符与 x/y/z 路径顺序。
   - 控制项：`.../seismic/12-22-0` HEAD 为 404；`.../seismic/22/12/0` HEAD 为 200，但 ListBucket `prefix=near_stack.mdio/seismic/22/12/` 证明它是另一对象 `(x=22,y=12,z=0)`，不是目标键的倒序别名。

3. **目标键与已知邻键 HEAD 对照**（均为 `curl -I`，`REDIRECTS:0`；响应中的 `HTTP/1.1 200 Connection established` 为代理隧道建立，不是对象重定向）

| 用途 | 远端对象键 | 状态码 | 重定向 | Content-Length | ETag | Last-Modified | x-amz-version-id |
|---|---|---:|---:|---:|---|---|---|
| 目标缺键 | `near_stack.mdio/seismic/12/22/0` | 200 | 0 | 1072 | `40bc8ca855168fdb9f1fb2ebaace092c` | 2024-12-11T17:06:09Z | 未返回 |
| 邻键 z=1 | `near_stack.mdio/seismic/12/22/1` | 200 | 0 | 5,337,681 | `293c42f3488c67faa209bf7312978799` | 2024-12-11T17:06:09Z | 未返回 |
| 邻键 y=21 | `near_stack.mdio/seismic/12/21/0` | 200 | 0 | 1072 | `40bc8ca855168fdb9f1fb2ebaace092c` | 2024-12-11T17:06:09Z | 未返回 |
| 邻键 x=13 | `near_stack.mdio/seismic/13/22/0` | 200 | 0 | 1072 | `40bc8ca855168fdb9f1fb2ebaace092c` | 2024-12-11T17:06:36Z | 未返回 |
| 连字符控制 | `near_stack.mdio/seismic/12-22-0` | 404 | 0 | — | — | — | — |
| 倒序控制 | `near_stack.mdio/seismic/22/12/0` | 200 | 0 | 112,394 | `0bbeae716ebafd57c1b4635077a8d6a0` | 2024-12-11T17:11:07Z | 未返回 |

   - 本地邻块只读核对：`12-21-0.blosc`、`13-22-0.blosc` 均 1072 B，MD5 均为 `40bc8ca855168fdb9f1fb2ebaace092c`；`12-22-1.blosc` 为 5,337,681 B，MD5 `293c42f3488c67faa209bf7312978799`，与对应 HEAD ETag 一致。初核时本地 `12-22-0.blosc` 尚不存在，后续已取回。
   - 本次没有遇到 403、超时或源端拒绝 HEAD；若后续出现，按规则不得解释为对象缺失。

4. **填充值与稀疏规则依据**
   - 源 `.zmetadata` 明确 `fill_value="NaN"`、`zarr_format=2`、`dimension_separator="/"`。Zarr v2 的稀疏语义允许等价于 `fill_value` 的块不落盘，缺失块读取时按 fill 解释；是否落盘取决于写入策略，不能由本地文件名或邻块推断。
   - 本目标对象 **HEAD=200 且 Content-Length=1072、ETag 与两个同层常量邻块相同**，说明源端在本次核验时显式存储了该对象。结合 `/tmp/poseidon-large.log` 记录的下载中断，本地缺块无需用 fill chunk 省略规则解释。
   - 初核未下载对象体。后续只取回精确键，未用邻块代填。补回块尚无独立解码结果。

### 推断边界

- 可以确定：截至本次核验，远端对象 `near_stack.mdio/seismic/12/22/0` 存在；补下载后本地 3072/3072 键完整，新块 1072 B、MD5/ETag 一致且与本地两个同层邻块逐字节相同；`/tmp/poseidon-large.log` 证明此前扩展下载在 `1700/3072` 时异常中断；扩展裁剪仍无专属 manifest 或 NPY。
- 不能确定：此前异常中断对应的具体请求 URL（traceback 未记录键名）；扩展裁剪转换后的 NPY 内容与哈希（未执行转换）。
- HEAD 成功不证明本地产物完整；3071/3072 对应补块前快照。
- 即使未来某次为 404，也不能据邻块猜填；若出现 403/超时/HEAD 被拒，只能记为“存在性未能判定”，不能记为缺失。
- D7 扩展裁剪继续 `FAIL_CLOSED`，本次不解除限制。

### 待补证据

- 3072 键全集已复核完整；`12-22-0.blosc` 的 SHA-256 已记录，且本环境缺少 `numcodecs`，未在系统 Python 中独立解码，但字节与既有可解码邻块完全相同。
- 只有在授权转换流程完成后，才可有扩展专属 `manifest.json`、`amplitude.npy` 与成品哈希；本次未产生。

### 下一个最小动作

由研究负责人决定是否授权运行 `scripts/poseidon_large.py` 对扩展裁剪执行转换并生成扩展专属 `manifest.json`、`amplitude.npy` 与哈希；在扩展成品生成并复核前，D7 扩展仍保持 `FAIL_CLOSED`，不进入 E3-5 或 T4 压力条件。

---

## D4 Zenodo 21764041 / 21764042

### 事实

1. **版本 DOI 与概念 DOI**
   - Zenodo 官方 API：`HEAD https://zenodo.org/api/records/21764041` 返回 `302 FOUND`，`Location: /api/records/21764042`；`GET` 跟随 1 次重定向后返回 200、5,693 B 的 21764042 记录正文。官方解析关系已由重定向与 DataCite 双向关系交叉确认。
   - Zenodo 官方记录 21764042：`id=21764042`，`doi=10.5281/zenodo.21764042`，`conceptdoi=10.5281/zenodo.21764041`，`conceptrecid=21764041`，题名 `AdaSemSeg: Processed Seismic Facies Datasets (F3, Parihaka, Penobscot)`，`publication_date=2026-08-02`，许可 `cc-by-4.0`；`metadata.version` 为空，`links.latest_html=https://zenodo.org/records/21764042/latest`。
   - DataCite `10.5281/zenodo.21764041`：`state=findable`，`version=null`，`publicationYear=2026`，`dates=[2026-08-02 Issued]`，`relatedIdentifiers=[HasVersion -> 10.5281/zenodo.21764042]`。
   - DataCite `10.5281/zenodo.21764042`：`state=findable`，`version=null`，`publicationYear=2026`，`dates=[2026-08-02 Issued]`，`relatedIdentifiers=[IsVersionOf -> 10.5281/zenodo.21764041]`。
   - 因此：**概念 DOI = `10.5281/zenodo.21764041`；版本 DOI = `10.5281/zenodo.21764042`**。旧检索未命中不能推出题录错误；本次官方记录与 DataCite 均显示 21764042 是有效且可解析的版本 DOI。

2. **关联记录**
   - 机器可读关联为 DataCite 的 `HasVersion`/`IsVersionOf` 互指；Zenodo 记录级 `related_identifiers` 为空。
   - Zenodo 21764041 的官方 API 302 重定向到 21764042，构成另一条官方关联证据。
   - 本任务未据文献描述中的其他编号（如 21762769）改写这两个 DOI 的关系。

3. **文件名、大小与校验和对应**
   - Zenodo 官方文件清单来自版本记录 21764042；官方 API 给出的 `checksum` 字段是 MD5，不是 SHA-256。原始归档清单 `/home/wukaihang/projects/multi-gpu-geological-rendering/manifests/datasets.tsv` 同时记录 MD5 与 SHA-256。

| Zenodo 文件 | 官方大小 (B) | 官方 MD5 | 本地清单 MD5 | 本地清单记录 SHA-256 | 本地文件大小 (B) | 对应 |
|---|---:|---|---|---|---:|---|
| `F3_data.zip` | 1,050,309,306 | `c6965cd27f9dc829c5afefbd06c891f3` | 同左 | `8bf410a5376d3a49bf4b05d6fd03cc5f463a8e2f7964c843a4b73ba8bc059a0e` | 1,050,309,306 | 旧清单第 1 项（D1 的 F3 源） |
| `Parihaka_data.zip` | 449,881,742 | `10182656d7d1e5400cb20c3d99cf78f2` | 同左 | `6928a0aed076a8289475274914f685502e0c0e50fc8356076441e7440fee5e7c` | 449,881,742 | 旧清单第 3、4 项（D3 裁剪与 D4 全体） |
| `Penobscot_data.zip` | 1,053,651,480 | `351b85fe82f28e1bae24d39ca5fafdae` | 同左 | `4b81b2335f615c26e4a765df7960f70f75b2d143486ce756100ac88a28924ebc` | 1,053,651,480 | 旧清单第 2 项（D2） |

   - 本地归档目录为 `.../datasets/raw/adasemseg-21764042-v1/`，三个文件名与大小均与 Zenodo 官方版本记录一致；MD5 与原始归档清单一致。
   - D4 对应 `Parihaka_data.zip` 的 full train pair；D3 是同一归档的严格子体。D1、D2 是同一 Zenodo 版本中的另两个测区，不能与 D4 混用标签或空间范围。

### 推断边界

- 可确认：两个 DOI 都有效且角色不同；21764042 不是“末位错位造成的无效 DOI”。`docs/literature/conflicts.md` 的 X-01 应被理解为“概念 DOI 与版本 DOI 未区分 + 当轮检索未命中”，而不是已证实的题录错误。本次不修改该文件。
- Zenodo 与 DataCite 的 `version` 字段均为空；不据此自行编造 `v1` 等显式版本标签。
- 官方 API 本次只提供 MD5；本地清单中的 SHA-256 未在本次通过 Zenodo/DataCite 公开元数据独立核对。文件名、大小、MD5 可以建立对应关系，但不等同于重新计算本地 SHA-256。
- 未重新下载任何归档，未声明本地文件自原审计以来逐字节未变；冻结产物的结论沿用既有本地审计。

### 待补证据

- 若需公开 SHA-256 级溯源：Zenodo 文件级 SHA-256 或等价官方校验清单；否则只能以官方 MD5 + 大小 + 本地记录 SHA-256 分层登记。
- 若需概念记录正文元数据而非 302 解析：Zenodo OAI-PMH 导出或官方记录页正文；本次已有官方 302 与 DataCite 双向关系，足以判定 DOI 角色。
- 原始归档 SHA-256 的本地重算可在授权只读流程中进行；本次未做。

### 下一个最小动作

X-01 来源关系已在验收时澄清为“21764041 为概念 DOI，21764042 为版本 DOI，两者均有效”，并附 Zenodo API 302 与 DataCite `HasVersion`/`IsVersionOf` 证据；不改 v0.1 备份、不改原清单、不改 DOI。本次仅提交本文件与配套 TSV。

---

## 汇总口径

| 项 | 本次结论 | 是否解除限制/改动资产 |
|---|---|---|
| D7 | 源端目标对象 HEAD=200、1072 B、ETag `40bc8ca855168fdb9f1fb2ebaace092c`；经授权补下载后本地 3072/3072 键完整，扩展仍无专属 `manifest.json`/`amplitude.npy`。 | 已补写 1 个 1072 B 分块；未执行转换、未生成大体数据，保持 `FAIL_CLOSED`。 |
| D4 | 21764041=概念 DOI，21764042=版本 DOI；三个归档文件名、大小、MD5 与本地原始清单对应。 | 否；不改 DOI、不改原清单，仅记录口径修正建议。 |
