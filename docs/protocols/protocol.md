# DELEGATE-ENG-004 统一渲染、计时与日志协议（docs/protocols/protocol.md）

> [A2-R](../顶层设计待办.md) 已在 CPU 合成事件上回归。下游接入与真实设备计时仍待独立验收。

> 任务 DELEGATE-ENG-004 · 2026-12-17 · 实现包 `src/protocol`、`src/render`、`src/metrics`。
> 依据：`docs/实验顶层设计.md` §3.2、§6.1、§8.1–§8.2；资产事实以 `docs/audit/`、`manifests/audit/dataset_audit.tsv` 为准；数据接口以 `src/data/`、`docs/protocols/data.md` 为准。
> 本文件只定义**接口与规则**，不登记任何实验数值。实现仅用 Python 标准库，未联网、未装依赖、未操作 GPU、未读取原始体数据、未运行正式或先导实验。

## 0 范围与硬约束

- 云端就绪与客户端呈现严格分离：`SERVER_ENCODE_DONE` 是主实验服务端终点，`SERVER_DATA_READY` 仅为交付格式/RGB 就绪分项；屏幕呈现由端侧事件单独记录。
- 不假定耗时、不引入未来信息：所有时间戳来自注入的 `ClockSource`；在线判定只使用 `K_s/K_v/K_q` 与已发生事件。
- 同一请求 ID 的到达是**多重集**：必须逐次登记终态，禁止提前转集合后宣称守恒。
- 只允许 CPU 小型合成样本做功能校验：`python3 -B -m src.protocol.selftest --offline` 或 `python3 -B -m src.protocol.offline_selftest`；不产生实验数值。
- 文件写入仅限 `src/render/`、`src/protocol/`、`src/metrics/`、`manifests/schemas/`、本目录两份文档；不修改审计文件、v0.1 备份、分析器或客户端源码。

## 1 包接口总览

```python
from src.protocol import (
    ClockDomain, Endpoint, Timestamp, ClockSource, HostClockSource,
    ManualClockSource, clock_difference,
    SceneState, RequestVersion, QualityState, ProxyLevel, canonical_json, proxy_rank,
    Event, EventKind, EventFactory, make_event_id,
    RenderRequest, FeedbackRecord,
    TerminalState, TERMINAL_STATES, FAILURE_REASONS,
    TerminalRecord, ReconciliationReport, reconcile,
    Decision, ReplacementDecision, decide_replacement, replay_feedback,
    EventLogWriter, EventLogReader,
)
from src.metrics import (
    EventSink, NullSink, ListSink, WriterSink, measure,
    Latency, LatencyReport, compute_latencies, subevent_durations,
    InputCoverage, input_coverage, proxy_terminal_count,
    terminal_counts, ontime_rate, goodput, jain_index,
    METRIC_EVENT_KINDS,
)
```

## 2 身份分层与时钟模型

| 层次 | 标识 | 职责 |
|---|---|---|
| 输入 | `(session_id, input_seq)` | 外部交互输入；未产生云端请求也必须记录 |
| 请求 | `request_id` | 一次云端渲染服务请求；可与多个反馈关联 |
| 版本 | `(session_id, input_seq, state_generation)` | `K_v`，判定结果是否仍有效 |
| 反馈 | `request_id + version + quality + payload_sha256 + produced_at + is_proxy/explicit_refinement` | 可替换当前呈现的候选结果；`session_id/input_seq` 显式派生自版本 |

`FeedbackRecord` 的 `session_id/input_seq` 默认从 `version` 派生，若显式给出则必须与版本一致。`decide_replacement` 依次检查：请求身份、会话、版本、场景、质量、当前呈现；四层身份不可互相替代。

| 时间字段 | 含义 | 约束 |
|---|---|---|
| `value` | 时钟读数 | 作差只在同域、同主机、同端点时进行 |
| `domain` | `host_monotonic` / `host_wall` / `browser_proxy` / `logical` | 浏览器调度事件只能用 `browser_proxy` |
| `endpoint` | `client` / `server` | 两类端点分离，不混用 |
| `host` | 产生端主机标识 | 跨机分项需另附同步记录与误差范围，否则拒绝相减 |
| `note` | 同步/代理语义说明 | `browser_proxy` 必须注明“软件呈现代理，非物理显示时间” |
| `cross_machine_comparable` | 跨机可比标记 | 当前结构不含同步证据，固定为 false |

