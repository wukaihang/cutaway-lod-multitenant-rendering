# 第三章移动剖面选级 CPU 原型

基线提交 `5848c3e24cb80acfe5e61ed24b055e6e74b6b851`。输入为历史开发集 NPZ 和归档 packed 场景。构建与轨迹无关的 QEM 子区域误差索引，比较全块、局部全量和局部增量选级，输出索引 NPZ 及按轨迹统计的 JSON。仅用开发轨迹，不启动预留实验或 GPU。验收命令为 `python -m unittest tests.test_section_lod` 与 `python -m scripts.section_replay data/mac-pilot/D1.npz`。
