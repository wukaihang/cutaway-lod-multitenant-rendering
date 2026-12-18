# B3 双卡资源与代价接口

本轮验收限 CPU 合成逻辑。仓库根执行 `python3 -B -m scripts.ch4.selftest`。Python 3.12.3 原 8 项通过，补充反例后 12 项通过。未初始化 GPU。两张卡的容量、基线及设备标识待实测，设计记录禁止代入。权重和复用窗口待冻结。

## C1 调用顺序

1. 用两份不同设备的 `GpuCapacity`、代价模型、显式权重、服务器单调时钟和已知初态创建 `GpuPool.two_card`。正式输入只接收 measured，离线夹具统一 synthetic。配置中的 required_measurement 不可建池。每个 `TaskResourceSpec.asset_key` 须唯一标识资产裁剪及版本，`calibration_revision` 取当前有效标定批次。调用方负责场景与资产绑定。
2. `pool.candidates(request, spec, availability=None)` 返回决策时刻、带符号截止偏移、逐卡驻留规划字典及候选元组。仅消费时钟读数，不写驻留、准备态或队列。C1 可按同一快照调用 `model.estimate(candidate, weights)` 或 `model.decide(candidates, weights)`。前者返回逐卡结果，后者记录淘汰原因并以目标值和逻辑卡 ID 排序。不得将被淘汰项填零。未选卡上没有反事实实测结果。
3. 内置代价规则用 `pool.plan` 比较后仅在目标卡准备，`pool.admit(decision, spec)` 提交目标卡的逻辑驻留集并排队。无合法驻留方案抛 `CapacityInfeasibleError`，可行卡全部缺测抛 `UncalibratedError`。丢弃未提交决策用目标 worker 的 `discard(request_id)`。自行选卡的 C1 可用目标 worker 的 `prepare(request_id, arrival, spec)` 和 `admit(request_id, spec)`，须在同一状态下顺序执行，状态变化后重新选卡。
4. `worker.start_next()` 出队并更新访问序号，`pool.complete(request_id, produced_at, request)` 根据可比的完成与截止时刻记录终态、释放在用保护。仅做队列检查可调用 `worker.finish(request_id)` 释放保护，不产生终态。worker 是进程内逻辑队列，提交为计划预留，不证明物理加载完成。

## 资源与缺测边界

- 共享对象按 key 去重。命中时沿用原对象及其来源，新增或变更版本时须提供非空来源。同版本大小矛盾、同 key 类型矛盾或工作区与常驻重名均拒绝。工作区传入同一峰值时刻同时存活的集合，由上游给出重叠期生命周期及峰值。队列内和执行中的任务所需对象受保护。其余对象按历史访问序号与 key 驱逐。
- `build_co_residency_matrix(items, initial, capacity)` 各行使用同一初态。字段为 gpu_id、label、h_state、feasible、resident_bytes、workspace_bytes、extra_peak_bytes、evicted_keys、reason。extra_peak_bytes 为常驻加工作区，不含基线。需同时存在的对象都列入 required，驱逐后可行不等于与原对象共驻。另查 `plan.check` 的 total_bytes、physical_bytes、headroom_bytes。
- 服务与重载样本逐条遵循 [v2 字段](../../configs/ch4/calibration_schema.json)。两类 store 的 `add` 都要求 `scope=CalibrationScope(device_id, crop_id, revision, synthetic)`、`completed=True`、`expired=False`、非空 sample_id 和 source。同一分组禁止重复 ID。在线生产方须先核验原始完成证据、批次时效和历史窗口，接口核对标记与身份，不自行核验外部文件或推定有效期。缺阶段、样本不足、旧批次、设备或裁剪不匹配均拒绝查表。合成结果带 synthetic 来源，不与实测混选。
- 串行等待按前序任务各自的标定身份查表。当前加载仅进入 setup，另计 render、readback、encode。仅当已验证逐卡独立编码器可与下一次 GPU 工作重叠时，传入按卡索引的 `ResourceAvailability(gpu_ready, encoder_ready, source)`，偏移相对同一决策时刻。按队列顺序推进 GPU 到读回结束，编码从读回与编码器可用时刻的较晚者开始。此时取 finish_offset，不能再加一次编码。缺执行中任务的剩余资源时刻则拒绝。重载项仅针对本次驱逐对象，按历史复用概率均值与实测重载均值之积求和，关闭时跳过查表。

## 反例与未测项

| 合成反例 | 修复前 | 回归结果 |
|---|---|---|
| 已有体 v，新增传递函数 | H2 | H1，体对象身份不变，仅换函数版本仍为 H1 |
| 需驱逐 v 才能装入 new | H2 可行 | H3 可行，保护 v 后不可行 |
| 同 key 同版本从 10 改报 20 字节 | 误判可行 | PoolError |
| 常驻 v 与工作区同 key | 总量重复计为 120 字节 | PoolError |
| recorded_unverified 容量 | 接受 | PoolError |
| 缺 ID、错设备与裁剪、过期且未完成的样本 | 被计入标定 | 拒绝导入，分项另测 |
| 同请求两次缺测规划 | 首次两卡均残留准备态，重试 PoolError | 两次均 UncalibratedError，快照不变 |

尚未验证真实双卡常驻、上传和驱逐、每卡与并发的分阶段观测、工作区峰值、流水线依赖和独立编码器、按时间留出误差与放置收益。没有容量基准、预测结果或交叉点结论。
