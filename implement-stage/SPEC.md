# 委托 Mac Code Agent 的任务

在 `research/mesh-chapters` 分支先同步远端。阅读[研究交接](../docs/研究交接.md)与[Mac 操作说明](../docs/Mac第三章先导验证.md)。设备 M5、24 GB 统一内存。只使用 CPU 与开发集 3101–3110，工作目录为 `~/cutaway-work/mac-quality`。

## 任务与验收

1. **E3-1、E3-2。** 核验每条记录的场景、轨迹摘要、方法、预算、帧编号、REF 总量和实际提交量。按盆地、方法、预算统计有效轨迹数。列出缺失组合，不能将缺测当成零或默认已过验收。
2. **E3-3、E3-4。** 以同种子轨迹配对，核对 FCH_SSE 相对 B32、FCH_CAFE 相对 FCH_SSE、FLAT 相对 FCH_CAFE，以及 FCH_CAFE 相对 QEM_CAFE。对比配对高差 P95、宽间距 P95、层面 P95、RMS。报告配对中位差、改善条数和质量退化。数据包不含完整网格和窗口坐标，局部空间窗口单列为待采集。
3. **E3-5、E3-6。** 分别列出 D2、D3、full 的可用指标和缺口。对各动作统计提交量，注明场景同源性。禁止将缺少配对标注的层面误差解释为断层误差。
4. **E3-7、E3-8 与 E4。** 在本机仅检查共享请求和矩阵覆盖。核对六类会话各 200 条、不同设备数和调度策略不改变场景、帧和档位，确认 E4-8 只改变 LOD 方法和策略。不得用 Mac 用时或开发集 GPU 时延填写租机标定表。
5. **交付。** 在外部 output 目录保留 report.json、inventory.csv、paired.json、costs.json、requests.jsonl。另写一页中文复核记录，附提交号、Python 与 NumPy 版本、包摘要、有效样本、异常与建议补测项。若发现程序问题，在分支补回归测试并提交源码。仅输出汇总，不提交数据包和逐帧结果。

运行 `python -m unittest tests.test_workload` 和 `make mac-check PYTHON="$VIRTUAL_ENV/bin/python"`。若尚无数据包，按操作说明先完成无数据任务，明确缺失文件。不要在 Mac 上启动正式 GPU 实验或修改冻结种子。
