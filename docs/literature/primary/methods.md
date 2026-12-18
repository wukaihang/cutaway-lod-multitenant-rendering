# 五篇方法原文取证记录（R13、R14、R3、R1、R2）

> 访问日期：2026-12-17。只处理这五篇；不泛搜其余 32 条，不重抄首版题录。首版历史材料（`docs/literature/README.md`、`docs/literature/evidence_cards.md`、`manifests/literature/literature_main.tsv` 等）保持原样，本文件与其机读表 `manifests/literature/primary/methods.tsv` 为新增取证层。
>
> LIT-001 补证轮（同日）：按主稿 `docs/研究综合与证据审阅.md` 的分级口径核对 R14 正式发表状态，并补录 A5（LIT-BASELINE-001）已指明的算法步骤/参数来源/代码入口；R3、R2 复查新的合法全文入口。原访问日期、定位与受阻记录一律保留，不重抄首版题录。
>
> 分级口径：A＝正式全文＋元数据核验，方法可定位到章节/页码/式图；B＝实际读到公开完整稿相关方法并能定位，但版本关系有保留；C＝仅摘要或题录；D＝信息冲突或该细项无法确认。条目级 D 仅指该细项，不等于整篇论文失效。
>
> 状态词：**明确包含**＝原文直接写明；**明确排除**＝原文给出相反陈述或显式假设；**原文未报告**＝已读全文但未找到该机制；**未取得原文**＝仅摘要/元数据可得，不得据此断言缺失。

## 0. 优先报告：可能推翻 C3-2 / C4-2 的原文事实

1. **R13（B）**：作者扩展稿 §3 明言“we focus on achieving interactive, stable frame rates for a **single-node** volume rendering application”；核心模型是“execution time of the **upcoming frame**”，混合解析模型＋KRLS 预测每采样成本，两个用例为采样密度调节与多 GPU 负载分配（手稿 p.6–7、p.12–16，Fig. 1、式 (1)–(3)）。因此“预测＋分辨率/采样自适应＋多设备负载均衡”已作为绘制侧方法存在；C3-2/C4-1 的差异不能只建立在这些要素上。
2. **R13（B）反例细节**：文中确有“proxy geometry”，但它是空区间跳过的低分辨率包围几何（§4.2，手稿 p.9；§5.2，p.14），**不是端侧代理**。C3-1 若用“代理”作为差异点，必须区分绘制侧代理几何与端云协同中的端侧代理。
3. **R13（B）驻留前提**：§7.7（手稿 p.27）写明该方法“mandatory availability of the data on all devices to avoid costly transfers via the PCI-e bus”，即默认数据全设备常驻、不建模驱逐后重载。这与 C4-2 的驻留/迁移代价变量形成明确边界，而非相同机制。
4. **R14（B；本轮按主稿下调，原 A3 记录标 A）**：§4.1 与 §6 明确“all reported rendering times cover the rendering process only and exclude data loading costs”“volumes are fully pre-loaded into memory”，并把 data loading/caching 列为 future work；§5.2 的负载均衡是“rendering times collected a priori”＋LPT（式 (10)、Fig. 9），没有真实请求队列反馈。因此“体绘制耗时预测＋负载均衡”是既有工作，但不能据此说它已覆盖云端队列反馈或驱逐后重载。
5. **R14（B）版本事实**：v1（2025-01-21）PredNet 为 \(t_i^{pred}=\psi(X_i,\eta)\)，v2/v3（2025-12-04 / 2026-04-20）§3.4 式 (6) 改为 \(t_i^{pred}=\psi(X_i,\eta,\kappa)\)，显式加入传递函数向量 \(\kappa\)（§3.1 式 (5)）。若引用“传递函数作为预测量输入”，必须注明版本。
6. **R3（C，仅摘要片段）**：可公开读到的摘要片段明确写“Cloud-rendering backends schedule **render epochs** whose execution depends on both **asset availability and worker load**”，并讨论 cache-local 放置与 queueing/tail latency 的权衡、中心化调度器与两个 objective-specific actors。这直接触及 C4-2 的“决策粒度＋资源可用状态”，但因全文未取得，不能判定其是否计入驱逐后的未来重载，也不能判定 actor 的具体算法。
7. **R14 正式发表状态（补证轮新增；B 级理由）**：arXiv abs 页仅有 arXiv-issued DOI `10.48550/arXiv.2501.12119`，无 `journal-ref`、无 `Comments` 字段；Crossref 题名检索未命中 Yin/Gadirov/Kosinka/Frey 的 CGF 或其他期刊正式版；A5 记录 v3 PDF 页眉为“submitted to Computer Graphics Forum, 4/2026”（投稿标注，不等于录用/发表）。主稿 `docs/研究综合与证据审阅.md` 已按 B 级使用，本文件原 A 级据此下调；A 级须正式全文＋元数据，当前不满足，但不影响各方法事实定位。

