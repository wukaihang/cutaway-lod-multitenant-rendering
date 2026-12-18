# DELEGATE-LIT-001 检索日志

> 执行日期：2026-12-17 · 独立完成。
> 工具条件：`WebSearch` 可用；`WebFetch` 与 `Bash` 被权限拒绝（详见 `README.md`、`conflicts.md`）。
> 每条记录：序号、平台、检索式、日期、结果要点、纳排/去重理由。题录来自 v0.1 §8，不把题录当全文。

## 一、已执行检索

| # | 平台/方式 | 检索式 | 日期 | 结果要点 | 纳排与去重 |
|---|---|---|---|---|---|
| S01 | WebSearch(lite) | `Bruder Frey Ertl Prediction-based load balancing resolution tuning interactive volume raycasting 2017 Visual Informatics DOI` | 2026-12-17 | 命中 R13：Visual Informatics 1(2):106-117，DOI 10.1016/j.visinf.2017.09.001； Stuttgart 大学 BibTeX 页给出完整卷期页；浙大期刊页给出中文摘要；freysn.github.io 给出公开 PDF 入口 | 采纳 Stuttgart BibTeX + 浙大期刊页 + AMiner 三源交叉；去重后合并为同一篇；DOI 三源一致 |
| S02 | WebSearch(lite) | `FluidRender Synchronization-aware cooperative scheduling cloud rendering services Journal of Network and Computer Applications 2026 DOI 10.1016/j.jnca.2026.104607` | 2026-12-17 | 未直接命中论文页；返回百度/搜狗百科等噪声 | 排除非学术噪声；记检索缺口，改用 DOI 精确检索（S03） |
| S03 | WebSearch(lite) | `"10.1016/j.jnca.2026.104607" FluidRender` | 2026-12-17 | Scilit 期刊页（Elsevier 元数据）确认 R3：题名、Yaru Zhao/Xueyao Zhang/Shoulu Hou/Yi Yue/Yakun Huang、JNCA 卷 257、文章号 104607、DOI、出版日 2026-11-10 | 采纳 Scilit（聚合 Crossref/Elsevier）；排除 ResearchSquare 流体渲染噪声（不同主题）；DOI 唯一，无需去重 |
| S04 | WebSearch(lite) | `"10.1109/TPDS.2022.3172121" QoS-Aware Scheduling Remote Rendering Interactive Multimedia Edge Computing Xie` | 2026-12-17 | 命中 R1：IEEE CSDL store 给出完整题名/作者/摘要；NSTL、AMiner、OpenAIRE、Google Scholar 交叉确认 TPDS 33(12):3816-3832, 2022 | 采纳 IEEE CSDL 摘要为方法事实主源；多源卷页一致；去重合并 |
| S05 | WebSearch(lite) | `"10.1109/TSC.2025.3570847" fair efficient resource allocation cloud rendering jobs Li Pan Liu Meng` | 2026-12-17 | 命中 R2：OpenAIRE/DBLP/ORCID/OpenAlex 确认题名、Xiulin Li/Li Pan/Shijun Liu/Xiangxu Meng、TSC 18(4):1869-1880, 2025；摘要 N/A，closed access | 采纳多源元数据；因无摘要，方法事实记“未读到”，不采纳 v0.1 的机制描述 |
| S06 | WebSearch(lite) | `Zenodo 10.5281/zenodo.21764042 AdaSemSeg processed seismic facies datasets F3 Parihaka Penobscot license CC BY 4.0` | 2026-12-17 | 未命中该 DOI 的 Zenodo 记录页；命中 Zenodo 18988526（三数据集汇编）与 Penobscot 1324463 等其他记录 | 排除非同一 DOI 的记录；D4 DOI 登记页登记检索缺口，不据相邻记录替代核验 |
| S07 | WebSearch(lite) | `USGS San Francisco Bay Region 3D Seismic Velocity Model SFCVM v21.1 DOI 10.5066/P9TRDCHE CC0` | 2026-12-17 | 未命中 DOI 10.5066/P9TRDCHE 登记页；命中 SFCVM 相关论文报道 | 排除非 DOI 登记页；D5 DOI 与许可原文位置登记检索缺口 |
| S08 | WebSearch(lite) | `tgs-opendata-poseidon near_stack.mdio zarr seismic 3437 5053 1501 chunk 128 CC BY 4.0 AWS open data registry` | 2026-12-17 | 命中 D7 源端元信息：AWS registry（TGS 管理、CC BY 4.0、S3 bucket、us-west-2、约 2900 km²、GDA94/MGA51）；TGS MDIO v1 公开 PDF（seismic float32、3437×5053×1501、128³ 分块、createdOn 2024-12-11） | 采纳 AWS registry 与 TGS 官方 PDF；与脚本常量逐项一致；去重合并 |
| S09 | WebSearch(lite) | `"near_stack.mdio/seismic/12/22/0" OR "tgs-opendata-poseidon" "12-22-0.blosc"` | 2026-12-17 | 仅返回数据集级页面（registry/marketplace/catalog），未返回任一 S3 单对象；未确认 `12/22/0` 存在性 | 公开索引不逐对象列 S3；排除 HuggingFace Poseidon 地震事件数据集（同名不同物）；登记 D7 存在性受阻 |
| S10 | WebSearch(lite) | `Zarr sparse chunks fill_value write_empty_chunks 官方规范 2.11` | 2026-12-17 | 命中 Zarr 官方文档：稀疏格式、fill_value 分块可不存、2.11 起 write_empty_chunks 默认 False | 采纳 zarr.dev / readthedocs 官方文档为稀疏规则主源；作为 D7 判定框架，不替代源端 HEAD |
| S11 | WebSearch(lite) | `MUCVR Edge Computing Enabled High-Quality Multi-User Collaboration Interactive MVR IEEE TPDS 2025 Li DOI 10.1109/TPDS.2025.3595801` | 2026-12-17 | 命中 R5：IEEE CSDL 详情页含完整摘要；TPDS 36(10):2058-2072；作者 Weimin Li 等 7 人 | 采纳 IEEE CSDL 摘要为方法事实主源；校方新闻稿与 IMUT 馆藏交叉确认卷页；去重合并 |
| S12 | WebSearch(lite) | `ENTIRE Learning-based Volume Rendering Time Prediction arXiv 2501.12119 Yin` | 2026-12-17 | 命中 R14：arXiv 元数据（作者 Zikai Yin、Hamid Gadirov、Jiri Kosinka、Steffen Frey，2025-01-21）；DeepPaper/专知/魔搭解读含摘要级方法 | 采纳 arXiv 元数据 + 多解读交叉；解读非原文，标 B；去重合并 |
| S13 | WebSearch(lite) | `AdaSemSeg DOI 10.1109/TGRS.2025.3595010 Zenodo processed seismic facies` | 2026-12-17 | 命中 R30 与 D4：Zenodo record 21764041（数据集，2026-08-02）、21762769（权重）、X-MOL/BIP/OpenAIRE 确认 TGRS 2025 DOI | **发现题录冲突**：实际数据 DOI 为 21764041，v0.1 记 21764042；登记 X-01。去重按 Zenodo record 号 |
| S14 | WebSearch(lite) | `"10.5281/zenodo.21764042" Zenodo record` | 2026-12-17 | 精确检索 21764042 未命中 AdaSemSeg 数据集，返回无关 Zenodo 记录 | 确认 X-01 冲突（疑似末位错位）；不据相邻记录替代核验 |
| S15 | WebSearch(lite) | `progressive remote volume rendering client proxy server refinement interactive visualization multi-resolution 2023 2024` | 2026-12-17 | 命中额外反例：小波网络多分辨率体绘制（2004）、渐进式非结构网格体绘制（2006，PubMed 17080866）、Gradient Octrees（2014，DOI 10.1109/CADGraphics.2013.47）、VDI 远程体绘制（arXiv:2206.08660）、渲染器-Web 服务器耦合（2017） | 采纳作 C3-1/C3-3 反例；与 R1–R32 去重后作为“额外检索反例”单列，不混入编号 |
| S16 | WebSearch(lite) | `GPU scheduling cache locality future reuse eviction cost multi-tenant rendering placement 2023 2024 2025` | 2026-12-17 | 命中跨域相近反例：SGLang 缓存感知负载均衡/Eviction、Chameleon（popularity-aware cache）、SAGA（arXiv:2605.00528，TTL/预取/AFS 截止期公平/迁移开销阈值）、Justitia/VTC（OSDI 2024 公平） | 采纳为 C4-2/C4-3 跨域反例；明确标注 LLM/KV 域与渲染域的粒度差异，不直接等同 |