`clock_difference(a, b)` 返回 `(allowed, note, level)`，`level ∈ {monotonic, proxy, wall, logical}`。`browser_proxy` 之差标注 `is_proxy=True`，仅报告软件呈现代理时延，不推断物理显示时间；`host_wall` 跨主机/跨端点比较必须登记同步与误差范围，否则判不可比。当前接口拒绝所有跨机、跨端点、逻辑序号与负时长作差。物理时钟读数单位为秒。

## 3 事件时序图

```mermaid
sequenceDiagram
    participant C as 客户端(proxy时钟)
    participant S as 云端(单调时钟)
    C->>C: CLIENT_INPUT (输入起点)
    C->>C: CLIENT_PROXY_PRESENTED / CLIENT_PROXY_QUALIFIED
    Note over C: 首次有效反馈 = 最早合格代理或合格精帧
    C->>S: UPLINK_SENT / SERVER_ARRIVAL
    S->>S: SERVER_QUEUE_EXIT (W 终点)
    S->>S: SERVER_RENDER_START / SERVER_RENDER_DONE
    S->>S: SERVER_READBACK_DONE
    S->>S: SERVER_ENCODE_DONE (L_srv/S 主终点)
    S->>S: SERVER_DATA_READY (交付格式就绪分项)
    S->>C: DOWNLINK_RECV
    C->>C: CLIENT_DECODE_DONE / CLIENT_VALIDATED / CLIENT_COMPOSED
    C->>C: CLIENT_FINE_PRESENTED (L_fine 终点)
    C->>C: CLIENT_CONVERGED (L_conv 终点，末次输入起算)
```

`SERVER_ENCODE_DONE` 与 `CLIENT_FINE_PRESENTED` 分属不同端点，禁止相减求“端到端时延”；跨机分项须以单独的同步记录衔接。

## 4 三个状态标识与替换规则

| 标识 | 字段 | 判定职责 |
|---|---|---|
| `SceneState` (K_s) | `data_version, field, camera, clipping, transfer_function_id, layout, view_set` | 内容是否匹配；`signature()` 稳定序列化 |
| `RequestVersion` (K_v) | `session_id, input_seq, state_generation` | 结果是否仍有效；`compare()` 区分 newer/older/equal/incomparable |
| `QualityState` (K_q) | `proxy_level, width, height, sample_step, encode_tier, is_fine` | 是否达最低要求、是否允许精化；`rank()` / `meets()` |

固定检查顺序与拒绝决策：

1. `request_id` 不匹配 → `reject_request_mismatch`（错误请求）。
2. 跨会话或版本会话不一致 → `reject_session_mismatch`。
3. 版本早于请求 → `reject_version_degraded`（过期）；版本晚于请求 → `reject_version_not_current`（未来版本不对应当前输入）；版本不可比 → `reject_session_mismatch`；版本相等但显式 `input_seq` 不一致 → `reject_version_not_current`。
4. `K_s` 签名不匹配 → `reject_scene_mismatch`。
5. 低于最低质量 → `reject_quality_below_min`；`explicit_refinement=True` 但帧非精帧 → `reject_unjustified_regression`。
6. 候选与当前呈现跨会话不可比时拒绝覆盖。同版显式精化须严格提高 rank，带代理来源的精帧也拒绝。同版本质量 rank 下降 → `reject_unjustified_regression`，**不论是否标记 `explicit_refinement`**；合法代理→精帧因 rank 上升被 `accept`。

`explicit_refinement` 只是意图标记，不能独自豁免 `K_q`。`replay_feedback()` 按到达顺序回放，过期版本、未来版本、错请求、跨会话与错帧一律拒绝覆盖。

## 5 六类互斥终态与对账

`TerminalState`：`ontime`、`late`、`expired`、`superseded`、`rejected`、`failed`。守恒式：

```
N_arrival = N_ontime + N_late + N_expired + N_superseded + N_rejected + N_failed
```