> 研究验收注意　R13 多卡权重转录式在三卡及以上的归一性需逐字核对原文 §6.2 式 (3)。保持取证原始转录，禁止据此实现多卡公式或外推。此项不影响单卡预测和采样控制的取证。

## 1. R13 — Bruder / Frey / Ertl 2017

- **题名**：Prediction-Based Load Balancing and Resolution Tuning for Interactive Volume Raycasting
- **作者**：Valentin Bruder; Steffen Frey; Thomas Ertl
- **版本**：正式期刊 Visual Informatics 1(2):106–117, 2017；本次主稿为作者公开扩展稿（首页写 “Preprint submitted to Visual Informatics, September 8, 2017”），其 §1 自述为 SIGGRAPH ASIA 2016 短文 [2] *Real-time performance prediction and tuning for interactive volume raycasting* 的扩展版，新增多 GPU 负载均衡与图像空间分辨率调节。
- **DOI / 标识**：10.1016/j.visinf.2017.09.001；PII S2468502X1730030X。
- **直接链接**：作者扩展稿 https://freysn.github.io/papers/bruder_prediction_ext.pdf ；正式页 https://www.zjujournals.com/eng/CN/abstract/abstract24952.shtml ；DOI https://doi.org/10.1016/j.visinf.2017.09.001
- **访问日期**：2026-12-17
- **证据等级**：**B**（实际读到作者公开完整稿，章节/手稿页码/式图可定位；正式期刊 PDF 与作者稿未逐页比对）