## 二、检索受阻逐项登记

| 受阻项 | 需要的操作 | 受阻原因 | 影响 | 处置 |
|---|---|---|---|---|
| 直取 DOI 注册元数据（CrossRef/DataCite API） | WebFetch `api.crossref.org/works/{doi}` | WebFetch 权限拒绝 | 无法直查 DOI 注册原文；R4–R32、D4–D6 多数 DOI 未能独立确认 | 改用 WebSearch 的索引元数据；逐条标 verify_status，登记缺口 |
| 读公开出版社正文与公开 PDF | WebFetch 出版社页 / PDF | WebFetch 权限拒绝 | R13 公开 PDF、R1/R3 正文无法逐页定位；章节/页码/公式/图表定位只能取公开索引摘要 | 方法事实只写已读到的摘要级内容；标 B/C；不编造页码与性能数字 |
| 对 S3 对象做 HEAD 判断 `12-22-0.blosc` 存在性 | Bash/HTTP HEAD 或 WebFetch 对象 URL | Bash 与 WebFetch 均权限拒绝 | D7 源端存在性与稀疏规则无法取得原始证据 | 仅据脚本公开源与本地只读审计作有限核验；登记为阻断，见 `data_sources.md`、`conflicts.md` |
| 读取本地 `docs/audit/` 之外的原始数据目录 | Bash `find`/`ls` | Bash 权限拒绝 | 不能用命令行直接读 D7 分块目录与 `.zmetadata` | 采用已存在的 ENG-001 只读审计记录作为本地证据来源；未下载任何块 |

## 三、去重依据

- 同一 DOI 在不同聚合平台（OpenAIRE/DBLP/AMiner/OpenAlex/Scilit/NSTL/Google Scholar）重复出现时，以 DOI 为唯一键合并，取最权威源（出版社页 > 国家图书馆/DBLP > 聚合站）为方法事实主源。
- R13 的“扩展版 PDF（freysn.github.io）”与正式版视为同一工作的版本关系，不重复计数。
- D3（Parihaka 裁剪）与 D4（Parihaka 全体）来源关联：本任务只核 D4，D3 不在本次范围。