`reconcile(arrival_ids, records, *, window_closed=True)` 按 `request_id` **多重集**计数，不提前转集合：

- 每次到达必须恰有一条对应终态；重复到达只有一条终态时报告 `到达重复` 并保留未匹配 `pending`。
- 重复终态报告 `终态不互斥`，六类计数逐条累加，不用后到记录覆盖先到记录。
- 无对应到达的终态报告 `终态无对应到达`；终态多于到达报告 `终态多于到达`。
- `window_closed=True`（默认）表示调用方声明窗口已排空，此时 `pending` 的 `status=missing_terminal`；`window_closed=False` 表示未闭合窗口，`status=window_open`，`pending` 是预期状态且不产生协议违规。
- 只有窗口已闭合、`violations` 为空、`pending` 为空且计数相加等于到达次数时，`conserved=True`、`status=conserved`。
- 代理来源按 `is_proxy=true`、`source=proxy`、`feedback_source=proxy` 任一命中单列为 `proxy_only`，不得抵消到达。报告额外给出 `arrival_counts`、`terminal_counts_by_request`、`window_closed`、`status`；下游必须传**到达列表**而非集合，否则重复到达在入口已被抹掉。

失败细分原因见 `FAILURE_REASONS`（含 `deadline_missed`、`quality_below_min`、`capacity_infeasible` 等），待标定的原因不得臆造数值。

## 6 字段字典

| 对象 | 关键字段 | 说明 |
|---|---|---|
| `Timestamp` | `value, domain, endpoint, host, note, cross_machine_comparable` | 注明产生端、时钟、跨机可比性 |
| `Event` | `event_id, kind, timestamp, request_id, session_id, input_seq, scope, payload` | JSONL 单行；`from_dict` 可逆；`event_id` 是唯一事件键 |
| `EventKind` | 端侧/传输/云侧共 18 类 | 见 §3 时序图；`METRIC_EVENT_KINDS` 给出指标消费子集 |
| `RenderRequest` | `request_id, session_id, input_seq, tenant_id, scene_state, version, min_quality, target_quality, interaction_phase, created_at, deadline, deadline_clock, arrival, service_hint` | `service_hint` 不得含未来耗时 |
| `FeedbackRecord` | `request_id, session_id, input_seq, scene_state, version, quality, payload_sha256, produced_at, is_proxy, explicit_refinement, detail` | `session_id/input_seq` 默认派生自版本；`scene_signature` 派生自 K_s |
| `TerminalRecord` | `request_id, session_id, input_seq, state, reason, observed_at, detail` | 一项到达仅一条云端终态；代理终态在 `detail` 标记并单独登记 |
| `ReconciliationReport` | `counts, violations, pending, conserved, arrival_counts, terminal_counts_by_request, window_closed, status` | 见 §5 |
| `BackendDescriptor` | `name, version, coordinate_convention, camera_space, sampling, transfer_function, null_handling, reference_output, verified_on_gpu, offline_only, unverified_dependencies` | 冻结条件与未验证依赖 |
| `VolumeAccessor` | `array, spacing_zyx, field_mask, asset_id, field_name, field_kind` | ZYX 体数组 + 字段掩码 + 间距 |
| `RawFrame` / `RenderOutput` | `rows/width/height`；`png_bytes/sha256/quality/scene_signature/version_key/produced_at` | PNG 无损主交付 |
| `Latency` / `LatencyReport` | `name, value_seconds, status, level, is_proxy, note, start_event_id, end_event_id` | 见 `metrics.md` |
| `InputCoverage` | `inputs, valid_first_hits, fine_hits, proxy_only_hits, cloud_request_hits, cloud_fine_done_hits, *_coverage` | 见 `metrics.md` |

下游联查顺序：按运行检查 `event_id` 唯一性，重复须报警并保留原始记录，禁止静默去重；用 `(session_id, input_seq)` 把 `CLIENT_INPUT` 与反馈/云端事件对齐；用 `request_id` 把到达、反馈与终态对齐；用 `payload.payload_sha256` 与反馈的 `payload_sha256` 核对内容；用 `start_event_id/end_event_id` 回溯计时端点。

## 7 PNG 交付与后端适配

