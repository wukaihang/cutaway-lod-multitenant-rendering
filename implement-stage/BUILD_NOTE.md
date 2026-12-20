# 构建记录

| 阶段 | 目标 | 验收 | 优先级 |
|---|---|---|---|
| F0 | Mac 数据入口与 B32 成本 | python -m scripts.section_replay data/mac-pilot/D1.npz | MUST |
| F1 | 全量选级与全块基线 | python -m unittest tests.test_section_lod | MUST |
| F2 | 增量与闭区间回归 | python -m unittest tests.test_section_lod | MUST |
| F3 | packed 网格构建和加载 | python -m unittest tests.test_section_index | MUST |
| F4 | 逐帧验证与测量 | python -m unittest discover -s tests | MUST |

## Run record

F0 通过。D1 命令退出 0，生成 /private/tmp/section_smoke.json。
F1 通过。全量选级测试及 F0 退出 0。
F2 通过。反向、旋转、突变、闭区间、掩膜及 F0–F1 均通过。
F3 通过。双区域网格验证、拒绝丢面和错配测试以及 F0–F2 均退出 0。
F4 通过。全套 39 项退出 0。三份 results/section-cpu/D*-whole.json 共核对 9,000 帧。合成 QEM 在 6 条错位剖面评测。无占位实现。

## Deferred

GPU 计时、精确交线叠加、正式留出轨迹和跨章调度另行实验。

## Blockers

本机仅有开发集压缩输入，无三盆地 packed 原始网格。
