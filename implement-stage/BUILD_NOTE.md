# Mac 复核交付检查

按[任务单](SPEC.md)执行。输入包由归档主机的 `scripts.mac_bundle` 生成。脚本与任务生成器分别位于 `scripts/mac_tasks.py` 和 `src/workload.py`。仅需 Python 3.11+、NumPy 和 Git。

记录实际执行版本、输入 SHA-256、逐场景可用组合及缺测，检查同一输入重复执行的 requests.jsonl 摘要一致。出现验收差异时先保留原始输出，按场景、种子、方法、预算定位。