| 核查项 | 状态 | 定位 | 可复核释义 / 引文 | 等级 |
|---|---|---|---|---|
| 预测对象：纯绘制还是服务全过程 | 明确包含（纯绘制） | §3，手稿 p.6–7；§5，p.12；§5.2 公式 \(t'=\frac{7\cdot(d_{back}-d_{front})}{\Delta}\cdot s\)，p.14；§8，p.28 | “on-line estimation of the **execution time of the upcoming frame**”；§3 “single-node volume rendering application”“user-defined frame rate”。预测对象是本地体光线投射下一帧执行时间，不含网络、排队、端云链路。 | B |
| 端侧代理 | 明确排除（端侧）；但含绘制侧代理几何 | §4.2，手稿 p.9；§5.2，p.14；§7.7，p.27 | “proxy geometry that is used for empty space skipping”；用于生成深度纹理与估算射线长度，运行于工作站/多 GPU；全文无 client/edge proxy 架构。不可把该 proxy geometry 等同于端侧代理。 | B |
| 传递函数 | 明确包含（输入与突变源，非被优化对象） | §3，手稿 p.6–7；§4.1，p.8–9；Fig. 1 | 传递函数改变 opacity histogram 与包围几何，触发深度重估；§3 “sudden large changes to the transfer function”下仍靠预测调节采样率。方法调的是步长/图像分辨率，不是改写传递函数。 | B |
| 真实队列反馈 | 原文未报告 | §3，手稿 p.7；§5.1，p.12–13；§7.7，p.27 | 有“measured values for the execution time t and the actual depth … during the actual raycast”回灌 KRLS 模型，这是帧耗时反馈，不是请求队列长度/等待时延反馈。全文未出现请求队列。 | B |
| 驻留转换（驱逐/重载） | 明确排除 | §7.7，手稿 p.27 | “mandatory availability of the data on all devices to avoid costly transfers via the PCI-e bus, so sufficient memory on all devices is required.”以全量常驻为前提，未建模驱逐、重载及其未来代价。 | B |

- **版本/同名核查**：正式期刊与作者扩展稿题名一致；早期会议短文题名不同，扩展内容已在 §1 列举。正式版 DOI/卷期页由 Crossref、浙大期刊页与 Stuttgart PUMA 一致给出；正式 PDF 链接（`ac.els-cdn.com/...S2468502X1730030X-main.pdf`）本次 HTTPS SSL 失败、HTTP 返回空文件，故未逐页比对两版。A5 记 `CH3-02`/`CH4-02` 与本文同源，仍未见公开仓库。
- **算法步骤/参数来源/代码入口（A5 LIT-BASELINE-001 §CH4-02 指明，B 级）**：解析帧时 §5.2 式 \(t_0=7\cdot(d_{back}-d_{front})/D\cdot s\)；每 GPU 独立 KRLS 在线学习（Dlib 实现，特征含视角/splat 体素尺寸/步长）；§6.1 式 (2) 分辨率调节采用线性外推＋二分 \(D\)，单帧阻尼 \(\Delta D\le 0.8D\)；§6.2 式 (3) 负载权重 \(\Lambda_i=(1-\zeta)/n+\zeta\cdot\frac{\prod_{j\ne i}s_j}{\sum_{k}s_k}\)（\(\zeta=0.5\)），8×8 像素 tile 按平均深度做 k-d 树划分/分配。目标帧率 30/40 FPS。参数来源为公开作者稿；代码入口：原文未给出公开仓库，A5 与本轮均未检索到。
- **仍需最小证据**：正式期刊 PDF 或出版社 HTML 全文，用于确认扩展稿与正式版在 §5/§6/§7.7 的表述一致。

## 2. R14 — Yin / Gadirov / Kosinka / Frey 2025–2026（ENTIRE）

- **题名**：ENTIRE: Learning-Based Volume Rendering Time Prediction
- **作者**：Zikai Yin; Hamid Gadirov; Jiří Kosinka; Steffen Frey（University of Groningen）
- **版本**：arXiv:2501.12119v1（2025-01-21）、v2（2025-12-04）、v3（2026-04-20，本次主稿）；补证轮复核仍未见期刊版 journal-ref/正式 DOI。A5 记 v3 PDF 页眉“submitted to Computer Graphics Forum, 4/2026”，仅为投稿标注。
- **DOI / 标识**：arXiv:2501.12119v3；arXiv DOI 10.48550/arXiv.2501.12119（注册标识，非期刊 DOI）。
- **直接链接**：https://arxiv.org/abs/2501.12119 ；主稿 https://arxiv.org/html/2501.12119v3 ；对照 https://arxiv.org/html/2501.12119v1 、https://arxiv.org/html/2501.12119v2 ；作者机构页公开 PDF https://www.cs.rug.nl/~jiri/papers/25YiGaKoFr.pdf （本轮抓取超时，A5 已据此读到完整稿）
- **访问日期**：2026-12-17
- **证据等级**：**B**（本轮按主稿下调，原 A3 记录标 A）。理由：实际读到公开完整预印本 v1/v2/v3 并能定位章节/公式/图表，但 arXiv abs 无 journal-ref/Comments、Crossref 题名检索未命中正式期刊版；A 级须正式全文＋元数据，当前不满足。方法事实定位与等级无关，均按 B 级可采信。

| 核查项 | 状态 | 定位 | 可复核释义 / 引文 | 等级 |
|---|---|---|---|---|
| 预测对象：纯绘制还是服务全过程 | 明确包含（纯绘制耗时） | §3.4 式 (6)、§4.1、§6；Tables 1–2 | “all reported rendering times cover the rendering process only and exclude data loading costs.”\(t_i^{pred}=\psi(X_i,\eta,\kappa)\) 输出为给定体数据特征、相机、传递函数下的单帧渲染时间；无网络/队列/客户端时延。 | B |
| 端侧代理 | 明确排除 | §4.1 Renderers；§5.1–5.2 | 实验环境为 RTX 3060 上的 CUDA raycaster、本地 ParaView、集群节点 CPU yt、V100 节点；文中无 proxy/client-side rendering 架构。“local”指本地 GPU，不是端侧代理。 | B |
| 传递函数 | 明确包含（v2/v3 为预测输入；v1 未纳入） | §3.1 式 (5)、§3.4 式 (6)、§5.1、Fig. 4/8、Algorithm 1 | v3：“\(\kappa=(c_0,w_0,h_0,\ldots)\)”并进入式 (6)；§5.1 用户调整 TF 造成渲染时间突变时据此调 ray step size。v1 式 (6) 为 \(\psi(X_i,\eta)\)，无 \(\kappa\)。TF 是输入/扰动源，不是被优化对象。 | B |
| 真实队列反馈 | 明确排除 | §5 引言；§5.2 式 (10)、Fig. 9；§6 | “the evaluation in Sec. 5.2 considers rendering times collected a priori”；384 个预生成任务用 LPT 做 \(\min_A\max_n\sum_{v\in A(n)}t(v)\)。无请求到达队列、队列长度反馈或排队等待预测。 | B |
| 驻留转换（驱逐/重载） | 明确排除 | §4.1 Data collection；§6 Discussion | “Each volume is fully loaded into memory … and only then is the next volume loaded”“current evaluation assumes volumes are fully pre-loaded into memory and data loading costs are excluded”“Extending ENTIRE to account for data loading and caching effects is a promising direction for future work.” | B |

- **版本/同名核查**：arXiv 三版题名与作者一致。v1 §2.4 预测式不含 TF；v2/v3 §3.4 式 (6) 含 TF；v3 §4.1/§6 更明确排除 data loading/caching。v2 页内出现 “Volume 45 Issue 3”，但 arXiv API 无 journal_ref/DOI，不能据此认定期刊正式版。补证轮：arXiv abs 页（v3，2026-04-20）无 journal-ref、无 Comments 字段，仅 arXiv-issued DOI；Crossref 题名检索（rows=5）未命中本组作者的 CGF/期刊正式版；A5 PDF 页眉为投稿标注。
- **算法步骤/参数来源/代码入口（A5 LIT-BASELINE-001 §CH4-03 指明，B 级）**：VolumeNet 3D 卷积对称自编码器（特征维 d=4，输入体统一重采样 128³）＋PredNet（MLP+SELU）；Fig. 4 将特征向量与渲染参数拼成 37 维输入；损失 §3.3 式 (7) \(L_{rec}=(1/n)\sum\|V_i-\hat V_i\|_2^2\)、式 (8) \(L_{pred}=(1/K)\sum\|t_k-\hat t_k\|_2^2\)；附录实现为 PyTorch/Adam/余弦退火/早停/梯度裁剪，VolumeNet 200 epochs（A100, batch=16, ~2.5 h）、PredNet 200 epochs（RTX 3060, ~5 min）；支持少样本微调。代码入口：正文未给出仓库，A5 未检索到公开代码；本轮亦未发现。参数来源为原文附录，非实测画像。
- **仍需最小证据**：若需“期刊正式版”口径，需给出 journal-ref 或出版社全文；本文方法判断对 v1/v3 均已复核，不构成阻断。

## 3. R3 — Zhao / Zhang / Hou / Yue / Huang 2026（FluidRender）

- **题名**：FluidRender: Synchronization-aware cooperative scheduling for cloud rendering services
- **作者**：Yaru Zhao; Xueyao Zhang; Shoulu Hou; Yi Yue; Yakun Huang
- **版本**：Journal of Network and Computer Applications 257:104607；OpenAlex/Semantic Scholar 在线日 2026-11-10，Crossref print 2027-01（在线优先与印刷卷期差异，非题名冲突）；PII S1084804526001827；DBLP `journals/jnca/ZhaoZHYH27`。
- **DOI / 标识**：10.1016/j.jnca.2026.104607
- **直接链接**：https://doi.org/10.1016/j.jnca.2026.104607 ；Elsevier 落地页 https://www.sciencedirect.com/science/article/pii/S1084804526001827 ；摘要片段 https://www.x-mol.com/paper/2121213231088545792 ；元数据 https://api.openalex.org/works/https://doi.org/10.1016/j.jnca.2026.104607
- **访问日期**：2026-12-17
- **证据等级**：**C**（题录与摘要片段可核；全文 closed access。逐项中的“无法确认”按 D 记）

| 核查项 | 状态 | 定位 | 可复核释义 / 引文 | 等级 |
|---|---|---|---|---|
| 决策粒度 | 明确包含（render epoch） | 公开摘要片段（X-MOL 索引页；访问 2026-12-17） | “Cloud-rendering backends schedule **render epochs** whose execution depends on both asset availability and worker load.”中心化调度器＋两个 objective-specific actors。粒度为渲染 epoch，不是逐帧端云档位选择。 | C |
| 资源可用状态 | 明确包含（资产可用性＋worker 负载） | 同上摘要片段 | “execution depends on both **asset availability and worker load**”；“Cache-local placement can reduce asset synchronization, but repeatedly favoring cache-rich workers may increase **queueing and tail latency**.”资源状态含缓存局部性/同步开销与负载/排队权衡。 | C |
| 是否计入驱逐后的未来重载 | 未取得原文（无法确认） | 无：全文未取得；摘要片段未提 eviction/reload/future reuse | 只能确认其关注 cache-local 与 load 的权衡；不能据此断言“有”或“没有”驱逐后未来重载项，更不能断言二元驻留状态。D 仅用于该细项的无法确认。 | D |

- **访问尝试与阻断**：DOI→linkinghub→ScienceDirect 文章页返回 403；Semantic Scholar 该 DOI 的 `abstract=null`、`isOpenAccess=false`；OpenAlex `oa_status=closed`、`any_repository_has_fulltext=false`；X-MOL `.com/.net` 页面仅 JS shell，但搜索索引保留上述摘要片段；按题名/作者检索未见预印本或作者全文。补证轮新增：X-MOL 重定向到 `x-mol.net/paper/article/...` 仍只返回 “You need to enable JavaScript to run this app.”；A5 记的另一索引 `m.booksci.cn/literature/149390430.htm` 返回“安全验证”JS 墙；OpenAlex 复核 `oa_status=closed`、`any_repository_has_fulltext=false`、`best_oa_location=null`、`locations_count=1`（仅出版版落地页，无 pdf_url）；Unpaywall API 两次请求均返回 422，未给出 OA 入口。无新的合法全文入口。
- **算法步骤/参数来源/代码入口（A5 §CH4-05 摘要级补录，C 级；未取得原文）**：摘要片段称 centralized scheduler＋两个 objective-specific actors；A5 记两策略共享 compute/cache/queue/network 信息，分别优化后端服务时延与放置后负载稳定性，先分别训练再联合优化；奖励定义、驱逐规则、模型结构与公式均待核，不得据片段补写。代码入口：未发现公开仓库，因未读全文不能确认是否有 artifact。参数来源：无（未取得原文）。
- **仍需最小证据**：Elsevier PDF 或作者 accepted manuscript；具体为状态/观测定义、两个 actor 的奖励或目标函数、以及是否出现驱逐后再加载的未来成本项。取得前停止重复检索。

## 4. R1 — Xie / Fang / Yao / Liu / Jia / Wu 2022

- **题名**：QoS-Aware Scheduling of Remote Rendering for Interactive Multimedia Applications in Edge Computing
- **作者**：Ruitao Xie; Junhong Fang; Junmei Yao; Kai Liu; Xiaohua Jia; Kaishun Wu
- **版本**：IEEE TPDS 33(12):3816–3832, 2022；作者主页 PDF 页眉含卷期页、DOI 与 2022 年版权，为正式出版版。
- **DOI / 标识**：10.1109/TPDS.2022.3172121
- **直接链接**：作者公开正式稿 https://rtxie.github.io/en/publication/22-tpds-qos-scheduling/22-TPDS-QoS-Scheduling.pdf ；DOI https://doi.org/10.1109/TPDS.2022.3172121
- **访问日期**：2026-12-17
- **证据等级**：**A**（正式全文、元数据与页码/公式/算法定位齐备）

| 核查项 | 状态 | 定位 | 可复核释义 / 引文 | 等级 |
|---|---|---|---|---|
| 公平单位 | 明确包含（按渲染任务 \(s_i\)，每任务服务一个交互应用/用户） | §5，p.3818；§6.2.1，p.3822–3823 | “Given n rendering tasks … maximize the minimum utility among them”；FRF 对每个 task 求 scheduling frequency，weighted max-min 公平向量 \(x\) 的分量即任务。不是按用户付费权重，也不是按帧/租户多级层次。 | A |
| 权重含义 | 明确包含（两类权重） | §5.1 式 (1)(6)–(8)，p.3818–3820；§5.3 式 (17)，p.3820；§6.2.1 式 (18)，p.3822；§6.2.2，p.3823；Table 2，p.3828 | ① 效用内权重 \(u_r,u_h,u_d\ge0,\sum=1\)，分别权衡分辨率/帧间隔/时延，配套惩罚参数 \(a_r,a_h,a_d\)；\(f=0.25\) 为帧间隔 RSD 惩罚权重。② FRF 的加权 max-min 权重是每个任务的 **最低帧率 \(f_i^{min}\)**（式 (18) 后：“xi’s weight is fi min”），不是任意重要性权重。 | A |
| 实际任务类型及截止 | 明确包含 | §3/§4.1，p.3817–3818；§7.1–7.2.3，p.3826–3827；§8，p.3827 | 任务为边缘服务器上共 GPU 的交互 3D 渲染（VR/云游戏类），命令流到达率高于 \(f^{min}\)；QoS 为 \(r^{min}\)、\(h^{max}=1/f^{min}\)、\(d^{max}\)（式 (35)–(37)，中位 40 ms）。无逐作业 deadline 调度；“deadline”仅作为 SRTF 基线的“最大可容忍帧间隔”定义。仿真用 Unity/GTX 1060 trace、2–4 个任务、120 s。 | A |
| 覆盖 | 明确包含 | §5.1 式 (2)，p.3818–3819；§8.1.2，p.3827 | 效用只对“用户成功收到的帧”取平均（\(r_{ijk}=1\) 表示帧成功送达，否则 0，不计入 \(\hat O_i\)）；覆盖率式指标为 50 个仿真案例中满足 (4b)–(4d) 的 QoS-SAT 比例。 | A |
| 失效处理 | 明确包含 | §3，p.3817；§5，p.3818；§5.1，p.3818–3819 | “previous states can be discarded if their frames cannot be rendered in time”“only processes the latest rendering command which overrides any previous unprocessed commands”；若 \(o_{ik}\) 在 \(o_{i,k+1}\) 到达前未开始执行则被丢弃。编码/传输拥塞导致丢帧不计效用，但文中未建模超时重传或缓存失效。 | A |

- **版本/同名核查**：出版社页被机器人验证拦截，但作者主页提供带 IEEE 页眉、DOI 与卷期页的正式 PDF；路径名 `22-TPDS-QoS-Scheduling` 与题录一致。未发现同名异版。
- **算法步骤/参数来源/代码入口（A5 LIT-BASELINE-001 §CH4-01 指明，A 级）**：核心两算法 RA（Resolution Adjustment）与 FRF（Frame Rate Fair），基于 QoS-constrained max-min utility。§4.1 式 (1)、§5.1 式 (6) \(u(x)=1-e^{1-x}\ (x\ge1)\) 与 \(\log x-a\ (x<1)\)、式 (12)–(14) 惩罚项 \(a\) 选取；§4/§5 式 (15)–(19) 帧间隔 RSD 惩罚、长期帧率 \(x_i=(1-\beta)\bar f_i+\beta f_i\) 与 \(Q_i=f_i/\min_{k:f_k>0}f_k\)；§6 式 (27)–(28) FRF 条件，§6.1 RA 解析启发式、§6.2 FRF 调度，原文给算法流程/表格而非独立伪代码图。分辨率候选 1920×1080/2560×1440/3072×1728/3840×2160；带宽 trace 10/20/30 Mbps。参数来源为正式原文；代码入口：原文未给仓库，A5 未检索到公开代码/仿真脚本。
- **仍需最小证据**：无阻断。若需核对出版社在线版排版，可用机构订阅访问 IEEE Xplore document 9767696。

## 5. R2 — Li / Pan / Liu / Meng 2025

- **题名**：A Fair and Efficient Resource Allocation Algorithm for Cloud Rendering Jobs
- **作者**：Xiulin Li; Li Pan; Shijun Liu; Xiangxu Meng
- **版本**：IEEE Transactions on Services Computing 18(4):1869–1880, 2025；closed access；无公开预印本。
- **DOI / 标识**：10.1109/TSC.2025.3570847
- **直接链接**：DOI https://doi.org/10.1109/TSC.2025.3570847 ；IEEE Xplore https://ieeexplore.ieee.org/document/11005961/ ；Computer Society CSDL https://www.computer.org/csdl/journal/sc/2025/04/11005961/26LlAHNa8ZW ；摘要（Semantic Scholar API） https://api.semanticscholar.org/graph/v1/paper/DOI:10.1109/TSC.2025.3570847?fields=title,abstract,authors,year,venue,externalIds
- **访问日期**：2026-12-17
- **证据等级**：**C**（题录＋完整公开摘要；无全文）

| 核查项 | 状态 | 定位 | 可复核释义 / 引文 | 等级 |
|---|---|---|---|---|
| 公平单位 | 明确包含（rendering jobs） | 公开摘要（Semantic Scholar API，逐字） | “allocate resources to **rendering jobs**”；“the execution speed of a **rendering job** should be proportional to its weight determined by users’ SLAs.”公平单位为作业，不是帧/租户分层。 | C |
| 权重含义 | 明确包含（由用户 SLA 决定） | 同上摘要 | “a rigorous definition of **weighted acceleration ratio fairness** … execution speed … proportional to its weight determined by users’ SLAs.”即权重来自用户 SLA 的性能要求；摘要未给出权重公式，也未说明是否含报酬或工作量。 | C |
| 实际任务类型及截止 | 部分明确（任务类型 C；截止 D） | 同上摘要 | 摘要仅确认“rendering service applications”“real rendering application workloads”；在线/离线、作业到达与 deadline/SLA 时限建模均未取得原文，不能确认。 | C / D |
| 覆盖 | 未取得原文（无法确认） | 无：全文未取得，摘要未提及 | 无法判断是否存在按时覆盖比例、SLA 达成率或类似 QoS-SAT 指标。D 仅用于该细项。 | D |
| 失效处理 | 未取得原文（无法确认） | 无：全文未取得，摘要未提及 | 无法判断过期作业/帧、重传或缓存失效如何处理。首版 v0.1 的“无驻留/迁移”仍未被原文证实或否定。 | D |

- **版本/同名核查**：DOI、DBLP、Crossref、OpenAlex、Semantic Scholar 的题名/作者/卷期一致；未发现同名异版。检索到的 CN115333962A 是同组相关专利（加权加速比公平），**不是本文**，不作为论文方法证据。补证轮 Semantic Scholar 完整摘要新增可定位事实：“propose a fair and efficient resource allocation algorithm with **relaxing fairness in resource competitive and non-competitive situations separately**”——即公平准则在资源竞争/非竞争情形下分别松弛以提升效率；仍属摘要级 C，不据此写数学式。
- **访问尝试与阻断**：DOI→IEEE Xplore 与 CSDL 页面均为 JavaScript/机器人验证墙，静态 HTML 无摘要与 PDF 链接；DBLP/OpenAIRE 标 closed access；Semantic Scholar 给出逐字摘要但 `isOpenAccess=false`；OpenAlex `any_repository_has_fulltext=false`；按“weighted acceleration ratio fairness”与作者检索未见预印本。补证轮新增：Semantic Scholar API 复核 `openAccessPdf.url` 为空；OpenAlex 复核 `oa_status=closed`、`any_repository_has_fulltext=false`、`best_oa_location=null`、`locations_count=1`（仅 DOI 落地页，无 pdf_url）、publication_date 2025-05-16；Unpaywall API 请求返回 422；A5 §CH4-08 记 ResearchGate 题录页亦无可读正文。无新的合法全文入口。
- **算法步骤/参数来源/代码入口（A5 §CH4-08 摘要级补录，C 级；未取得原文）**：原则为 weighted acceleration ratio fairness（执行加速比∝SLA 权重）＋资源竞争/非竞争情形下分别松弛公平；决策变量/资源类型/时隙未读全文不能确定，公式与伪代码无法定位。代码入口：未发现公开仓库。参数来源：无（未取得原文）；不得用 Jain 指数替代其公平定义。
- **仍需最小证据**：IEEE PDF 或作者全文；具体为作业模型（离线批次或在线到达）、SLA 权重公式、是否有 deadline/覆盖指标、过期或失效作业处理。取得前停止重复检索。

## 6. 写入边界与未采信项

- 未据摘要断言 R2/R3 缺少某机制；未把首版 B 级（仅摘要）当作已读全文。
- 未评价“首次提出”或新颖性结论；只登记可复核事实与证据等级，供研究负责人判断。
- R13 正式版与作者扩展稿未逐页比对、R3/R2 全文未取得，均已明示未完成原文核验。
- R14 原 A3 记录标 A，本轮按主稿下调为 B（预印本，无 journal-ref/正式 DOI）；该下调只改证据等级，不改任何方法事实定位。A5 提供的算法步骤/参数来自其已读原文，本轮仅补录，不把示例耗时或默认参数写入实测画像。
- 补证轮未运行任何实验、未占用 GPU、未改动研究主稿/分章方案/先导计划/决策记录或原始审计；服务器占位工具未纳入依赖。
