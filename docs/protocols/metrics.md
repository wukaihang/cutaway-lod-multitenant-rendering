# DELEGATE-ENG-004 计时、终态与统计字段字典（docs/protocols/metrics.md）

> [P-1 至 P-4](../顶层设计待办.md) 已用 CPU 合成事件回归。B4 的运行级窗口统计仍待独立验收。

> 任务 DELEGATE-ENG-004 · 实现包 `src/metrics`。只定义字段与口径，不登记任何实验数值。
> 依据：`docs/实验顶层设计.md` §8.1–§8.4；终态守恒与时钟语义见 `protocol.md`。

## 1 计时端点字段字典

| 指标 | 起点事件 | 终点事件 | 时钟域 | 代理/跨机说明 |
|---|---|---|---|---|
| `L_srv` | `SERVER_ARRIVAL` | `SERVER_ENCODE_DONE` | server 单调 | 主终点为编码完成；`SERVER_DATA_READY` 仅为交付格式/RGB 就绪分项 |
| `L_first` | 本输入的 `CLIENT_INPUT` | 首次合格呈现（`CLIENT_PROXY_QUALIFIED` / `CLIENT_FINE_PRESENTED`） | client proxy | 可来自代理或合格精帧；`is_proxy=True`；候选须与输入时钟可比 |
| `L_fine` | 对应输入的 `CLIENT_INPUT` | `CLIENT_FINE_PRESENTED` | client proxy | 仅合格云端精帧；代理不计 |
| `L_conv` | 末次 `CLIENT_INPUT` | `CLIENT_CONVERGED` | client proxy | 停止交互后稳定窗口达标 |
| `W` | `SERVER_ARRIVAL` | `SERVER_QUEUE_EXIT` | server 单调 | 排队等待，与服务时间分离 |
| `S` | `SERVER_QUEUE_EXIT` | `SERVER_ENCODE_DONE` | server 单调 | 实际服务时间，终点与 `L_srv` 一致 |

`compute_latencies(events, request_id=None, *, input_key=None)` 返回 `LatencyReport`，每项 `Latency` 字段：`name`、`value_seconds`（不可算为 `None`）、`status`（`ok` / `missing_event` / `clock_incomparable`）、`level`（`monotonic`/`proxy`/`wall`/`logical`）、`is_proxy`、`note`、`start_event_id`、`end_event_id`。三项端侧时延使用不同终点事件，互不依赖，可独立计算。

浏览器呈现代理事件只能报告软件呈现语义，`is_proxy=True`，不得推断物理显示时间；`L_first` 的所有候选终点应先按输入身份匹配并经 `clock_difference` 过滤，跨主机或跨时钟域事件不会阻塞同域候选，也不会被直接相减。`SERVER_ENCODE_DONE` 与 `CLIENT_FINE_PRESENTED` 禁止相减。

传整次运行，以会话内递增的 `input_seq` 定位末次输入，乱序回放不改变结果。多输入指定 `input_key=(session_id, input_seq)` 或请求 ID，同输入多请求逐个指定 `request_id`，否则抛出 `ValueError`。`subevent_durations` 接受同样的选择参数。指定请求仍保留对应输入及无请求代理。重复输入、重复云到达、请求跨输入复用和事件 ID 冲突均拒绝汇总。

合格事件由生产者完成状态和质量核验后发出。`qualified=false`、代理冒充精帧或精帧标为非精帧时排除。按同主机、同域、同端点、非负差取最早合格呈现。`CLIENT_VALID_FIRST.payload.source_event_id` 须回指该原始事件，标记本身不计时也不计覆盖。旧标记缺引用或不可比在 `note` 标明。`CLIENT_CONVERGED` 仅末次输入、未被标为不合格且 `payload.stable` 和 `payload.target_met` 均为 true 时计时。稳定窗口由 B2 按预注册条件判定，未给证据按缺测。逻辑时钟只排序，墙钟不自动取得跨机可比性。

## 2 流水线逐项字段

`subevent_durations` 仅报告已有相邻端点，覆盖到达、出队、绘制、读回、编码、交付就绪、下行接收、解码、校验、合成和精帧呈现。缺少独立端点时不得拆算预览、上行或加载。逐项记录端点和请求关联；离线图像核验与额外写盘移出计时，在线校验保留。`SERVER_DATA_READY` 排在 `SERVER_ENCODE_DONE` 之后，只作为分项，不替代主终点。

## 3 终态与吞吐字段

| 字段 | 定义 | 零分母 |
|---|---|---|
| `terminal_counts()["ontime"/"late"/"expired"/"superseded"/"rejected"/"failed"]` | 六类互斥云端请求终态计数；代理来源终态被排除 | — |
| `counts["arrival"]` | 六类和，仅在对账通过后等于真实到达数 | — |
| `counts["proxy_only"]` | 代理来源终态数，单列不入守恒 | — |
| `proxy_terminal_count(records)` | 同上，独立读取接口 | — |
| `ontime_rate` | `N_ontime / N_arrival` | 到达为 0 返回 `None` |
| `goodput(counts, window_seconds, proxy_feedback=False)` | 窗口内按时有效请求 / 窗口长度 | 窗口 ≤0 或 `proxy_feedback=True` 返回 `None` |