`encode_png_rgb()` 用标准库 `zlib`/`struct` 生成 8-bit RGB PNG（IHDR/IDAT/IEND + CRC），`png_info()` 离线读取头校验。主表为 PNG 无损、可靠有序传输；视频编码仅列扩展表，不在本层实现。真实后端经 `verify_backend_contract()` 校验后由 `RealBackendAdapter` 接入，`require_gpu_verification()` 是采集前显式闸门：未上机核验则拒绝。`SyntheticRaycastBackend` 为 CPU 合成 MIP，`offline_only=True`、`verified_on_gpu=False`，禁止作为实验后端。

## 8 流式日志

`EventLogWriter.emit()` 逐条追加 JSON 并 `flush`；`EventLogReader` 惰性逐行解析，不整批驻留内存。一份日志对应一次运行，按单写入者追加。`EventFactory` 使用实例 UUID 和递增序号，同前缀可复用。手工调用 `make_event_id` 须自行隔离命名空间。追加时先检查历史 ID，读写与指标入口遇到冲突均抛出 `ValueError`，保留原始文件。检查需保存已见 ID 集。每行字段同 `Event.to_dict()`，含 `timestamp.to_dict()` 的时钟三要素与跨机可比标记。文件为 append-only，便于乱序回放与对账。

## 9 与 `src.data` / `docs/protocols/data.md` 的对接

写作期间 ENG-003 已落盘 `src/data/loading.py`，实际契约为 `VolumeView(spec, field_names, arrays, meta, loaded)`：`arrays` 按字段名索引 ZYX 体数组，`meta[field]['kind']` 标明连续/类别，`spec.asset_id`/`spec.spacing` 提供资产与间距登记，`loaded` 表示已显式 `load()`。本任务末尾已据此补对接：`VolumeAccessor.from_volume_view(view, field_name=None)` 按 `view.arrays[field_name]` 取数组、`view.meta[field_name]['kind']` 取字段类型、`view.spec.asset_id` 取资产、`view.spec.spacing` 解析数值并保留原文 `spacing_raw`；未 `load()` 的视图直接拒绝，不隐式触发原始数据读入，不写共享源。多字段时必须显式指定 `field_name`。类别字段（`continuous` 以外）不得插值，真实后端须读取 `field_kind`；D7 扩展裁剪 `FAIL_CLOSED`，不得作为渲染输入。多字段间距可能按 xyz 登记（如 D5），数值仅作缓存，`spacing_raw` 为权威；真实后端须按自身 `coordinate_convention` 解释。

## 10 未能上机验证的依赖（明确登记）

1. 真实体光线投射后端：`georender/backend/` 的坐标、采样、传递函数、空值、参考图一致性（`verified_on_gpu=False`）。
2. 端侧 WebGL2 三维纹理与浏览器呈现事件语义（物理显示时间不可推断）。
3. 跨机时钟同步与误差范围（Mac ↔ Ubuntu）。
4. `numpy` / `netCDF4` / `blosc` 可选依赖是否可用（本实现不依赖它们，ENG-003 的真实数据读入依赖待确认）。
5. PNG 读回/编码在真实流水线的耗时（本层只埋点，不填值）。

上述依赖未在本次执行中验证，任何正式采集前须逐项冻结并记录哈希/版本。

## 11 离线一致性报告

运行 `python3 -B -m src.protocol.selftest --offline`（仅协议/指标）或 `python3 -B -m src.protocol.offline_selftest`（独立 CPU 入口，不 import 渲染后端）；完整 CPU 合成样本可用 `python3 -B -m src.protocol.selftest`。校验范围：时钟可比性、K_s/K_v/K_q、六终态对账与五种对账场景、错误请求/跨会话/过期/未来版本/假精化反例、合法代理→精帧、流式日志回读、六项时延与编码终点、输入覆盖与代理隔离、PNG 与合成事件埋点、计数器零分母。历史离线入口 40/40 仍漏掉 P-1 至 P-4。A2-R 仅使用协议与指标 CPU 入口，未复测渲染后端。

## 12 反例：修复前后行为

