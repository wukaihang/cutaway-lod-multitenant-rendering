# 第三章近期 baseline 候选检索与核验（LIT-BASELINE-001）

> 执行日期：2026-12-17 · 任务：LIT-BASELINE-001 · 仅文献检索、原文核验、算法事实提取与复现条件分析。未修改顶层设计及第三、四章设计文档，未编写/复现算法代码，未运行实验、未操作 GPU。最终主表与 baseline 选择由研究综合者裁定。

<a id="followup"></a>

## 补检结果与使用顺序

2026-12-17 补检。首轮为 CH3-01 至 CH3-12，本次新增 CH3-13 至 CH3-17，另复核原来的排除项。文献键与算法键见[逐项表](../../manifests/literature/baseline_candidates.tsv)，跨章适配建议见[复现审阅](baseline_reproducibility.md#followup)。

| 研究问题 | 优先阅读 | 对照边界 |
|---|---|---|
| 端侧是否能靠渐进加载改善交互 | CH3-15 BorgVR、CH3-07 RmdnCache | 前者比较交付架构，后者比较真实分块预取。分别核算初始传输、缓存字节和预取，不能把本地绘制帧时换作首次有效反馈 |
| 交付反馈是否改变决策 | CH3-13 MARC、CH3-17 JitBright | 同视频编码条件下分别比较发送端与接收端。标明队列所在位置 |
| 云—端如何拆分 | CH3-14 REVI、CH3-16 DHR+S | 保留为算法边界证据。角色及表面着色不满足本文的体素主线 |
| 原文仍缺什么 | CH3-09、11、12 | C 级，未核到可读方法全文。不得由此判定机制缺失 |

### 去重计数与优先推荐定位

研究审阅采用下表四项适配候选，见 [CH3 设计](../第三章实验设计.md#ch3-baselines)。正式 PNG 主表和 E3-7 的同口径近期论文仍空缺。下方首轮短名单只作历史记录。

补检后按章去重（不含 CH3-S1–S3 排除记录；同一论文的不同版本不重复计数）：

- 近期正式发表 **12** 篇（CH3-05–09、11–17；CH3-17 为 R6 会议版的期刊扩展，按扩展版计 1 篇）；预印本 **1** 篇（CH3-10）；经典/早期直接补充 **4** 篇（CH3-01–04）；缺方法全文 **3** 篇（CH3-09、11、12）。
- 可复现候选 **4** 项（近期：CH3-15、07、13、17；13/17 分别为视频链路发送端与接收端算法，不是同版重复）；另有首轮经典短名单 4 项（CH3-01–04）与工程参考 1 项（CH3-05），不计入近期候选数量。机读表中未读到方法的排除项以 `algorithm_key=NA` 标记，文献键保留；卡片中的算法名仅为题录/摘要描述，不构成方法键。

| 优先 | 候选（文献键） | 主表/专项 | 最接近的主对照 | 备选理由与未决项 | 实验映射 |
|---|---|---|---|---|---|
| 1 | CH3-15 BorgVR（`10.2312/vmv.20251236`） | 架构专项，须单列交付格式 | B3-2 固定代理与固定精帧交付（同为渐进交付；统一输入、质量、覆盖、启动代价与会话总流量） | A 级正式全文，同为体素光线投射且公开实现入口可追溯；云侧供数据、端侧绘制，不能直接按 PNG 主表口径计时 | E3-2 专项、E3-4、E3-6 |
| 2 | CH3-07 RmdnCache（`10.1109/TVCG.2024.3410091`） | 条件专项（仅真实分块/缺块压力） | B3-2/B3-6 链路的初始传输与输入时延（单列缺失率与输入时延，不替代首次有效反馈） | B 级作者机构完整稿，公式与章节可定位；整卷常驻场景不适用，须独立标定轨迹并保留帧末中止 | E3-4 |
| 3 | CH3-13 MARC（USENIX ATC 2025） | 视频专项发送端，不进 PNG 主表 | 同编码、同画质预算的视频链路发送端基础对照 | A 级正式全文，发送队列反馈直接对应 C3-2；控制动作依赖有损码率，PNG 主链路不能执行同一动作 | E3-4 视频专项 |
| 4 | CH3-17 JitBright（`10.1145/3746283`） | 视频专项接收端，不进 PNG 主表 | 同编码视频链路固定接收端基础播放器（与 CH3-13 分别固定发送端/接收端） | B 级 2026 TOMM 扩展稿；对应接收端等待与关键帧恢复，需验证 Mac 播放器缓冲可控性 | E3-4、E3-6 视频专项 |

端云混合方向（CH3-14、CH3-16）依赖有序动画资产或表面光栅，满足统一体素光线投射与状态约束的近期方法缺失，维持排除主表、仅作背景，构成检索缺口；CH3-06、08、10 因表示域或架构方向不合，同样不入近期候选。以上为候选排序建议，非最终 baseline；各条目的原文定位与保留机制见对应卡片及复现审阅。

### 检索留痕

- 以 `"RmdnCache" pdf Hongfeng` 找到作者机构稿。以 `BorgVR ray-guided volume rendering Krüger` 核对 Eurographics 正式稿。按 MARC、Adaptive Render-Video 和 DHR+S 的正式题名查 USENIX、CVF 与 Springer。
- R6 的 [NOSSDAV 2024 会议版](https://doi.org/10.1145/3651863.3651881)有[作者幻灯](https://greenlv.github.io/files/2024_NOSSDAV_JitBright_slides.pdf)，单篇仍为 C。CH3-17 使用期刊扩展稿，区分两版署名顺序，不重复计数。R8 的正式拼写为 DHR+S。
- 按题名、作者、DOI 和 PDF 组合检索。CH3-09 找到 [DBLP 记录](https://dblp.org/rec/conf/nossdav/WangLCZX26.html)，CH3-11 有 [MobiHoc 正式摘要](https://www.sigmobile.org/mobihoc/2026/program.html)（首作者写作 Shukai Chen），CH3-12 有 [IEEE 入口](https://www.computer.org/csdl/proceedings-article/icvrv/2025/562900a276/2eDrYYacBd6)。检索 ACM、IEEE、作者页和公开稿库未取得这三篇的方法全文。
- 2026-12-17 复核：OpenAlex/Semantic Scholar 标注 CH3-11 为 ACM 混合开放获取（CC-BY），但 ACM 页面自动抓取返回 403，仍未读正文；CH3-09、CH3-12 无公开 OA 副本，维持闭源。三篇仍为 C 级、缺全文计数不变。
- CH3-04 已按正式首页更正 DOI。CH3-S3 由 DOI 与题名检索到 ACM 网页正文，修正第一作者，维持筛除。其浏览器事件到画布色板的测量与单向显示链路不能合并。

### CH3-15｜An Investigation of the Apple Vision Pro for Out-of-Core Ray-Guided Volume Rendering with BorgVR

Camilla Hrycak; Jens Krüger。Eurographics Vision, Modeling, and Visualization（2025）。**A 级**。[题录](https://doi.org/10.2312/vmv.20251236) [原文](https://diglib.eg.org/server/api/core/bitstreams/3adcce20-93d7-4a53-bfe1-f23e00c863f0/content) [实现或归档入口](https://github.com/JensDerKrueger/BorgVR)

- **原文证据**　pp.4–5 §4.1、§5.1–5.4 图2；pp.5–7 §6–7 表1、图3–4。大体数据在客户端按需绘制，目标为交互式渐进加载和显示。输入包括分层体砖、极值、视点、传递函数和纹理图集状态。光线遍历层级并将缺砖 ID 写入 GPU 哈希表，帧后由 CPU 异步请求。经 TCP/IP 与 LZ4 传递体砖并更新本地副本，端侧以 Metal 单遍体绘制。

- **实验与实现**　Vision Pro、visionOS 2.5、注视点渲染；冷启动360°旋转，比较砖尺寸与工作集。CT Hand、Visible Human、Richtmyer–Meshkov。无需训练，原平台为头显。仓库可读，当前有 macOSApp、BORGVRServerCPP、WebGPU，后续功能须与论文版区分。

- **适用范围**　E3-2; E3-4; E3-6（架构专项）。C3-1 端侧渐进反馈与数据传递。同为体素光线投射，但云侧提供数据，端侧完成绘制。Mac 移植需单列设备与显示差异，双卡不参与。

- **复现判断**　保留分层缺砖反馈、异步流送和端侧绘制。完整计入初始数据、预取和缓存字节，统一轨迹与质量。改变原机制的做法包括云端改发 PNG、移除光线引导或忽略预取成本。难度中高。原文帧时无法代表本机端到端时延。优先审阅的近期体绘制专项，须单列交付格式。

### CH3-13｜MARC: Motion-Aware Rate Control for Mobile E-commerce Cloud Rendering

Yuankang Zhao; Furong Yang; Gerui Lv; Qinghua Wu; Yanmei Liu; Jiuhai Zhang; Yutang Peng; Feng Peng; Hongyu Guo; Ying Chen; Zhenyu Li; Gaogang Xie。USENIX ATC, pp.217–232, BibTeX 308438（2025）。**A 级**。[题录](https://www.usenix.org/conference/atc25/presentation/zhao-yuankang) [原文](https://www.usenix.org/system/files/atc25-zhao-yuankang.pdf)

- **原文证据**　pp.222–225 §§3.1–4.2 图8–9、算法1、表1、式1–11；§5 图10–14、表2。移动云渲染的视频码率决策，目标为按运动状态平衡画质与交付时延。输入包括动静标记、速率、平滑 RTT、发送积压。动静分别拟合帧大小，Markov 模型预测状态，按上一帧大小和已发送字节更新积压。预测未来10帧，按运动状态加权时延损失，以 SLSQP 热启动求解，只执行下一帧码率。

- **实验与实现**　Pixel Streaming / WebRTC，比较 WebRTC、Vidaptive、Zoom 等。生产会话轨迹、线上 A/B 与视频画质测试。需离线标定帧大小和状态转移。未核得公开代码与生产轨迹。

- **适用范围**　E3-4（视频专项）。C3-2 已有发送队列反馈与自适应画质控制。需相同有损编码器和字节预算。单卡云侧编码，Mac 端回放输入。

- **复现判断**　重新标定轨迹，保留动静模型、发送积压和滚动优化。改变原机制的做法包括将码率替为 PNG 发送频率或采样步长、将发送队列直接替为 GPU 队列。难度中高。PNG 主链路无法执行同一控制动作。视频链路对照，不能作为同格式 PNG 主表方法。

### CH3-14｜Adaptive Render-Video Streaming for Virtual Environments

Jia-Jie Lim; Matthias S. Treder; Aaron Chadha; Yiannis Andreopoulos。CVPR Workshops, AI4Streaming, pp.5742–5751（2024）。**A 级**。[题录](https://doi.org/10.1109/CVPRW63382.2024.00583) [原文](https://openaccess.thecvf.com/content/CVPR2024W/AI4Streaming/papers/Lim_Adaptive_Render-Video_Streaming_for_Virtual_Environments_CVPRW_2024_paper.pdf)

- **原文证据**　§§4–6 pp.5745–5747 图3–4、式1–4、算法1；§§7–8 图5–6。本地动画资产绘制与云侧视频的动态分工，目标为在客户端绘制预算下节约码率。输入包括过去5帧资产包围盒、姿态、权重、相机和客户端耗时。自编码器压缩动画权重。逐资产随机森林预测未来120帧的平均码率和绘制时长，客户端按实测滑动平均用 AIMD 更新预算。按由近到远的次序选取，首个超限即停，余者经云端视频合成。

- **实验与实现**　Xeon Gold 6226R、RTX A6000、Blender 3.6、低延迟 HEVC。Mixamo、Actorcore、Multiface，三场景26段视频。需自编码器和随机森林训练。未核得公开仓库。

- **适用范围**　E3-2; E3-4（相关工作）。C3-1、C3-2 的预测与分工已有邻近机制。有序动画角色与半透明体砖的混合次序不同。需预置端侧资产并标定 Mac。

- **复现判断**　保留逐资产预测、编码成本判定、按深度选取和本地预算调整。改变原机制的做法包括把角色直接换成体砖、用 PNG 与云侧步长代替资产分工。难度高。原表示与合成前提无法直接迁移。用于讨论决策输入与约束，排除直接主表比较。

### CH3-16｜DHR+S: distributed hybrid rendering with realistic real-time shadows for interactive thin client metaverse and game applications

Yu Wei Tan; Siang Ern Low; Jonas Chow; Javon Teo; Anand Bhojan。The Visual Computer 40:4981–4991（2024）。**A 级**。[题录](https://link.springer.com/article/10.1007/s00371-024-03501-4) [原文](https://d-nb.info/1342822102/34)

- **原文证据**　§3.1–3.3 图1–4、式1–3，§4.1–4.3 图5–9、表1–2。薄客户端的混合渲染，目标为将阴影与环境遮蔽计算分给服务端。输入包括光源、深度、法线、运动矢量。服务端追踪阴影射线并发送可见性掩码和半球未遮挡计数，客户端由计数与采样数之比求衰减，结合本地光栅颜色、重投影和去噪。

- **实验与实现**　模拟延迟及真实5G，记录帧时和包大小。Pink Room、Sun Temple、Lumberyard Bistro。需要本地光栅和远端效果渲染。未核得代码。

- **适用范围**　E3-2（背景）。C3-1 异步分工。光栅效果分工不满足统一体绘制管线。只讨论架构，不增设渲染后端。

- **复现判断**　须保留效果拆分与本地合成。改变原机制的做法包括用体素代理与精帧替换阴影和遮蔽。难度高。依赖表面光栅表示。排除主表，保留为架构参考。

### CH3-17｜Understanding and Taming the Inflated Latency in Mobile Cloud Rendering

Yuankang Zhao; Qinghua Wu; Gerui Lv; Furong Yang; Jiuhai Zhang; Feng Peng; Yanmei Liu; Zhenyu Li; Hongyu Guo; Ying Chen; Gaogang Xie。ACM TOMM 22(3), art.68（2026）。**B 级**。[题录](https://doi.org/10.1145/3746283) [原文](https://greenlv.github.io/files/2025_TOMM_JitBright.pdf)

- **原文证据**　§3 图3、§§5.2–5.3、§6。云渲染客户端抖动缓冲，目标为减少呈现等待和播放扰动。输入包括播放平滑概率和恢复代价。按平滑概率调整接收缓冲，比较等待和请求关键帧两种恢复动作的成本。

- **实验与实现**　WebRTC GCC、1560×720、60 fps。Wi-Fi、4G、5G 及线上会话。需可观测的播放器和视频恢复控制。未核得公开仓库。

- **适用范围**　E3-4; E3-6（视频专项）。C3-2 交付反馈的接收端对照。仅匹配视频模式。Mac 客户端需能控制抖动缓冲和关键帧请求。

- **复现判断**　保留接收端等待决策和恢复动作，分列服务端完成与客户端呈现。改变原机制的做法包括用服务器队列或静态 PNG 收发代替视频缓冲。难度中高。客户端播放器可控性未验证。按扩展版记录，会议版不重复计数。

### CH3-S3｜Towards Interactive Volumetric Video experiences on Lightweight VR Devices through Remote Rendering

Miguel Fernández-Dasí; Antonio Calvo; Ernesto Fontes; Sergi Fernández; Josep Paradells; Mario Montagud Climent。ACM IMX 2026, pp.615-620（2026）。**A 级**。[题录](https://doi.org/10.1145/3788851.3815052) [原文](https://dl.acm.org/doi/10.1145/3788851.3815052)

- **原文证据**　§3.1 图1、§4.1–4.3 图2、§6.1–6.2 图4–5。轻量 VR 的远程体视频呈现，目标为支持头姿交互。输入包括WebXR 头姿与手柄输入。云侧全景、半球或带裕量视场视频，端侧投影。浏览器触发服务端单帧色板，回到客户端画布时检测。

- **实验与实现**　Unity Render Streaming、WebRTC、Three.js。远程体视频会话。头显和浏览器。未核得代码。

- **适用范围**　E3-6（测量参考）。交互到画布闭环计时。测量方法可参考。无头显不能声称复现交互场景。

- **复现判断**　保留姿态裁视、投影和视频传输。改变原机制的做法包括改成体砖或 PNG。难度高。视频表示不同。维持排除；浏览器事件到画布、单向显示链路与服务端完成分开。

---

## 0. 首轮口径、检索与核验条件

- 检索窗口：重点 2024–2026 年；按任务书允许保留更早的直接相关经典工作（本表保留 Bruder 2017、Balanced Sampling 2015、Decoupled Display 2021）。
- 检索/核验来源：Crossref DOI 内容协商（`Accept: application/x-bibtex`）逐条核验 DOI–标题–作者–来源对应关系；Semantic Scholar Graph API 获取题录/公开摘要；PubMed/PMC E-utilities/PMC 全文；arXiv API 与 arXiv PDF；GitHub API 核验仓库存在性；会议/期刊官方页与 WebSearch 辅助定位。所有下载 PDF 仅存放于工作区外临时目录（`/tmp/lit-baseline-001/`），未写入论文正文之外的项目资产。
- 证据等级沿用 `docs/literature/README.md`：**A**=正式原文与元数据均核验且方法可定位；**B**=完整公开稿与元数据可核验，已实际阅读相关方法并定位，但有版本风险；**C**=仅有摘要或元数据，方法不可定位到原文细节；**D**=信息冲突、无法确认或未找到可靠来源。本次分级为**证据状态分级**，不等同于方法优劣。
- 原文版本单列：`正式 PDF`／`公开完整稿（作者接受稿/arXiv/PMC 开放全文）`／`公开摘要`。**不得用“摘要未提及”推断原文没有某机制**；本表所有“未见/未提及”仅指本次证据范围内未知。
- 第 1–9 项记录原文/题录事实；第 10–14 项为基于已读原文与项目设计的**适配分析判断**，不是原文声称。第 15–16 项为与 `docs/第三章实验设计.md`、`docs/第四章实验设计.md`、`docs/literature/innovation_matrix.md` 的映射与重合事实，是否构成创新差异由研究综合者裁定。

## 1. 首轮检索与筛选结论摘要（12 项）

- 高相关候选：**12 篇**（2024–2026 年 8 篇；直接相关的经典补充 4 篇）。
- 可复现短名单候选：**4 篇**（供研究综合者筛选 3–5 篇）：`CH3-01 VDI`、`CH3-02 Bruder 2017`、`CH3-03 Balanced Sampling 2015`、`CH3-04 Decoupled Display 2021`。`CH3-05 DECODE-3DViz` 有公开代码但属本地浏览器分块/LOD（无网络/云精化），列为第二梯队工程参考；`CH3-06 Residency Octree` 为 2024 年代表性近期工作但无公开代码且要求 WebGPU 客户端整体架构；`CH3-07 RmdnCache` 已补到作者全文，适合真实分块预取专项。
- 重要限制：**未检索到**能在本项目“云端体素体绘制 + 端侧代理/交付 + 地质结构约束 + 队列反馈”同框架下直接复现的 2024–2026 年完整端到端论文。多篇 2024–2026 年工作停留在摘要级（本轮未取得正文），已如实标 C 并记录阻断，不据此声称其缺少任何机制。
- 去重说明：`CH3-02 Bruder 2017` 与第四章短名单 `CH4-02` 为同一论文在两章的不同机制视角（Ch3：预测式采样/分辨率调节；Ch4：多 GPU 负载分配），在 manifest 中共享文献键 `10.1016/j.visinf.2017.09.001`。

| 编号 | 论文（年份/来源） | 算法要点 | 版本/证据 | 代码 | 短名单候选 |
|---|---|---|---|---|---|
| CH3-01 | Gupta et al. 2023, PacificVis | VDI 光线投射 + 动态子采样预览 + 异步流式 | 公开完整稿（作者版）/B | scenery（BSD 声明；仓库现标 LGPL-3.0） | 是 |
| CH3-02 | Bruder et al. 2017, Visual Informatics | KRLS 耗时预测 + 采样/分辨率调节 | 公开完整稿（作者稿）/B | 未见公开仓库 | 是 |
| CH3-03 | Frey et al. 2015, SIGGRAPH Asia HPC | 自适应采样与频率压缩联合时延控制 | 公开完整稿（作者版）/B | 未见公开仓库 | 是 |
| CH3-04 | Zellmann 2021, STAG | 服务器光线投射 + 客户端深度样本 LBVH 重投影 | Eurographics 正式全文/A | warpvr（公开） | 是 |
| CH3-05 | AboArab et al. 2025, JIIM | WebGL2 分块流式 + LOD 降采样 + ROI 重渲染 | 公开完整稿（PMC 开放全文）/B | 公开 GitHub | 第二梯队（工程参考） |
| CH3-06 | Herzberger et al. 2024, IEEE TVCG | Residency Octree 混合多分辨率客户端流式渲染 | 公开完整稿（arXiv/PMC 作者稿）/B | 未见公开仓库 | 否 |
| CH3-07 | Sun et al. 2025, IEEE TVCG | RNN+MDN 双空间下一视点预取 | 作者机构完整稿/B | 未见公开仓库 | 初筛否，审阅纳入预取专项 |
| CH3-08 | Yin et al. 2024, ACM MM | 特征网格 + 光线感知特征选择 + LoD/残差过滤流式 | 公开完整稿（作者版）/B | 未见公开仓库 | 否 |
| CH3-09 | Wang et al. 2026, ACM NOSSDAV | 交互触发 reuse/patch/refresh 字节预算更新控制器 | 摘要（S2/ACM）/C | 未见公开仓库 | 否 |
| CH3-10 | Siekkinen et al. 2026, arXiv | 在线构建 3DGS 持久代理 + 空间分块渐进流式 | 预印本完整稿/B | 未见公开仓库 | 否 |
| CH3-11 | Chen et al. 2026, ACM MobiHoc | BDO：本地/云端渲染切换联合优化同步与总时延 | 摘要（S2/ACM）/C | 未见公开仓库 | 否 |
| CH3-12 | Han et al. 2025, ICVRV | 带全局误差控制的自适应采样近似光线投射 | 摘要/索引片段/C | 未见公开仓库 | 否 |

---

## 2. 逐篇候选档案（16 项字段）

### CH3-01｜Efficient Raycasting of Volumetric Depth Images for Remote Visualization of Large Volumes at High Frame Rates

1. **标题、作者、年份、期刊或会议**：Aryaman Gupta, Ulrik Günther, Pietro Incardona, Guido Reina, Steffen Frey, Stefan Gumhold, Ivo F. Sbalzarini. 2023 IEEE 16th Pacific Visualization Symposium (PacificVis), pp. 61–70（DOI 记录正式发表年 2023-04；arXiv:2206.08660 于 2022 年首发）。DOI: `10.1109/PacificVis56936.2023.00014`（Crossref BibTeX 题录已核）。
2. **DOI、官方链接、公开全文链接**：DOI/官方：<https://doi.org/10.1109/PacificVis56936.2023.00014>；公开完整稿：<https://arxiv.org/abs/2206.08660>；另有研究机构副本 <https://research.rug.nl/files/697835662/Efficient_Raycasting_of_Volumetric_Depth_Images_for_Remote_Visualization_of_Large_Volumes_at_High_Frame_Rates.pdf>。
3. **开源代码仓库及可用性**：原文称实现为开源可视化库 scenery 的扩展、仓库 `github.com/scenerygraphics/scenery`，原文称 BSD 许可。本次 GitHub API 核验仓库存在、默认分支 main、2026 年仍更新，但 API 报告许可为 **LGPL-3.0**（与原文表述不一致，登记为许可元数据冲突）；未见 VDI 过程单独的轻量仓库。
4. **具体算法名称**：论文未给单独缩写名；可复现命名为“**VDI raycasting with dynamic subsampling for remote visualization**”。包含：NDC 空间 VDI 超段（supersegment）射线遍历、加速网格空区跳过、图像空间下采样 DI 与射线空间自适应采样 DR、动态 PI 控制器（调节 DI）、异步 VDI 生成/压缩/流式与双缓冲。
5. **研究问题及优化目标**：大型体数据远程可视化中，服务端生成视点相关体深度图像（VDI）成本高且经网络传输；客户端需在视点偏离生成视点 V0 时保持高帧率与可接受质量，同时避免远程 DVR 图像流带来的交互时延。目标是高帧率（HD/Full HD）下的近似高质量远程体绘制，并在帧率不足时以预览子采样换取交互响应。
6. **决策变量与输入信息**：决策变量：VDI 生成参数（每射线超段数 NS、生成视点 V0，重生成触发由新相机位姿/数据变化触发）；预览时图像空间下采样因子 DI、射线空间采样密度 DR；PI 控制器在帧率低于用户最低阈值时透明切换到自适应子采样预览。输入：体数据、传递函数、相机/视点位姿、用户设定目标帧率与 DR、异步到达的最新 VDI、帧时间/帧率反馈。
7. **核心公式、伪代码及原文定位**：原文 §3“Ray-adaptive generation of supersegments”（逐射线 γ 二分搜索的自适应超段生成）；§4.3 加速网格——每网格单元缓存相交超段数；§4.4“Dynamic Subsampling for Preview Rendering”——单元内样点数 = `DR × 射线-单元交段长度 × 单元内超段数 S`，空单元跳过即自适应采样；Eq.(2) 长度基不透明度校正，采样预览中以前一样本距离近似；§5 动态 PI 控制器调节 DI（主文未给 PI 显式公式，补充材料定位；主文给出目标帧率与 DR 由用户设定、帧率不足时启用预览）。未发现独立伪代码框；软件实现见 scenery 仓库。
8. **原文实验环境与数据集**：硬件：NVIDIA GeForce RTX 3090、AMD Ryzen Threadripper 3990X（64 核）、Ubuntu 20.04，Vulkan compute shader；远程实验：服务端 RTX 3090 + 客户端 AMD Radeon RX 5700XT、千兆以太网跨房间、ZeroMQ 异步通信、双缓冲；视频流对照用 NVENC/CUVID。数据集（Table 1）：Engine 256³ uint8；Kingsnake 1024×1024×795 uint8；Rayleigh-Taylor 1024³ uint16；Richtmyer-Meshkov 2048×2048×1920 uint8。评估：多视点/偏离角 HD/Full HD 帧率、与 DVR 的 SSIM、VDI 生成表、与另一光栅化 VDI 方法比较。
9. **是否需要训练或额外硬件**：不需要训练；需要支持 Vulkan compute 的服务端 GPU 与客户端 GPU（原文 2023 证明“跨厂商 GPU”），多 GB 体数据与网络/ZeroMQ；预览动态控制依赖目标帧率设定。
10. **能否适配本项目体素体绘制管线（适配分析）**：概念上高度相关：云端生成 VDI（视点相关代理）、端侧本地绘制代理以绕过网络时延，可映射到 C3-1/C3-2 的“端侧代理＋云端迭代”机制。但原算法假设服务端全量体射线投射生成 VDI 超段并在客户端做透视光栅/射线遍历，跟本项目的服务端分块体素射线投射与端侧 WebGL2 渲染/反馈协议不是同一实现；接入需要定义 VDI 与现有代理/精帧数据格式的等价关系，并非只换参数。
11. **能否适配本地双卡与 Mac 客户端（适配分析）**：服务端单卡即可，双卡可固定一张卡运行，未见多卡调度；Mac 无原生 Vulkan，需经 MoltenVK 或在 Edge/WebGL2/WebGPU 重写客户端 VDI 遍历（原客户端为 Vulkan compute/fragment 路径）。因此 Mac 端适配不是配置项而是重写。
12. **保留原算法所需的最小适配（适配分析）**：保留 VDI 生成（逐射线自适应超段）→异步传输最新 VDI→客户端 VDI 光线遍历→帧率不足时按 DI/DR 自适应子采样预览的主链路；将体数据/传递函数配置对齐本项目体素体；用 WebGL2/WebGPU 实现等价的 NDC 超段求交与采样规则；使用统一 1080p/PNG 交付与 E3-2 链路条件；保持“旧 VDI 预览 + 新 VDI 到达后全质量”回退。
13. **哪些适配会改变原算法本质（适配分析）**：把 VDI 换成屏幕空间代理图/网格代理；把地质类别或结构标签硬编码进 DR 采样；在 PI 控制器中加入云端排队/负载/交付发送队列反馈（原算法无此输入）；将双缓冲最新 VDI 协议改为任务队列或重放；用视频编码流替代 VDI；改变长度基不透明度校正为经验混合。以上任一都会引入原文之外的新机制，不能标成原方法复现。
14. **复现难度及主要阻断（适配分析）**：**中高**。阻断：scenery 为大型 Vulkan 渲染库，抽取 VDI 最小实现成本高；客户端需重写为 Mac 可运行的 WebGL2/WebGPU；许可元数据冲突需确认可用范围；未见独立基准与可脚本化输入输出协议。建议仅在获得足够工程资源时作为主表“远程渐进式体渲染”候选。
15. **可对应实验编号**：E3-2（近期远程渐进式体渲染对照，需同 1080p、同链路/交付口径）；E3-4（视点突变与带宽/RTT 变化下的自适应预览、积压/过量过期/恢复）；E3-6（Mac 端实际呈现代理与受控链路一致性）；E3-1（可测 VDI 生成/初始化成本画像）。
16. **与本文候选机制的重合事实**：`innovation_matrix.md` 已将 VDI 记为 C3-1 的 B 级正文片段证据；本次全文核验确认：服务端生成、客户端本地渲染、异步双缓冲、视点变化重生成、帧率不足时自适应子采样预览，直接重合 **C3-1（端侧代理/渐进交付）** 与 **C3-2 的部分（采样/分辨率自适应质量）**。原文未涉及地质类别/可见结构约束（C3-3）、云端队列反馈、字段/剖切/多视图语义版本联动、多租户公平或驻留调度（C4-2/C4-3）；本表仅确认“原文未报告”，不推断绝对不存在于未公开版本。
- **证据等级与核验限制**：**B**（arXiv v3 完整作者版与正式 DOI 题录已核；已读全文相关章节；正式 IEEE PDF 未逐页获取）。

---

### CH3-02｜Prediction-Based Load Balancing and Resolution Tuning for Interactive Volume Raycasting

1. **标题、作者、年份、期刊或会议**：Valentin Bruder, Steffen Frey, Thomas Ertl. *Visual Informatics*, 2017, 1(2): 106–117。DOI: `10.1016/j.visinf.2017.09.001`（Crossref BibTeX 已核）。
2. **DOI、官方链接、公开全文链接**：官方：<https://doi.org/10.1016/j.visinf.2017.09.001>；公开完整稿（作者稿）：<https://freysn.github.io/papers/bruder_prediction_ext.pdf>。
3. **开源代码仓库及可用性**：原文未给出代码链接；本次未检索到公开仓库。原文说明使用 Dlib 的 KRLS 实现。
4. **具体算法名称**：未命名缩写；可复现称“**prediction-based load balancing and sampling-resolution tuning**”（KRLS 在线半经验性能预测 + 解析帧耗时模型 + 采样分辨率调节 + 多 GPU 负载分配）。
5. **研究问题及优化目标**：交互式体光线投射受传递函数/相机/空区跳过/早终止影响，帧时间波动大；在多 GPU 上负载不均。目标：在线预测下一帧执行时间，在目标帧率下调节采样分辨率（图像空间、射线空间或混合），并把图像分块分配到多个 GPU 以均衡负载。
6. **决策变量与输入信息**：决策变量：每设备采样分辨率参数 D（图像分辨率缩放/射线步长或混合，受每帧最大变化 0.8·D 约束）；GPU 负载分配权重 Λ_i 与 8×8 像素 tile 的 k-d 树划分；目标帧时间 t_target。输入：体数据体素尺寸、代理几何（空区跳过/早终止阈值）、mipmap 提取平均前后深度 d_front/d_back、相机视角/旋转、传递函数、步长 D、实测上一帧/历史耗时、各 GPU 历史样本耗时；KRLS 特征含视角、splat 体素尺寸、射线步长等。
7. **核心公式、伪代码及原文定位**：§5.2 解析模型：`t0 = 7·(d_back − d_front)/D · s`（7 为 RGBA+6 梯度采样系数；s 为单样本预测耗时）；§5.1 KRLS 在线学习（Dlib，每个 GPU 独立模型）；§6.1 Eq.(2) 线性外推+二分调节 D（含 `ΔD ≤ 0.8·D` 阻尼）；§6.2 Eq.(3) `Λ_i = (1−ζ)/n + ζ·(∏_{j=1,j≠i}^n s_j)/(∑_{k=1}^n s_k)`，原文取 ζ=0.5；§6.2 用 k-d 树按 tile 平均深度与 Λ_i 分配到 GPU。
8. **原文实验环境与数据集**：Linux 工作站 Intel Core i7-6700、16 GB RAM；单 GPU 场景 GTX 680（1536 核/4 GB）；多 GPU 场景 Titan X (Pascal)、GTX 980、GTX 960（3 卡）。数据集（Table 1）：Chameleon 1024³ 16-bit、Hoatzin 1024×1024×729 16-bit、Kingfisher 1024×1024×885 16-bit、Field mouse 1024×1024×975 16-bit、Parakeet 1024×1024×340 16-bit、Zeiss 640³ 8-bit、Flower 1024³ 8-bit。实验：30 s 交互序列，目标 30/40 FPS，对比 No adapt、Our adapt、Last frame、Two pass；图像空间/射线空间/混合自适应；比较预测耗时与实测、负载均衡分布。
9. **是否需要训练或额外硬件**：需要在线学习 KRLS（每个数据集/每 GPU 一个模型），无需离线预训练；需要多 GPU 工作站复现负载均衡；无需网络/客户端设备（原文为本地工作站渲染）。
10. **能否适配本项目体素体绘制管线（适配分析）**：可直接映射“预测式体绘制质量调节”：把 D（步长/分辨率）接入本项目云端体素射线投射的质量控制，但原方法仅根据帧耗时目标调节，不涉及端侧代理/精化聚合、请求状态/版本与地质结构；传递函数通过不透明度与代理几何影响估计，不能据此当作 R14 v3 那样的显式输入向量，可映射到我们的体素数据，但需重新训练并按帧率/预算口径标定。
11. **能否适配本地双卡与 Mac 客户端（适配分析）**：双卡：原方法支持 n 卡 tile 级并行（实验中 3 卡），两卡可退化运行；但其前提是数据在各卡可直接访问，未建模冷加载/驱逐/驻留；Mac 客户端不参与（本地渲染），若用于第三章远程对比需外加服务端→Mac 图像/代理流，且原方法不处理网络。与第四章的“任务级非抢占”相比，其 tile 级切分属于帧内并行，粒度不同。
12. **保留原算法所需的最小适配（适配分析）**：保留 KRLS 预测 + 解析式 t0 + Eq.(2) 采样分辨率调节 + Eq.(3) 负载权重与 k-d 树 tile 分配；将 raycasting 后端换成本项目云端体素绘制器，按同分辨率/同传递函数输出；在 Ch3 中作为单卡预测式质量调节对照（必要时保留多卡选项），固定网络与端侧交付协议；采集本项目 D4/D6/D7 的交互序列重训/在线更新 KRLS。
13. **哪些适配会改变原算法本质（适配分析）**：仅调分辨率而删除耗时预测/负载公式（第三章设计文档已明确“仅调分辨率不能自动算作 R13 复现”）；把 tile 级负载分配改成任务/会话级放置；加入冷/热驻留与重载代价、驱逐、队列等待、多租户权重/截止期（这些属于 C4-2/C4-3 新机制）；用地学结构约束替换或惩罚图像误差；把在线 KRLS 换成离线深度模型。
14. **复现难度及主要阻断（适配分析）**：**中**。具备完整方法细节，但无公开代码；需实现体积空区跳过/深度代理几何、Dlib KRLS、多卡 tile 分配或单卡调节；需重新生成训练/测试交互轨迹；预测精度与 GPU 驱动/实施相关。主要阻断不是算法秘密而是工程量与重标定成本。
15. **可对应实验编号**：E3-2（“预测式体绘制质量调节”对照；须保留预测步骤）；E3-4（交互/分辨率波动下质量与帧时稳定；网络变化需外加流式封装）；第四章：E4-2（预测模型对照/同调度器换模型）、E4-3/E4-4（多 GPU 负载均衡基线的预测输入；需说明 tile/任务粒度差异）、E4-6（可选，仅作预测/负载对照）。
16. **与本文候选机制的重合事实**：直接重合 **C3-2（预测 + 采样分辨率自适应）** 与 **C4-1（体绘制耗时预测，传递函数影响空区和深度估计）**；部分重合 **C4-2（多 GPU 负载分配）**，但不含驻留/重载/队列代价。`innovation_matrix.md` 已记录 R13 覆盖“预测+分辨率/采样自适应+多设备负载分配”，本次全文进一步确认 KRLS 在线学习、Eq.(2) 二分外推、Eq.(3) 权重与 tile 分工；不覆盖结构约束(C3-3)、队列反馈、residency/eviction(C4-2)、公平/截止期(C4-3)。
- **证据等级与核验限制**：**B**（公开完整作者稿 + 正式 DOI 题录已核；已读方法/实验相关章节；未取得出版社版本逐页比对）。

---

### CH3-03｜Balanced Sampling and Compression for Remote Visualization

1. **标题、作者、年份、期刊或会议**：Steffen Frey, Filip Sadlo, Thomas Ertl. SIGGRAPH Asia 2015 Visualization in High Performance Computing (SA '15), 2015, pp. 1–4. DOI: `10.1145/2818517.2818529`（Crossref BibTeX 已核）。
2. **DOI、官方链接、公开全文链接**：官方：<https://doi.org/10.1145/2818517.2818529>；公开完整稿（作者版）：<https://freysn.github.io/papers/remote.pdf>。
3. **开源代码仓库及可用性**：原文未给出公开仓库；描述 GPU 远程体积可视化原型（CUDA/GPU 采样、频域量化、熵编码、客户端重建）。本次未检索到公开代码。
4. **具体算法名称**：未命名缩写；可复现称“**integrated adaptive sampling and compression with latency-budget control**”（采样控制、压缩控制、中断控制三阶段；逐块回归误差估计；残差频域压缩）。
5. **研究问题及优化目标**：远程可视化中渲染/采样与网络传输时间相互竞争；目标是在给定帧响应时延约束下联合选择自适应采样与图像压缩强度，使图像质量最优（避免把采样与压缩割裂优化）。
6. **决策变量与输入信息**：决策变量：图像块（block）在分辨率层级金字塔中的细化顺序/层级 l（最高 l=7）、每轮生成的射线/采样任务数与采样密度、频域量化因子 α 与下一轮预估 α→（压缩率）、是否继续精细化或中断传输。输入：目标帧时延/时间预算 Δt 与目标总时延 t、网络带宽/时延估计、当前帧各块误差估计 σ_r 与下一轮预测 σ→_r、上一已传输帧频域数据（用于残差相减）、图像块频率标准差 σ_l/σ_{l−1}。
7. **核心公式、伪代码及原文定位**：§3 Algorithm 1“Control procedure”（三阶段控制：采样控制→压缩控制→中断控制；`est_k` 表示估计函数）；量化 `F_α = F/α`（四舍五入到整数后重排/熵编码/残差相减）；§4 逐块误差估计：用三元多项式+岭回归从 (σ_l, σ_{l−1}) 估计真误差 σ̂_r，并在 α 的 16 个档位（0.02 至 10）拟合/线性插值；中断条件 `σ_r < σ→_r`（Algorithm 1 第 10–13 行）。
8. **原文实验环境与数据集**：服务端 GPU NVIDIA GeForce GTX Titan（Intel Core i7 X980）；客户端 NVIDIA GTX 680（Intel i7-3820）；示例图像分辨率 1024×600；评估数据集 5 个：Chameleon（1024²×1080）、Mouse（1024²×975）、Supernova、Lambda、Rayleigh-Taylor（部分体积三维尺寸在文本抽取中指数格式失真，原文 Fig.5/正文为准）；图像质量指标 MSSSIM 与 PSNR，对比多种采样/压缩/控制变体与基线；未报告完整网络硬件参数（使用带宽/时延估计）。
9. **是否需要训练或额外硬件**：不需要训练网络模型，但需基于代表性数据集/视角预先收集全质量渲染频域数据以拟合逐块误差回归多项式（论文明确该离线拟合）；需要 GPU 服务端与 GPU 客户端（原型），熵编码在 CPU；需要网络。
10. **能否适配本项目体素体绘制管线（适配分析）**：直接对应“自适应渲染与交付”对照：可在本项目的云端体绘制服务中加入逐块误差驱动采样 + 频域/图像压缩 + 时延控制，向 Mac 客户端交付图像块。但原文交付的是屏幕图像/频域帧，不是本项目主线“代理+精帧”体数据表示；若强行用于主比较，需要统一交付格式/覆盖口径（或作为图像交付模式对照），且其误差基于自身块频域重建误差，与地质结构质量指标不同。
11. **能否适配本地双卡与 Mac 客户端（适配分析）**：原算法为单服务端 GPU + 客户端 GPU，双卡可把服务固定在单卡（多卡负载分配会改变原方法）；Mac 客户端需用 WebGL2/JS 实现逆量化/频域重建/显示，计算量可在 Mac 上完成，但原原型为 C++/CUDA（服务器）与本地客户端组件，存在重写量；不处理 Mac 端排队/版本状态。
12. **保留原算法所需的最小适配（适配分析）**：保留 Algorithm 1 的三阶段控制、逐块误差回归与σ_r/σ→_r中断判据、残差频域量化/熵编码与客户端重建；把服务端体绘制后端换成本项目体素 raycasting，按块/层级输出采样；将目标时延映射到 E3-2 的固定链路档位，保证同交付分辨率与编码口径。
13. **哪些适配会改变原算法本质（适配分析）**：把联合采样-压缩控制退化为纯图像编码器（删除采样与误差控制）；用地质类别/结构误差替代或附加原频域块误差（成为新方法）；把时延目标替换为云端队列/多租户公平约束；将按需图像块精化改成体素代理/精帧版本协议；去掉同帧残差/中断控制。以上超出原文机制，不能标为原方法复现。
14. **复现难度及主要阻断（适配分析）**：**中高**。阻断：无公开代码；需实现 GPU 采样任务生成/块层次、频域变换/量化/熵编码和客户端解码；逐块误差回归需要离线全质量数据；与本地 WebGL2 客户端集成需重写；原文较老（2015），需按现代网络档位重标定。
15. **可对应实验编号**：E3-2（自适应采样+压缩交付对照，需限定图像式交付口径并与代理/精帧区分）；E3-4（带宽/RTT 变化、突发与恢复、过期帧处理）；E3-6（Mac 客户端实际交付与显示）；E3-1（编码/传输/采样分项画像）。
16. **与本文候选机制的重合事实**：直接重合 **C3-2（采样质量与交付/预算联合自适应）**，部分重合 **C3-1（渐进式图像精化交付）**；不覆盖地质结构约束(C3-3)、代理/精帧版本语义、云端排队反馈，也未涉多租户公平/residency（C4-2/C4-3）。与创新矩阵中 VDI/Bruden 同属“联合自适应”直接前置；本工作为经典补充（2015），不属近三年论文。
- **证据等级与核验限制**：**B**（完整作者版 PDF 与 DOI 题录已核；已读方法/控制算法/实验相关章节；未取得正式 ACM 排版版）。

---

### CH3-04｜Remote Volume Rendering with a Decoupled, Ray-Traced Display Phase

1. Stefan Zellmann，STAG 2021，Eurographics Association。正式稿首页的 DOI 在 stag 后有句点，已更正漏点的旧记录。
2. [正式 DOI](https://doi.org/10.2312/stag.20211479) · [Eurographics 全文](https://diglib.eg.org/server/api/core/bitstreams/387ff6ff-23bd-4b86-918f-d54b237bab31/content) · [作者版](https://vis.uni-koeln.de/sites/VIS/user_upload/paper.pdf)。
3. **开源代码仓库及可用性**：`https://github.com/szellmann/warpvr`；本次 GitHub API 核验仓库存在、有 README 示例代码（C++/CUDA/OpenGL/Boost Asio 等），公开可获取但需 NVIDIA/CUDA 环境。
4. **机制**　服务端紧实化非零半径的对象空间样本，传输位置、半径、颜色与相机信息。客户端构建 LBVH，以单次命中球体的光线追踪结果同背景混合，实现显示与渲染解耦。
5. **研究问题及优化目标**：远程渲染的“渲染相”与“显示相”解耦：网络/渲染延迟下旧帧不能反映当前相机姿态；借用 Zellmann 等的前作深度重投影思想，以对象空间球体（而非固定像素大小 OpenGL 点）表示深度样本，降低重投影伪影、改善薄客户端/VR 场景的交互时延与质量。
6. **决策变量与输入信息**：决策变量：服务端生成的每像素体样本位置/颜色/深度 t 及其量化精度（16-bit t 量化）、压缩/紧实化范围、客户端如何使用旧缓冲重投影（球体半径/半透明混合、LBVH 加速），以及服务端渲染与客户端显示的解耦节流（由独立线程异步处理新相机）。输入：服务端光线步进样本（位置、颜色、t 值）、相机位姿、网络接收新帧/新相机；无带宽自适应/预测模型。
7. **定位**　正式稿 §4.1–4.2 给出表示和实现，每样本用 64 位表示位置与半径，32 位表示颜色。参见 §5 第 99 页图 2–3、表 1。
8. **原文实验环境与数据集**：NVIDIA RTX 2080 GPU；视口 1024×1024；623K 紧实化对象空间样本；服务端紧实化 23 ms、LBVH 构建 11 ms；客户端技术渲染 5 个视角 229–408 FPS；与 OpenGL 点精灵重投影做定性对比；原文明确**未报告网络相关性能**；体数据名称在已读段落未单列（来自示例体渲染场景，具体数据集体积/名称需从图与正文其余处确认）。
9. **是否需要训练或额外硬件**：不需要训练；服务端需 CUDA GPU，客户端需能运行 CUDA/LBVH 的 GPU（原文为软件 LBVH，不强制 RT 核心）；需要客户端与服务端网络通信接口。
10. **能否适配本项目体素体绘制管线（适配分析）**：可作为“端侧延迟隐藏/显示代理”对照：服务端继续体素射线投射输出颜色+物体空间样本，Mac 客户端用旧帧重投影隐藏网络/渲染等待；但它是逐像素样本传输（send-image/样本族），不是体数据代理/精帧语义，也不含地质结构或版本状态，与本项目端侧代理目标不完全同构；需在比较中明确交付格式差异。
11. **能否适配本地双卡与 Mac 客户端（适配分析）**：服务端单 GPU；双卡未利用（无负载均衡），如只作显示相基线可固定单卡；Mac 客户端不可直接运行 CUDA 代码，需将客户端 LBVH/球体渲染移植到 WebGPU/WebGL2 或 Metal（原代码不兼容），属于较大重写；原算法强调薄客户端（笔记本 GPU），概念兼容 Mac，但实现不通。
12. **保留原算法所需的最小适配（适配分析）**：保留服务端体射线步进→对象空间样本（颜色/t）→客户端球体重投影/重投影更新这一解耦链条；保留 16-bit t 量化与最近缓冲语义；把服务端换成本项目体素管线并统一输出分辨率/压缩口径；客户端移植为 Mac 可运行渲染器（WebGPU 优先，或 Metal 本地应用）。
13. **哪些适配会改变原算法本质（适配分析）**：用图像 warping/深度网格代替球体 LBVH 重投影；加入自适应码率/帧率控制或预测模型；把样本流改为体素代理/精帧协议；加入 QoS/调度/驻留状态；在客户端做完整体绘制。
14. **复现难度及主要阻断（适配分析）**：**中高**。代码公开但依赖 CUDA/OptiX 生态与 C++ 构建；Mac 无 CUDA 是硬阻断，必须重写客户端；论文未给完整数据集细节/网络实验；服务端紧实化性能瓶颈原文自述。适合作为方法学/经典对照而非直接可跑主表基线。
15. **可对应实验编号**：E3-2（端侧重投影/显示解耦对照，需补充统一质量与覆盖口径）；E3-4（网络/交互延迟变化与陈旧帧桥接行为）；E3-6（Mac 端重写后的实际呈现验证）。
16. **与本文候选机制的重合事实**：部分重合 **C3-1**（用端侧可重渲染的旧帧/样本桥接网络与渲染延迟），不重合代理精化/版本状态；不重合 C3-2（无自适应质量/预算控制）、C3-3、C4 系列。属更早经典直接工作（2021），在创新矩阵中未列；需与现有 B3-2 固定代理/显示代理区分其“图像/样本流”而非体素语义代理。
- **A 级**　正式全文与方法已定位。该文为 2021 年经典对照，文中显示性能不能用作本项目端到端时延。

---

### CH3-05｜DECODE-3DViz: Efficient WebGL-Based High-Fidelity Visualization of Large-Scale Images using Level of Detail and Data Chunk Streaming

1. **标题、作者、年份、期刊或会议**：Mohammed A. AboArab, Vassiliki T. Potsika, Andrzej Skalski, Maciej Stanuch, George Gkois, Igor Koncar, David Matejevic, Alexis Theodorou, Sylvia Vagena, Fragiska Sigala, Dimitrios I. Fotiadis. *Journal of Imaging Informatics in Medicine*, 2025, 38(6): 4148–4166（在线 2025-02）。DOI: `10.1007/s10278-025-01430-9`（Crossref BibTeX 已核）。
2. **DOI、官方链接、公开全文链接**：官方：<https://doi.org/10.1007/s10278-025-01430-9>；公开全文 PMC：<https://pmc.ncbi.nlm.nih.gov/articles/PMC12701164/>。
3. **开源代码仓库及可用性**：论文正文与 PMC 全文明确开源：`https://github.com/mohammed-abo-arab/3D_WebGL_VolumeRendering`；本次 GitHub API 核验仓库存在、默认分支 main、描述含 “3D_WebGL_VolumeRendering”、星标较少、2026 年仍可访问。论文称基于 vtk.js。
4. **具体算法名称**：DECODE-3DViz pipeline（WebGL2/vtk.js 3D 体绘制）；核心算法为 **data chunk streaming + Level of Detail (LOD) downsampling + ROI original-resolution rerendering**，原文 Algorithm 1 标题 “Level of Detail (LOD) Optimization for Efficient WebGL Volume Rendering”。
5. **研究问题及优化目标**：浏览器 WebGL2 对大型医学 CT 体数据存在最大 3D 纹理尺寸、JS 堆/显存与上传限制，直接渲染会崩溃/卡顿。目标：在不超出 WebGL 限制下高效管理内存、避免分配错误、分组分块渐进加载，仅在必要时下采样并保持高保真，并支持 ROI 原始分辨率重渲染。
6. **决策变量与输入信息**：决策变量：分块因子 `chunkFactor`（如 0.25）与块大小/块数、是否/多大程度下采样（maxFactor、目标最大尺寸）、结合堆内存阈值（`performance.memory` 的 75% 上传预算）决定 chunkSize、按深度切片分块、ROI 选择后从原始数据裁剪重渲染；输入：体数据维度/体素间距、`max3DTextureSize`、可用上传内存、ROI/视口、传递函数/采样距离等交互参数。
7. **核心公式、伪代码及原文定位**：Original Research “Preprocessing Pipeline”公式：Eq.(1) `chunkSize = min(⌊max3DTextureSize × chunkFactor⌋, ⌊maxUploadMemoryBytes / 2⌋)`（按 PMC MathML 原式）；Eq.(2) `totalChunks = ⌈depth / chunkSize⌉`；Eq.(3) `totalDepth = Σ_{i=1}^n depth_i`；Eq.(4) `maxFactor = max(dimensions / targetMaxDimension)`；Eq.(5) `targetMaxDimension = max3DTextureSize / 2`；Volume Rendering 部分 Eq.(6) 发射-吸收积分、Eq.(7) 高斯传递函数；Algorithm 1“Level of Detail (LOD) Optimization for Efficient WebGL Volume Rendering”（伪代码以图/框给出，正文描述初始化→体准备→渐进 LOD 渲染→ROI 原分辨率裁剪重渲染→恢复相机）。
8. **原文实验环境与数据集**：22 例外周动脉疾病（PAD）患者 CT，Revolution EVO CT 512×512、16-bit、255–2305 层；测试系统 1：Windows 11 笔记本 Intel i7-11800H 16GB + NVIDIA RTX 3070（144Hz 屏）；系统 2：Windows 10 桌面 Intel i7-9700F 32GB + NVIDIA RTX 3080；通过浏览器 DevTools 测渲染时间(ms)、FPS、GPU 显存(MB)，另做临床评估与问卷；数据仅可向通讯作者合理申请，不公开原始 CT。
9. **是否需要训练或额外硬件**：不需要训练；需要支持 WebGL2 的浏览器与 3D 纹理；无需服务器/网络（本地浏览器从本地读取或按块装入数据），不需要多 GPU；数据预处理可在普通 PC 完成。
10. **能否适配本项目体素体绘制管线（适配分析）**：可作为 **端侧 WebGL2 体素加载/LOD/分块显示工程基线**：把 chunking/LOD/ROI 原分辨率逻辑移入本项目 Mac 端或多分辨率体素代理显示，直接复用其 WebGL2/vtk.js 结构与开源代码；但原系统是**本地浏览器**，没有服务端精化、网络预算、请求版本/失效、队列与多租户，因此不能直接作为“远程方法”主表基线；若加服务端与网络调度则超出原文机制。
11. **能否适配本地双卡与 Mac 客户端（适配分析）**：Mac 客户端：基于 WebGL2/vtk.js，理论可在 Mac 浏览器/Edge 158 WebGL2 运行，是三者中对 Mac 最友好的实现；但需验证大端/纹理单元、内存限制与 16-bit 纹理支持。服务端双卡：未使用，仅单客户端本地绘制。若要接入本项目双卡云端渲染，则原方法不覆盖云端部分。
12. **保留原算法所需的最小适配（适配分析）**：保留 Eq.(1)-(5) 的块大小/LOD 规则、Algorithm 1 的渐进块加载与 ROI 原分辨率重渲染；将 DICOM/NIfTI 输入换成项目体素数据（D4/D6/D7 及其多字段），保留 WebGL2 管线；作为端侧代理浏览器加载/渲染层的候选实现，对照固定代理格式；不宣称其是云端调度/网络自适应方法。
13. **哪些适配会改变原算法本质（适配分析）**：加入服务器流式传输与带宽/队列自适应（原算法无网络调度）；把 LOD 选择改为地质语义/类别约束；把 chunk 改为多分辨率体素代理或精帧协议；把它改造成云渲染任务调度器。若用于远程主表，必须明确这些是新增机制，不能算原文复现。
14. **复现难度及主要阻断（适配分析）**：**低–中**（本地端侧复现）；代码公开、WebGL2 兼容性好、无需 GPU 训练；阻断在于医学 DICOM 预处理管线与私有 CT 数据不可得（可换本项目体数据）、原文性能数字高度依赖浏览器/硬件需重测、无网络/多用户模块。若强行接入云端双卡体系，架构改造量陡增。
15. **可对应实验编号**：E3-2（仅可作为端侧分块/LOD 交付参照，需单独说明无远程精化）；E3-6（Mac 端 WebGL2 实际运行与呈现代理验证）；E3-1（端侧预处理/LOD/加载阶段画像）；不宜映射 E3-4 网络自适应（原文无网络）。
16. **与本文候选机制的重合事实**：部分重合 **C3-1** 的“端侧渐进流式加载/显示”与 **C3-3** 的 ROI 局部保真概念（仅按几何 ROI 原分辨率，不含类别合法性/边界语义）；不重合 **C3-2** 的云端队列反馈联合决策；不重合 C4-1/C4-2/C4-3。可作为 B3-2 固定代理交付的端侧工程底座参照，但非创新反例（其无版本/云精化）。
- **证据等级与核验限制**：**B**（PMC 开放获取全文与 DOI 题录已核；已读方法/公式/实验相关章节；PMC 未明确标注是否最终出版社排版版，故不标 A；原始 CT 数据不公开）。

---

### CH3-06｜Residency Octree: A Hybrid Approach for Scalable Web-Based Multi-Volume Rendering

1. **标题、作者、年份、期刊或会议**：Lukas Herzberger, Markus Hadwiger, Robert Krüger, Peter Sorger, Hanspeter Pfister, Eduard Gröller, Johanna Beyer. *IEEE Transactions on Visualization and Computer Graphics*, 2024, 30(1): 1380–1390（在线 2023-12-25）。DOI: `10.1109/TVCG.2023.3327193`（Crossref 题录已核；PMC/PubMed 卷期页已核）。
2. **DOI、官方链接、公开全文链接**：官方：<https://doi.org/10.1109/TVCG.2023.3327193>；公开完整稿（arXiv 作者稿）：<https://arxiv.org/abs/2309.04393>；PMC 作者稿：<https://pmc.ncbi.nlm.nih.gov/articles/PMC10840607/>。
3. **开源代码仓库及可用性**：本次未检索到公开代码仓库，文中亦未给出代码链接；WebGPU 原型未公开。
4. **具体算法名称**：**Residency Octree**（混合 out-of-core 多通道体绘制数据结构）+ **mixed-resolution multi-volume rendering**；节点位掩码记录各分辨率层级块的缓存驻留状态，结合多通道页表层次与 brick cache。
5. **研究问题及优化目标**：Web 端多通道大体积数据在有限 GPU 显存下难以扩展；页表法不能高效用低分辨率替代缺失高分辨率，八叉树法遍历与分辨率选择耦合、空区跳过不灵活。目标：解耦空间划分与缓存驻留，实现纯客户端 WebGPU out-of-core 多体渲染，支持逐通道不同分辨率、缓存未命中时替代、细粒度空区跳过与运行时通道切换，优化帧时间与显存。
6. **决策变量与输入信息**：决策变量：每条射线样本/各通道的目标分辨率层级（依相机距离、通道重要性、采样步长）、遍历深度（避免跳过距离小于采样步长）、缓存未命中时用当前已映射的其他分辨率块替代或发出缺块请求、每通道分辨率控制；输入：多通道 brick/多分辨率页表层次、Residency Octree 节点元数据（min/max 标量、各分辨率位掩码）、brick cache 驻留状态、相机、传递函数、通道重要性/可见子集、采样率。
7. **核心公式、伪代码及原文定位**：未发现编号闭式公式；核心为 Fig.2 位掩码结构、§6.1 Algorithm 1（Residency Octree traversal，伪代码为原文算法框；正文描述空节点跳过、均匀节点直接取值、未映射则报块请求、到达目标深度且非空非均匀时从所选分辨率取块，未驻留则请求并尝试替代分辨率）、§6.2 多通道路径与 per-channel resolution 控制。
8. **原文实验环境与数据集**：NVIDIA GeForce GTX 1080 8GB、AMD Ryzen 7 2700X（32GB RAM）、Ubuntu 22.04.1 LTS、Chromium 108.0.5359.40（WebGPU/实验设置）；对比多分辨率多通道页表（MRMCPT）与八叉树法；数据集含 Aneurism、Kingsnake、Beechnut、3DNeurons15Sept2016、CyCIF Small/Large、Rayleigh-Taylor Instability 等（多通道显微/科学体数据，文件为 OME-Zarr；表中列出不同分辨率层数）；评估平均 ms/frame 与 GPU 显存；多数基准中可见 brick 已驻留缓存。
9. **是否需要训练或额外硬件**：不需要训练；需要支持 WebGPU/WASM 的浏览器与桌面 GPU（实验 GTX 1080），客户端承担全部渲染；服务端仅提供数据文件/HTTP，不承担 GPU 渲染，不需要服务器双卡。
10. **能否适配本项目体素体绘制管线（适配分析）**：近期（2024）代表性“Web 端大规模体素流式/多分辨率”工作，技术思想（驻留位掩码、分块流式、缺失高分辨率由低分辨率替代）与 C3-1 的代理/流式高度相关。但其架构是 **客户端渲染全量体数据**，与本项目“云端 GPU 体绘制 + 端侧代理/精化反馈”数据流方向相反；若用于本项目，要么把它放在端侧作为流式渲染器（Mac 需 WebGPU 且显存有限），要么改造成服务端驻留结构（改变本质），不能直接作为公平主表基线。
11. **能否适配本地双卡与 Mac 客户端（适配分析）**：双卡：原系统为纯客户端，无多 GPU 调度；服务端只传数据；Mac：需要 WebGPU/WASM，Edge/Chromium 支持但本项目主线为 WebGL2 管线时需另建 WebGPU 路径；MacBook 8GB 级显存与桌面 GTX 1080 不同，缓存/帧时间假设需重测。适配阻力大。
12. **保留原算法所需的最小适配（适配分析）**：保留 Residency Octree 位掩码/混合分辨率/遍历替代策略与多通道页表/缓存结构；将数据格式换成项目体素块目录并提供 HTTP/分块服务；在 Mac 浏览器提供 WebGPU 渲染路径；若用于 E3 需限定为“客户端流式渲染”对照而非云端精化。
13. **哪些适配会改变原算法本质（适配分析）**：改为云端 GPU 执行并只向端侧发代理；把地质类别/结构标签嵌入遍历/层级选择；添加云端队列/多会话调度；用 WebGL2 采样循环替代 WebGPU 并行遍历（性能特征与原算法实现不同）；取消多通道/多分辨率混合。
14. **复现难度及主要阻断（适配分析）**：**高**。无公开代码；需 WebGPU 实现多通道页表、驻留位掩码八叉树、brick 缓存/请求、遍历与混合分辨率渲染；需要 OME-Zarr/多通道数据转换；Mac 上 WebGPU 与显存约束未验证。近期代表性强但当前不适合列入可复现短名单。
15. **可对应实验编号**：E3-2（仅作为 Web 端流式/多分辨率渲染参照，需说明数据流方向与交付格式差异）；E3-4（块请求/网络 RTT/缓存未命中变化下帧时间）；E3-6（Mac WebGPU 可行性观测）；不直接对应 E3-7 结构约束（原方法无类别标签约束）。
16. **与本文候选机制的重合事实**：部分重合 **C3-1（分块流式、客户端渲染、渐进替代）** 与 **C3-2（按视距/通道重要性与缓存的混合分辨率自适应）**；不重合地质类别/薄层结构约束(C3-3)与云端队列/请求版本协议；词面上有“residency”但属数据缓存驻留数据结构，非第四章多任务/多 GPU 会话驻留放置调度。属 2024 年近期代表性工作，需研究综合者判断其与 C3-1/C3-2 的边界。
- **证据等级与核验限制**：**B**（arXiv/PMC 作者稿完整全文与正式 DOI/卷期页已核；已读方法/实验；正式 IEEE 排版版未读）。

---

### CH3-07｜RmdnCache: Dual-Space Prefetching Neural Network for Large-Scale Volume Visualization

Jianxin Sun; Xinyan Xie; Hongfeng Yu。IEEE Transactions on Visualization and Computer Graphics 31(9):4560-4575（2025）。**B 级**。[题录](https://www.computer.org/csdl/journal/tg/2025/09/10549835/1Xx6qaYHe4E) [原文](https://cse.unl.edu/~yu/homepage/publications/paper/2024.RmdnCache.pdf)

- **原文证据**　§3.2.3 式4起，§3.3–3.4 图6–8，§4.4–4.6 表2–5、图14–19，尤其 §4.6.2。交互体绘制中的磁盘至内存块访问等待，目标为降低缺失率和输入时延。输入包括最近三帧笛卡尔视点、可见块映射、缓存状态。单层100特征 LSTM 预测下一视点，冻结后转球面角；20隐单元 MDN 输出5个二元高斯，以最高权重分量协方差定椭圆。中心与边界4个子视点的可见微块并集用于预取，当前帧结束打断未完成预取。

- **实验与实现**　i7-7700K、8GB 内存、GTX 1050 Ti；HDD/SSD 到 RAM，200微块；对照 LRU、ForeCache、APPA、LSTM。Flame、Truss、Chameleon、Rayleigh-Taylor；50组各340视点。PyTorch、GTX 1080 Ti 训练，CPU LibTorch 推理。https://sunjianxin.github.io/ 的 Code 为占位，未核得可运行仓库。

- **适用范围**　E3-4（条件专项）。与交互预测和局部性有关，不能据此比较完整交付或多卡放置。需实际分块和可见性查询，整卷常驻场景不适用。单卡云侧预取，Mac 回放输入。

- **复现判断**　以独立标定轨迹重训，保留双空间、椭圆采样与帧末中止。改变原机制的做法包括改成单点预测、网络发送或双卡驱逐。难度高。未核得代码，依赖真实分块访问路径；不能人为压低显存。可评估预取机制，单列输入时延和缺失率，不能代替首次有效反馈。

---

### CH3-08｜FSVFG: Towards Immersive Full-Scene Volumetric Video Streaming with Adaptive Feature Grid

1. **标题、作者、年份、期刊或会议**：Daheng Yin, Jianxin Shi, Miao Zhang, Zhaowu Huang, Jiangchuan Liu, Fang Dong. *Proceedings of the 32nd ACM International Conference on Multimedia (MM '24)*, 2024, pp. 11089–11098. DOI: `10.1145/3664647.3680908`（Crossref BibTeX 已核）。
2. **DOI、官方链接、公开全文链接**：官方：<https://doi.org/10.1145/3664647.3680908>；公开完整稿（作者版）：<https://miaozhang8.github.io/assets/pdf/MM-2024-VV.pdf>。
3. **开源代码仓库及可用性**：原文未给出代码链接；本次未检索到公开仓库（基于 Instant-NGP 的修改原型）。
4. **具体算法名称**：**FSVFG**（Ful-Scene Volumetric video streaming with adaptive Feature Grid，原文写作 FSVFG）：增量训练/帧间正则化 + coarse ray-marching 的 ray-aware feature selection + **Algorithm 1 Feature Filtering**（LoD 特征预算 M 选择）+ adaptive residual extraction（残差过滤阈值）。
5. **研究问题及优化目标**：全场景体积视频数据量巨大而互联网带宽有限；神经特征网格的信息密度不等同于点云密度，现有 LoD/密度方法不能有效适配特征网格流式；目标是在带宽约束下按视口/光线自适应传输特征与残差，提高视觉质量（PSNR）并减少带宽。
6. **决策变量与输入信息**：决策变量：每帧特征网格各 LoD 层级的特征参数子集 `F_k` 与参数数量上限 M、下一层随机补选、已发送参数索引集 `S_{k-1}`（客户端缓存）、残差过滤阈值（控制压缩帧大小 1–6MB，Eq.(2) 对应 Section 5.2.2）、特征/残差带宽分配比例与 LoD 选择 L_k。输入：特征网格参数 `θ_{i,k}`、coarse ray-marching 选出的视口可见参数索引 `V_k`、客户端已缓存索引集合、带宽/帧预算、视口/相机、残差阈值。
7. **核心公式、伪代码及原文定位**：§5.2.1 **Algorithm 1 Feature Filtering**（输入 `{θ_{i,k}}, V_k, S_{k−1}, M`；逐 LoD 统计新增参数直到 M，剩余名额从下一 LoD 随机选取；更新 S_k）；§5.2.2 残差过滤 Equation (2)（阈值过滤残差；正文引用 Eq.2 未在手头抽取文本中展开，见原文）；§4 增量训练与帧间正则化；Fig.3 系统概览（客户端 Viewport Prediction→Render→Send Data→Control）。
8. **原文实验环境与数据集**：基于 Instant-NGP；9 段立体视频来自 3 个数据集：st-nerf（taekwondo、walking）、Neural 3D Video Synthesis（coffee martini、flame steak、sear steak）、Meet Room（discussion、step in、trimming、VR headset）；特征网格大小 2^19，LoD 固定 8 层；增量训练首帧 30,000 步、后续每帧 10,000 步；质量 PSNR 对帧大小（1–6MB）等；原型流式系统评估（网络仿真/带宽自适应设置见原文，未逐一读到）。
9. **是否需要训练或额外硬件**：需要大量神经网络训练/增量训练（Instant-NGP 特征网格，30k/10k 步级）与 GPU；需要客户端解码/渲染特征网格（VR/移动端或 Quest 类设备语境）；非免训练算法，数据需转成体积视频特征网格表示。
10. **能否适配本项目体素体绘制管线（适配分析）**：**不能直接适配**：本项目数据是标量体素场（D4/D5/D6/D7），非动态全场景 4D 体积视频/神经特征网格；要复现需先为每个体数据训练神经特征表示并生成时序帧，且 FSVG 的核心收益依赖神经特征网格渲染，和体素 raycasting 的管线、格式、误差定义都不同。仅可借鉴其 **ray-aware 选择 + LoD 预算 + 残差/特征分离** 思想用于代理/交付控制，但那属于改造而非原方法复现。
11. **能否适配本地双卡与 Mac 客户端（适配分析）**：需要训练 GPU（未明确双卡/多 GPU 方案）；客户端渲染 Instant-NGP 风格特征网格，对 Mac 浏览器 WebGL2 不可直接运行（通常需 CUDA/WebGPU 级渲染），Mac 适配成本极高；原文无多 GPU 调度。
12. **保留原算法所需的最小适配（适配分析）**：若作为机制参考，保留 Algorithm 1 的特征参数预算选择 + 视光线选择 + 残差过滤/特征残差分离交付；需要保留其神经特征网格表示与训练流程；映射到体素需要重新定义“特征/残差”语义，已超出最小适配。
13. **哪些适配会改变原算法本质（适配分析）**：把特征网格换成体素块/代理图像；移除神经训练与渲染、只保留算法 1 的预算排序；用地质类别约束替代 PSNR/残差阈值；把滚动带宽控制器换成云端队列/公平调度；这些均改变原方法核心。
14. **复现难度及主要阻断（适配分析）**：**很高（不适合本项目主表复现）**。阻断：数据类型不匹配（4D 体积视频 vs 静态体素场）；需要大规模 Instant-NGP 训练与专有/外部视频数据集；无公开代码；Mac 端渲染不兼容；领域（多媒体流传输/神经渲染）差异大。可仅作为“视口感知选择性传输/特征层级”相关文献讨论。
15. **可对应实验编号**：无直接可公平运行编号；仅可为 E3-2/E3-4 的机制讨论提供相关证据（需注明数据与表示不同）。若强行比较，必须新建特征网格表示与训练，超出原设计输入条件。
16. **与本文候选机制的重合事实**：概念上重合 **C3-1**（按视口/光线选择性传输分层内容、客户端缓存已发送索引）与 **C3-2 部分**（带宽自适应与层级预算/LoD），但属 4D 神经体积视频（NeRF/Instant-NGP feature grid）域，不是体素地质场、无地质结构约束(C3-3)、无云端任务调度/residency(C4)。`innovation_matrix.md` 未列该文；比对时须注明表示与数据域差异。
- **证据等级与核验限制**：**B**（完整作者版 PDF 与 DOI 题录已核；已读方法/算法/实验相关章节；未取得正式 ACM 排版版；部分网络仿真细节未逐段摘录）。

---

### CH3-09｜Reuse, Patch, or Refresh? 6DoF Interaction-Triggered Progressive Updates for Volumetric Streaming

1. **标题、作者、年份、期刊或会议**：Xi Wang, Wei Liu, Ruiyang Chen, Jiawei Zhang, Jing Xu. *Proceedings of the 36th Workshop on Network and Operating System Support for Digital Audio and Video (NOSSDAV '26)*, 2026, pp. 106–112. DOI: `10.1145/3798065.3798081`（Crossref BibTeX 已核）。
2. **DOI、官方链接、公开全文链接**：官方：<https://doi.org/10.1145/3798065.3798081>；公开全文入口：ACM DL 页面（本次未获得开放 PDF；仅通过 Semantic Scholar/ACM 索引读到公开摘要）。
3. **开源代码仓库及可用性**：未在摘要/公开检索中见到代码仓库；未读全文，无法确认代码声明。
4. **具体算法名称**：论文未在摘要中命名缩写；由摘要称“**interaction-triggered progressive update controller**”，每帧在 **reuse / patch / refresh** 三种动作中选择。
5. **研究问题及优化目标**：6DoF 交互式体积流式存在“渲染快、网络更新慢”的持续失配；过期内容重渲染开销呈突发性——多数帧可低损复用缓存，但少数交互密集时刻产生长尾质量骤降。目标：在滚动窗口字节预算下，将渲染与交付解耦并逐帧选择复用/修补/刷新，维持 >30 FPS 流式交付与 SSIM >0.98，降低卡顿与质量长尾。
6. **决策变量与输入信息**：据摘要：每帧动作 `{reuse, patch, refresh}`、滚动窗口字节预算分配；输入包括真实 6DoF 用户交互轨迹/视口、已缓存内容、过期内容重渲染代价、带宽变化、感知质量；具体特征/阈值/队列模型未读全文不能确认。
7. **核心公式、伪代码及原文定位**：仅有公开摘要；**未读到公式与伪代码，无法定位**。不把摘要中的机制描述扩写成不存在的公式。
8. **原文实验环境与数据集**：摘要称使用真实 6DoF 用户交互 trace 驱动测量、端到端原型、可变带宽；摘要给出结果 “>30 FPS 且 SSIM>0.98”。具体硬件、数据集/场景、体数据表示（点云/NeRF/网格/体素）、对比基线均未读到，不能填写。
9. **是否需要训练或额外硬件**：摘要未提及训练；端到端原型+可变带宽网络；是否需 GPU/训练与具体设备要求未读到，无法确认。
10. **能否适配本项目体素体绘制管线（适配分析）**：题目/摘要与“渐进更新/交付控制”高度相关（C3-1 候选），`reuse`/`patch`/`refresh` 的动作空间和字节预算可启发按帧选择代理复用/增量修补/全量精帧。但“volumetric streaming”具体表示未确认（可能点云/NeRF而非体素射线投射）；若原方法针对非体素表示，则迁移到 D4/D6/D7 需重定义 patch 数据结构与渲染器集成，属于新增适配；且无地质结构约束。
11. **能否适配本地双卡与 Mac 客户端（适配分析）**：摘要未涉及云 GPU 调度/双卡；客户端需缓存/解码/渲染更新内容，表示决定 Mac 可运行性；在未读全文前不能判断是否可用于 Mac+双卡环境。
12. **保留原算法所需的最小适配（适配分析）**：先获取全文确认其体积表示与动作代价定义；保留“交互触发 + 滚动窗口字节预算 + reuse/patch/refresh 决策”控制器；将其缓存/修补对象映射为项目代理帧/分块精化数据；保持同一外部交互 trace 与网络档位；不得预先加入地质结构约束。
13. **哪些适配会改变原算法本质（适配分析）**：替换原动作空间或预算口径；用固定阈值替代交互触发控制；把字节预算改成 GPU 计算/驻留调度；加入类别/结构质量约束；改变原体积表示（若原为点云/NeRF而改为体素）会改变其渲染与更新语义；需全文确认。
14. **复现难度及主要阻断（适配分析）**：**高（当前不可复现）**。主要阻断：本次未取得正文，无法获得动作阈值、代价模型、伪代码与数据集；无公开代码；表示域不明确；若强行复现只能依据摘要重设计，不能声称忠实复现。
15. **可对应实验编号**：若取得全文并确认体数据表示兼容，可对应 E3-2/E3-4（带宽变化下的渐进更新与卡顿/质量长尾）；当前不能列入正式实验基线映射。
16. **与本文候选机制的重合事实**：摘要显示重合 **C3-1（渐进式更新/缓存复用/修补/刷新交付）** 与 **C3-2 部分（带宽预算下自适应交付）**；是否涉及地质结构、云端队列反馈、版本状态/失效均未知（全文未读）；不能据摘要推断其不存在。
- **证据等级与核验限制**：**C**（DOI 题录已核；仅公开摘要，全文不可得；方法细节与实验不可复现）。

---

### CH3-10｜Streaming Persistent 3D Gaussian Proxies for View-Flexible Remote Rendering

1. **标题、作者、年份、期刊或会议**：Matti Siekkinen, Teemu Kämäräinen, Ahmad Alhilal. arXiv:2604.02851v2（2026-04-03 首发，2026-11-05 更新；预印本，未见正式 DOI/期刊）。arXiv API 题名/作者/日期已核。
2. **DOI、官方链接、公开全文链接**：无 DOI；公开全文：<https://arxiv.org/abs/2604.02851>。
3. **开源代码仓库及可用性**：本次未发现公开代码仓库；原文为 Unity + 原生 C++/CUDA 插件原型。
4. **具体算法名称**：未命名缩写；可复现称“**streaming persistent 3D Gaussian proxy (client-renderable) with spatial tile streaming**”。服务端由 Unity 渲染缓冲在线构建/优化持久 3DGS 代理，按空间 tile 在码率约束下渐进传输；客户端缓存 tile 并从当前姿态本地渲染、回传相机/视锥反馈。
5. **研究问题及优化目标**：云渲染若只传服务端视点视频，在传输/渲染延迟下客户端姿态偏移导致质量下降；深度辅助图像 warp 随偏移失效。目标：构建客户端可渲染的持久空间代理，在有限码率（10–100 Mbit/s）与延迟偏移（0–367 ms）下保持视点灵活的高质量，并与陈旧帧、HEVC 深度重投影、低延迟视频比较；指标 SSIM/FLIP 等。
6. **决策变量与输入信息**：决策变量：3DGS 原语构建/在线优化与扩展（输入视角相机数量/分辨率、优化更新）、代理按空间 tile 的渐进传输与码率分配、客户端缓存与渲染；输入：Unity 场景/几何/外观/光照/对象身份与刚体运动、服务端渲染缓冲/参考视点、网络码率约束、客户端相机位姿与视锥反馈、时间。
7. **核心公式、伪代码及原文定位**：已读部分（§3.1–3.2、§4.2、§6 部分）未提取到编号公式/伪代码框；方法定位：§3 系统设计与 §3.2 在线高斯模型构建/优化三阶段（输入视角采集、初始化、可微优化）；流式传输与元数据在 §3/§4（本次未完整截取该小节文本，引用时需按原文 PDF 页码补核）。
8. **原文实验环境与数据集**：视点合成实验 NVIDIA GeForce RTX 4070 SUPER 12GB VRAM；流式实验服务端 RTX 3080 Ti + 客户端 RTX A2000（局域网）；Unity 场景：四个场景（Toys、Terminal 等；含动态物体与光照），30 s 恒速环绕用于延迟-位姿偏移映射、60 s 闭合样条漫游；码率 10/25/50/100 Mbit/s，延迟 0/33/67/183/367 ms；对比 stale frame、depth-assisted warp (HEVC 1/3/5 参考视点)、低延迟视频；报告在 50 Mbit/s 下 367ms 全四场景、183ms 三/四场景 SSIM 高于 warp 配置。
9. **是否需要训练或额外硬件**：不需要离线数据集训练，但需要**在线可微优化/持续训练** 3DGS 原语（服务端 GPU 重负载）；需要 Unity 引擎/原生 C++/CUDA 插件与多 GPU 实验环境；客户端需 GPU 渲染高斯代理。
10. **能否适配本项目体素体绘制管线（适配分析）**：概念上对应 C3-1 的“服务端持久代理 + 客户端本地渲染 + 视锥反馈 + 码率约束渐进交付”，但它把体绘制替换成由游戏引擎缓冲构建的 3DGS 场景代理，数据/渲染模型完全不同。对本项目体素场需把体/代理转换为 3DGS 或由体绘制结果蒸馏 3DGS，并替换客户端渲染器——属于更换表示与新训练流程，不能作为原算法直接复现。
11. **能否适配本地双卡与 Mac 客户端（适配分析）**：服务端需持续优化+Unity/CUDA，双卡未调度；Mac 客户端需可运行 3DGS 渲染并支持 tile 缓存/相机反馈（原生实现不是 Web），WebGL2 不可行，WebGPU/Metal 需重写；原客户端为 RTX A2000 桌面级，Mac 性能未验证。
12. **保留原算法所需的最小适配（适配分析）**：保留服务端持续构建/优化持久 3DGS 代理、按视锥/相机反馈在码率约束下渐进传 tile、客户端缓存并本地渲染的闭环；对于体素体本项目，相当于新增“从体数据生成/更新 3DGS 代理”的前端（非最小适配）；若仅借用传输/反馈协议，则不保留其代理构建核心。
13. **哪些适配会改变原算法本质（适配分析）**：用体素代理/体绘制替代 3DGS；离线一次性转换而非在线持续优化；去掉视锥反馈或码率约束；把代理变成云端渲染图像/视频；加入地质结构/类别约束；改变客户端为只显示。均超出原文。
14. **复现难度及主要阻断（适配分析）**：**很高**。未有公开代码；依赖 Unity、C++/CUDA、在线可微高斯渲染与 RTX 3080Ti/A2000 级硬件；场景与数据不可直接用于 D4/D6/D7；需要重写 Mac 客户端。建议仅作为 2026 预印本相关趋势参考，不入短名单。
15. **可对应实验编号**：无直接可公平运行编号；仅可为 E3-2/E3-4 的“持久代理 vs 陈旧帧/重投影”机制讨论提供参考（需注明表示域不同）。
16. **与本文候选机制的重合事实**：重合 **C3-1**（持久客户端可渲染代理、视锥反馈、码率约束渐进传 tile、客户端本地渲染），部分重合 **C3-2**（按网络码率/离线延迟权衡质量），不重合 **C3-3** 地质结构约束与 C4 调度/公平；属 2026 预印本，非正式发表。
- **证据等级与核验限制**：**B**（arXiv 预印本完整稿已读相关章节；无正式出版/DOI；实验与实现细节部分未完全摘录）。

---

### CH3-11｜Balancing Synchronization and Sum Delay in Cloud Virtual Reality Applications

1. **标题、作者、年份、期刊或会议**：Shu-Kai Chen, Koushik Kar, Alhussein A. Abouzeid. *Proceedings of the 27th ACM International Symposium on Mobile Ad Hoc Networking and Computing (MobiHoc '26)*, 2026, pp. 401–410. DOI: `10.1145/3842721.3849654`（Crossref BibTeX 已核）。
2. **DOI、官方链接、公开全文链接**：官方：<https://doi.org/10.1145/3842721.3849654>；公开全文：ACM DL 页面（本次未取得开放 PDF，仅读到公开摘要/索引）。
3. **开源代码仓库及可用性**：未在摘要/检索中见到代码仓库；未读全文，无法确认。
4. **具体算法名称**：**BDO (Balanced Delay Optimization)** 问题及其求解：多用户交互式云 VR 中对每个用户在本地渲染与云端渲染间切换，约束云渲染用户数量；NP-hard；在“云快于本地”假设下识别子模情形与多项式可解无约束情形；对约束 NP-hard 情形给出基于最小 s-t 割的近似算法与可证明次优界，且在测试范围内 90Hz VR 帧预算内运行。
5. **研究问题及优化目标**：多用户云 VR 中“用户间同步延迟”与“总 motion-to-photon 时延”相互冲突；目标联合优化二者并决定哪些用户本地/云端渲染（受云端容量/云端用户数约束）。
6. **决策变量与输入信息**：据摘要：每个用户的本地/云端渲染二元切换决策；约束为云渲染用户数量；输入包括本地/云端渲染时延/速度、用户同步关系/时延、边缘/云资源容量；目标为同步延迟与总时延的联合（BDO）。目标函数/约束的显式数学形式未读全文，不能写出。
7. **核心公式、伪代码及原文定位**：仅有摘要；摘要给出 BDO 定义、NP-hard、子模条件、无约束多项式情形、约束情形的 min s-t cut 近似算法；**未读到具体公式/伪代码/定理细节，不能定位页码**。
8. **原文实验环境与数据集**：摘要称数值仿真与 Unity 原型实验验证，并进行非子模违规情形仿真；具体用户数、网络设置、硬件、场景/数据集未读到，不能填写。
9. **是否需要训练或额外硬件**：摘要未提训练；需要 Unity 原型与多用户 VR 实验环境（具体未读到）；若实现最小割算法本身不需要训练/特殊硬件，但原文原型需求未知。
10. **能否适配本项目体素体绘制管线（适配分析）**：与单个会话的“端侧代理 vs 云端精化”有概念邻近（本地/远程混合渲染），但原问题为**多用户云 VR 同步/时延**与用户级本地/云端分配，不涉及体素代理、体绘制质量、分辨率/采样、地质结构或资产驻留；本项目 E3 是单会话，E4 是任务级双 GPU；直接套用需要改变用户模型/渲染时间模型并新增内容代理，难以忠实保留原算法。
11. **能否适配本地双卡与 Mac 客户端（适配分析）**：原方法面向云 VR 用户分配，未做 GPU 任务放置/驻留/多卡负载；Mac 客户端/J0–J3 与体素管线未涉及；用最小割做“用户↔本地/云”映射到双卡需重新定义图结构与代价，超出原文。
12. **保留原算法所需的最小适配（适配分析）**：保留 BDO 的同步延迟+总时延联合目标、云用户数约束及 min s-t cut 近似；若适配本项目，需将“用户”映射为会话/请求，将云/本地渲染时间按实测标定；但原算法不含体素代理与质量档位，仍需额外定义，难以作为同条件 baseline。
13. **哪些适配会改变原算法本质（适配分析）**：从多用户 VR 会话级分配改成单用户/单任务请求调度；加入 GPU 驻留/加载/驱逐代价；加入代理/精帧质量权衡；改变同步约束；将 Unity 渲染时间换成体素 raycasting 时间且忽略用户同步；任意一项即改变问题本质。
14. **复现难度及主要阻断（适配分析）**：**高**。阻断：未获取全文/公式/图规模与实验设置；仅摘要无法重建 BDO 与最小割细节；多用户 VR 原型需要额外设备；与本题单会话/体素渲染域不匹配。不入短名单。
15. **可对应实验编号**：无直接对应实验编号（E3 为单会话；E4 为任务级双卡多租户）。仅可作为 C3-1“端云混合渲染”相关机制/概念对照，需注明多用户 VR 域与单一会话体绘制的差异。
16. **与本文候选机制的重合事实**：概念上涉及 **C3-1 的本地/云端混合渲染**，但其优化对象是同步延迟/总时延及云用户配额，不含体素代理/质量档位/结构约束/队列反馈；不能据摘要推断全文是否包含其他机制；不重合 C4-2/C4-3 已确认机制。
- **证据等级与核验限制**：**C**（DOI 题录已核；仅公开摘要；全文未获取）。

---

### CH3-12｜Approximate Ray-Casting Volume Rendering Based on Adaptive Sampling

1. **标题、作者、年份、期刊或会议**：Jing Han, Yuhang Lu, Shixiong Xu, Xiaohui Liang. *2025 International Conference on Virtual Reality and Visualization (ICVRV)*, 2025, pp. 276–281. DOI: `10.1109/ICVRV67992.2025.00055`（Crossref BibTeX 已核）。
2. **DOI、官方链接、公开全文链接**：官方：<https://doi.org/10.1109/ICVRV67992.2025.00055>；会议页：<https://www.computer.org/csdl/proceedings-article/icvrv/2025/562900a276/2eDrYYacBd6>；本次未取得全文/公开 PDF。
3. **开源代码仓库及可用性**：未见公开仓库；未读全文无法确认代码声明。
4. **具体算法名称**：题名为 **Approximate Ray-Casting Volume Rendering Based on Adaptive Sampling**；摘要/索引关键词显示其采用自适应采样、全局误差控制/误差预算、边界网格与双线性插值等（后者来自出版社索引关键词，非全文方法确认）。
5. **研究问题及优化目标**：实时高质量 VR/头显体绘制计算量高；摘要称现有自适应采样方法依赖低效三线性插值且缺乏全局误差控制，限制渲染效率；目标是提出近似光线投射自适应采样方法，面向 VR/HMD 实时高质量体绘制（具体优化目标/质量约束形式未读到）。
6. **决策变量与输入信息**：由摘要仅能确认涉及自适应采样决策与全局误差控制；具体决策变量（采样步长、块划分、误差界、分辨率等）、输入信息/约束未读到，不能编造。
7. **核心公式、伪代码及原文定位**：仅有摘要/索引；**未读到公式与伪代码，无法定位**（摘要提到全局误差控制、边界网格等；不延伸为公式）。
8. **原文实验环境与数据集**：未读到；摘要仅说明面向 VR/HMD 体绘制；硬件/数据集/对比方法/性能数字不可确认。
9. **是否需要训练或额外硬件**：摘要未提训练；应用语境为 VR/HMD GPU 渲染；具体硬件与是否仅 GPU 未知。
10. **能否适配本项目体素体绘制管线（适配分析）**：主题上直接对应“自适应质量/误差控制体绘制”，可作为 C3-2/C3-3（若原文结构相关）的潜在对照；但本项目在云端体素块管线、误差定义和交付/队列状态上需要重新接入；无全文无法确认其误差是否按块/保守边界以及是否含结构特征，不能假定。
11. **能否适配本地双卡与 Mac 客户端（适配分析）**：摘要针对 VR/HMD 本地渲染，未涉及服务器双卡/网络；接入本项目需改写为云端 raycasting 并把自适应采样输出用于端侧；若用于 Mac 端需 WebGL2/WebGPU 实现，未知。
12. **保留原算法所需的最小适配（适配分析）**：先获取全文；保留其“自适应采样 + 全局误差控制（及原文实际采用的数据结构/插值优化）”；将其接入本项目云端体素 raycasting 误差/质量预算控制；保持同体素/传递函数/分辨率口径；无原文无法给出细节性最小适配。
13. **哪些适配会改变原算法本质（适配分析）**：若加入地质类别约束、代理/精帧状态、队列反馈、多 GPU 驻留调度，均超出摘要所见范围（全文未读不能判断原文是否已有部分）；改变误差控制目标为图像 SSIM 或网络预算也会改变原方法。
14. **复现难度及主要阻断（适配分析）**：**高（当前不可复现）**。阻断：正文访问受阻，未获全文/公式/伪代码/实验；无代码；仅出版社摘要和索引关键词不足以实现并做公平复现；仅列为 C 级候选线索。
15. **可对应实验编号**：待全文获取后可评估 E3-2（自适应采样质量对照）/E3-4；当前证据不足以映射为正式基线。
16. **与本文候选机制的重合事实**：由摘要可确认与 **C3-2 部分（自适应采样质量/误差控制）** 相关；是否涉及代理/交付/队列/地质结构未知；`innovation_matrix.md` 未列该文；不能据摘要判定其与 C3-3 的关系。
- **证据等级与核验限制**：**C**（DOI 题录已核；仅有出版社摘要/索引片段；全文不可得，方法细节不可复现）。

---

## 3. 检索留痕：评估后未计入 12 篇候选的工作

> 以下不占候选名额、不参与短名单；列此以便研究综合者复核检索覆盖与纳排理由。

| 工作 | DOI/链接 | 核验程度 | 未计入候选理由 |
|---|---|---|---|
| 4DGCPro: Efficient Hierarchical 4D Gaussian Compression for Progressive Volumetric Video Streaming (Zheng et al., NeurIPS 2025, arXiv:2509.17513) | arXiv: <https://arxiv.org/abs/2509.17513>；代码 `MediaX-SJTU/4DGCPro`（GitHub API 核验存在） | 预印本完整 PDF 已读（B）；代码存在 | 4D Gaussian 体积视频分级压缩/渐进流式，渲染表示与数据域为动态 4DGS 视频，与静态地质体素体绘制差异过大；本项目无对应训练/4D 输入，公平复现需更换表示。可作相关趋势参考。 |
| Understanding 3D seismic data visualization with C++, OpenGL and GLSL (Naseer, Kazei, Li, Computers & Geosciences 2024, 191:105681) | DOI: <https://doi.org/10.1016/j.cageo.2024.105681> | DOI/题录核验；仅检索摘要/索引片段（C 级以下，未读全文） | 属地震 3D 可视化“hello world”式实现教学/工具介绍，非近期远程/自适应/调度算法；可作领域渲染流程参考，不构成办法对比基线。 |
| CH3-S3 · Fernández-Dasí et al. 2026 | [ACM 正文](https://doi.org/10.1145/3788851.3815052) | A，详见补检 | E3-6 浏览器测量参考。体视频表示与地质体素不同，维持筛除。 |

---

## 4. 首轮判断边界（补检新增项另列）

- 短名单只是“可复现性优先”的候选排序，不代表最终 baseline 或创新性判断；4 篇分别覆盖：VDI（远程渐进体渲染/端侧代理）、Bruder 2017（预测式质量调节）、Balanced Sampling 2015（采样-压缩-时延联合交付）、Decoupled Display 2021（显示解耦/延迟隐藏）。按任务书目标 3–5 篇，可由研究综合者从中选定额度。
- 首轮 2024–2026 年候选（DECODE 2025、Residency Octree 2024、RmdnCache 2025、FSVFG 2024、Reuse/Patch/Refresh 2026、3DGS Proxy 2026、BDO 2026、Approx Adaptive Sampling 2025）中，**Residency Octree、FSVFG、Reuse/Patch/Refresh、3DGS Proxy 与本项目核心约束的耦合度最高**，但受无代码/WebGPU 架构/全文付费/表示域限制，不能直接进入复现短名单；不得因为无法复现而断言它们没有相关机制。
- 与第三章候选机制重合事实详见各卡第 16 项及 `baseline_candidates.tsv`；所有“未见/未报告”均仅指本次已读证据范围。
