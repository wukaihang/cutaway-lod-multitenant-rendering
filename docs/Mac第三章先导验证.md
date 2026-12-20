# 第三章在 Mac 上的可行性验证

M5、24 GB 统一内存可以先做这轮 CPU 诊断。先问两个问题。普通屏幕误差选级 B32 的剖面误差有多大？如果能提前知道剖面各站位在各级网格上的误差，相比按全块最大残差选级，最多还能少提交多少三角形？

本轮用开发轨迹 3101–3110 的数据。三个压缩输入合计约 18 MiB，逐场景运行。无需下载原始 GDB、构建 41 层网格或安装 NVIDIA 驱动。仓库的 `make e3-prepare`、`make e3-core` 属于服务器流程。

## 1　传输与环境

将归档主机上的 `~/cutaway-work/mac-pilot.zip` 放入 Mac 的 `~/Downloads`。可通过远程 IDE 下载，或从 Mac 使用已有 SSH 别名执行下列命令，替换其中的 HOST。

```bash
scp HOST:cutaway-work/mac-pilot.zip ~/Downloads/
```

以下命令在 Mac 终端运行。建议使用原生 arm64 Python 3.12。若已装其他版本，先核对 `python3` 输出。若未安装 Python，可使用 Python 官网提供的 macOS 安装包。

```bash
mkdir -p ~/cutaway-work/mac-pilot
cd ~/cutaway-work/mac-pilot
unzip -o ~/Downloads/mac-pilot.zip
shasum -a 256 -c SHA256SUMS
python3 -c 'import platform,sys; print(platform.machine(), sys.version)'
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --only-binary=:all: 'numpy>=2,<3'
```

校验应全部为 OK。后续重开终端时重新进入工作目录并激活虚拟环境。压缩包内的脚本是仓库 `scripts/section_pilot.py` 的便携副本，后续修改在 Git 工作树进行。已有对应版本代码时，可直接用仓库内脚本读取外部 NPZ。

## 2　先核对 Michigan 单条轨迹

```bash
python section_pilot.py D1.npz --limit 1
```

应看到种子 3101、`stations` 为 22314、`sampled_frames` 为 11、`b32_median_p95_m` 约 0.0227765。预算检查覆盖 300 帧，`cut_ref_over_budget` 中键 `4` 为 212。若不同，先核对输入校验和、脚本版本和轨迹数量。

## 3　三盆地逐个复算

```bash
mkdir -p results
for s in D1 D2 D3; do
  python section_pilot.py "$s.npz" > "results/$s.json" || break
  cat "results/$s.json"
done
```

以下是 Linux CPU 复算参照值。每个盆地有 10 条轨迹，每条取 11 帧、每层每帧最多 512 个站位，覆盖 64 km 的窗口。仅计视锥内有 REF 的层位站次，不做前景遮挡判断。高程误差以全分辨率网格为参照，先求每轨迹绝对误差 P95，再取十条中位数。

| 场景 | 有效层位站次 | B32 高程 P95 中位数 | 全精度切块超 1/4 预算帧数 | 0.1 m 档理想节省空间 |
|---|---:|---:|---:|---:|
| D1 Michigan | 220,801 | 0.017996 m | 518 / 3,000 | 13.20% |
| D2 Powder River | 215,873 | 0.143235 m | 1,240 / 3,000 | 2.58% |
| D3 Williston | 208,849 | 0.017381 m | 999 / 3,000 | 13.80% |

**三项统计分别解读。**

- B32 使用历史 1/4 预算下的真实选级。误差只衡量采样位置相对 REF 的几何偏差。250 m 原始格距、125 m 插值采样都不支持据此宣称地下真值精确到厘米。
- `cut_ref_over_budget` 使用每条轨迹全部 300 个扫切帧。活动块中包围盒与切面相交者一律取全精度，其他块取三角形最少的有效层级。键 8、4、2 对应 1/8、1/4、1/2 预算。此处用 B32 活动集合，三个场景的计数已与原 B33 活动集合复算结果核对。`median_changed_cut_blocks` 只看相邻帧相交块集合的增删。块集合不变时，面内采样位置仍会移动。
- `diagnostics` 单独按精度约束选级，无固定三角形预算。两种规则共用 QEM 层级、活动集合和有站位的块集合。每个活动块的原格点最大高程残差均须满足背景上限。对有站位的块，全块规则再限制原格点最大残差，理想规则则限制本帧所有有效站位的最大绝对误差。各块独立取满足条件的最低三角形成本级。先检查 `whole_failed_blocks` 是否为 0，出现超限时不能声称同精度。两种规则的总量包括背景。`median_gap_pct` 先对每条轨迹累计 11 帧，计算 100 × (全块成本 − 理想成本) / 全块成本，再取中位数。

理想规则直接使用评测点答案，给出这批离散采样和固定约束下的乐观空间。它没有解决在线查询、未采样位置误差、背景视觉质量和层级切换问题。不能把表中的百分比当作已实现算法收益或帧时加速比。

## 4　改变背景条件再做决定

默认背景上限 1 m，剖面上限 0.01、0.1、0.5 m，仅用于探索。先保留全部结果，避免只选择收益最大的一档。

```bash
for bg in 0.5 1 2; do
  for s in D1 D2 D3; do
    python section_pilot.py "$s.npz" --background "$bg" --tolerances 0.01 0.1 0.5 > "results/$s-bg-$bg.json"
  done
done
```

在 0.1 m 剖面档，背景从 1 m 收紧至 0.5 m 时，D1 的理想空间从 13.20% 降至 9.09%，D2 从 2.58% 降至 1.80%。若应用要求接近这些档位，优先检查 D2 上背景成本的占比。若合理精度下多数场景的理想空间都很小，暂缓扩大实验。若仍有空间，下一步在独立采样点上验证真实子区域误差索引，并逐帧对照增量更新和全量重算。确认精度与查询成本后，再短租服务器测真实总帧时、显存和 full 场景。

## 5　复核真实选级算法

下一步见[第三章子区域增量选级](第三章子区域增量选级.md)。现有 NPZ 可以直接检查全块算法。真实局部选级需要从同批 packed 网格另建索引。

## 归档端重新生成输入

仅在已有完整历史实验目录和第三章依赖的 Linux 主机执行。从仓库根目录运行，`RUN_DIR` 指向同时含 packed、formal、e3-0、e3-1、expanded 的归档目录。导出器在固定 QEM 三角形上按 XY 插值得到各级高程。只提取开发轨迹，原始数据和打包文件均在仓库外。

```bash
OUT="$HOME/cutaway-work/mac-pilot"
python -m scripts.prepare_section_pilot "$RUN_DIR" "$OUT" --scenes D1 D2 D3
cp scripts/section_pilot.py "$OUT/"
cp docs/Mac第三章先导验证.md "$OUT/README.md"
(cd "$OUT" && sha256sum section_pilot.py D1.npz D2.npz D3.npz README.md > SHA256SUMS &&
  python -m zipfile -c ../mac-pilot.zip section_pilot.py D1.npz D2.npz D3.npz README.md SHA256SUMS)
```