| 反例 | 修复前 | 修复后 |
|---|---|---|
| 同一 `request_id` 到达两次、仅一个终态 | `set()` 折叠到达，`conserved=True` | `到达重复` 违规，`pending=["r1"]`，`status=violation` |
| 重复终态 | 判违规，但计数只保留最后一条 | 判违规，六类计数逐条累加 |
| 无对应到达终态 | 判违规 | 判违规，不进入守恒 |
| 已闭合窗口遗漏终态 | `pending` 且 `conserved=False` | `status=missing_terminal`，仍不守恒 |
| 未闭合窗口 | `pending` 且 `conserved=False`，与遗漏无法区分 | `status=window_open`，无 `violations`，不声明守恒 |
| 错误请求 ID 反馈 | `accept` | `reject_request_mismatch` |
| 跨会话反馈 | `reject_version_degraded`（原因笼统） | `reject_session_mismatch` |
| 过期版本 | `reject_version_degraded` | 保持 `reject_version_degraded` |
| 未来版本 | `accept` | `reject_version_not_current` |
| 同版降质 + `explicit_refinement` | `accept` | `reject_unjustified_regression` |
| 合法代理→精帧 | `accept` | 保持 `accept` |
| 服务端终点 | `L_srv` 取 `SERVER_DATA_READY` | 取 `SERVER_ENCODE_DONE`，`DATA_READY` 仅分项 |
| 跨主机/跨时钟域终点 | `_pair` 拒绝相减，但跨域候选可误选 | 候选先过滤可比性，不可比返回 `clock_incomparable` |
| 缺反馈输入 | 分析器保留分母，协议层无公开接口 | `input_coverage()` 以输入为分母保留 |
| 纯代理完成 | 无统一接口隔离 | `proxy_only_hits` / `proxy_terminal_count()` 单列，不入云端完成 |


## 13 A2-R 交接与共用夹具

每次调用传入单次运行，所有事件都带非空 `event_id`、`session_id` 和非负整数 `input_seq`。输入、代理呈现、代理合格、首帧标记和收敛可省略请求 ID。云端事件、传输、解码、校验、合成和精帧呈现必须有运行内唯一指向一个输入的 `request_id`。新日志按 [事件 schema](../../manifests/schemas/event.schema.json) 和 [终态 schema](../../manifests/schemas/terminal.schema.json) 校验。

| 消费方 | 需对接的位置及语义 |
|---|---|
| B1 | `src/render/pipeline.py::render_to_png` 记录绘制、RGB 读回、PNG 编码完成和交付就绪，保留 `payload.version/quality/payload_sha256`。外层服务记录真实到达和实际出队执行，不能拿绘制开始补出队。缺出队只影响 W/S，缺编码不能用 RGB 或 DATA_READY 补 L_srv。 |
| B2 | `src/collaboration/session.py::on_input` 按输入记录合格帧，首帧标记回指 `payload.source_event_id`，收敛需稳定窗口与目标质量证据。`metrics_bridge.session_report` 按输入和请求拆分。`src/client/webgl2_preview.py::handle` 需统一事件 ID、毫秒转秒并移除缺测时用序号代替读数的路径。下行到达、解码、校验、合成均不能代替呈现。`delivery.py` 的截止判定仍由 B2 回归。 |
| B4 | `src/analysis/analyze.py` 保留到达多重集并先 `reconcile`，按输入键算覆盖，按请求 ID 核版本、质量、哈希与终态。分开输入窗口、到达窗口、编码完成窗口与排空期。窗口未闭合或对账失败不签收吞吐。 |

以下样例由离线自检直接使用。数值只验证配对，跨主机数值没有共同时间原点。

```python
from src.protocol.selftest import example_events
from src.metrics import compute_latencies
events = example_events()
records = [event.to_dict() for event in events]
r1 = compute_latencies(events, "r1").metrics
r2 = compute_latencies(events, input_key=("s1", 2)).metrics
```

同一会话首输入 e0，代理 e5，标记 e9 回指 e5，精帧 e6。云端 e1 到达、e2 出队、e3 编码完成、e4 交付就绪。第二输入 e7 无请求 ID，e8 按输入键确认稳定。r1 的 L_first、L_fine、W、S、L_srv 分别为 3、4、2、6、8，L_conv 缺失。第二输入仅有 L_conv 为 2。