`terminal_counts` 遇重复云终态抛出 `ValueError`。纯代理反馈不计入云端精帧吞吐；`detail.is_proxy` / `detail.source=proxy` / `detail.feedback_source=proxy` 的终态只进 `proxy_only`。端侧按外部输入另记反馈覆盖与精帧覆盖。终态不互斥、无对应到达、重复到达或遗漏终态由 `reconcile()` 报违规/pending，守恒不成立时拒绝强结论；`status=window_open` 仅表示观测窗口未闭合，不是协议违规。

## 4 输入覆盖字段

`input_coverage(events)` 返回 `InputCoverage`，以 `(session_id, input_seq)` 为输入身份：

| 字段 | 口径 |
|---|---|
| `inputs` | `CLIENT_INPUT` 的不同输入身份数；缺反馈、缺云端请求的输入仍留在分母 |
| `valid_first_hits` | 有可比合格代理或精帧呈现的输入数 |
| `fine_hits` | 有可比合格 `CLIENT_FINE_PRESENTED` 的输入数；代理不计 |
| `proxy_only_hits` | 有代理呈现但无合格精帧的输入数 |
| `cloud_request_hits` | 有 `UPLINK_SENT` / `SERVER_ARRIVAL` 的输入数 |
| `cloud_fine_done_hits` | 有 `SERVER_ENCODE_DONE` 的输入数；纯代理不可能产生该事件 |
| `valid_first_coverage` / `fine_coverage` / `cloud_request_coverage` / `cloud_fine_done_coverage` | 对应命中数 / `inputs`；`inputs=0` 返回 `None` |

分母是外部输入，不是云端请求数；少发云端请求不会通过缩小分母造成虚假改善。纯代理不计云端完成，云端完成以服务端编码完成事件为准。

## 5 质量、资源与公平字段

| 类别 | 字段 | 口径 |
|---|---|---|
| 图像保真 | `psnr, ssim, abs_error` | 与固定参考图同视角/传递函数/剖切/尺寸比较 |
| 几何与边界 | `boundary_f1, boundary_distance_quantiles, slice_misalignment` | 需可信边界参考；单位与容差冻结 |
| 属性语义 | `category_accuracy, per_class_iou, minority_retention` | D4/D6 及核验后 D5 分区；类别不得插值 |
| 开销 | `init_bytes, bytes_per_session, gpu_time_per_valid_fine, client_cpu_gpu` | 单位会话/有效精帧口径 |
| 负载 | `U_g, util_mean, util_peak, queue_len, residency_hit, load, evict, reload, transfer_state_ms, mem_peak, sched_overhead` | 双卡以真实繁忙区间并集占比为准 |
| 公平 | `per_tenant_ontime, service_ratio, jain_index, worst_tenant_ontime, zero_delivery_sessions, longest_streak, recovery_time` | 等权与加权分表 |

`jain_index(values)` 对全零或空返回 `None`，有需求零交付租户必须保留；所有服务量为零时 Jain 未定义。上述字段仅登记结构与单位，本次不填任何数值。

## 6 统计纪律字段

`run_id, session_id, seed, pairing_block, initial_state, link_profile, hardware_config, repetition_index` 用于配对与独立重复。连续帧只作运行内分布，不作独立重复；先导每格至少三次独立重复；分位数运行内计算后做配对差，跨场景等权取中位数；区间按独立运行或配对块 bootstrap 95% CI。失败、无效原因、重测记录与负结果均保留，不按算法表现筛除样本。输入不足时指标返回 `None` 并说明原因，不以默认值填补。

## 7 缺失与不可比规则

1. 缺起点或终点：`status=missing_event`，`value_seconds=None`，`note` 指明缺失项。
2. 时钟域/主机/端点不一致或负时长：`status=clock_incomparable`，不跨端相减；`L_first` 候选先过滤再选择。
3. 浏览器代理：可计算但 `is_proxy=True`，只作软件呈现代理时延。
4. 零分母：按时率、吞吐、Jain、覆盖率均返回 `None`。
5. 未知终态、重复终态、无到达终态、终态多于到达、重复到达：`reconcile()` 判定守恒失败；已闭合窗口遗漏终态为 `status=missing_terminal`，未闭合窗口为 `status=window_open`。

## 8 离线核验报告结构

`python3 -B -m src.protocol.selftest --offline` 输出逐项 `PASS/FAIL` 与 `N/M passed`，覆盖：六项时延独立计算与编码终点、代理时钟标注、三类状态标识与替换决策、六终态对账与五种对账场景、错误请求/跨会话/过期/未来版本/假精化反例、合法代理→精帧、流式日志回读、输入覆盖与代理隔离、计数器零分母。`python3 -B -m src.protocol.offline_selftest` 是不 import 渲染后端的独立 CPU 入口。A2-R 的共用事件与下游调用点见 [协议 §13](protocol.md#13-a2-r-交接与共用夹具)。

## 9 下游需读取的 ID 与事件字段

- `event_id`：唯一事件键，冲突报警并回溯 `start_event_id` / `end_event_id`。
- `(session_id, input_seq)`：输入身份，用于覆盖率分母与跨会话隔离。
- `request_id`：请求身份，用于到达、反馈、终态联查；同一请求可有多个反馈。
- `version.session_id/input_seq/state_generation`：结果有效性；不得与未来版本或跨会话反馈混用。
- `payload.payload_sha256` 与 `FeedbackRecord.payload_sha256`：内容一致性核查。
- `payload.source/proxy_level/cloud_tier/quality`：判定首帧来自代理还是精帧，以及是否达到 `K_q`。
- `timestamp.domain/endpoint/host/note/cross_machine_comparable`：判断能否作差及结果级别。
