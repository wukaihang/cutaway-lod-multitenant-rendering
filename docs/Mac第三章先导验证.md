# M5 24 GB 开发集验证

[委托任务单](../implement-stage/SPEC.md)给出交付要求。以下从仓库根目录执行。Mac 只需要 Python 3.11 以上与 NumPy。

## 同步与无数据检查

```bash
git switch research/mesh-chapters
git pull --ff-only
git rev-parse HEAD
export CUTAWAY_WORK="$HOME/cutaway-work"
mkdir -p "$CUTAWAY_WORK/mac-quality"
python3 -m venv "$CUTAWAY_WORK/mac-quality/.venv"
source "$CUTAWAY_WORK/mac-quality/.venv/bin/activate"
python -m pip install 'numpy>=2,<3'
python -m unittest tests.test_workload
python -m scripts.mac_tasks --output "$CUTAWAY_WORK/mac-quality/trace-only"
python -m scripts.campaign E4-8 --rate 120
```

最后一条仅打印计划。默认负载共 1,200 个请求，六类各 200 个。开发集 B32 请求摘要为 `7cd3a059a50d6283feff3abeb7a9cef553226d6f309464d611fc62bdb54f2c77`。

## 核验真实开发记录

从归档主机下载 `~/cutaway-work/mac-quality.zip` 至 Mac 的 Downloads 文件夹。可在远程 IDE 下载，或使用已配置的 SSH 别名替换 HOST。此次输入包约 4.9 MiB。

```bash
scp HOST:cutaway-work/mac-quality.zip ~/Downloads/
shasum -a 256 ~/Downloads/mac-quality.zip
```

本次归档包 SHA-256 为 `478174245af0845d6cb6ab4d6d7e4708e5142784d69505720806a1754d07716d`。核对后执行。

```bash
unzip ~/Downloads/mac-quality.zip -d "$CUTAWAY_WORK/mac-quality"
make mac-check PYTHON="$VIRTUAL_ENV/bin/python"
cat "$CUTAWAY_WORK/mac-quality/output/report.json"
cat "$CUTAWAY_WORK/mac-quality/output/paired.json"
```

按场景、方法和预算汇总的表格见 `output/inventory.csv`。误差列取轨迹指标的中位数，动作提交量取轨迹内中位数的跨轨迹中位数。空单元格表示缺测。

本包在 Linux 复算时，四场景 × 十条轨迹 × 六种方法 × 三档预算共 720 个检查位置，220 个有记录、500 个缺失。该网格用于清点可用记录，并不要求补齐所有组合。D1 在 1/4 预算下 FCH_SSE 减 B32 的配对高差 P95 中位差约 −0.032374 m，10/10 条下降。FLAT 减 FCH_CAFE 约 +0.002278 m，仅 3/10 条下降。不得预设胜者。

若在归档主机重新打包，使用 `python -m scripts.mac_bundle "$RUN_DIR/formal" "$HOME/cutaway-work/mac-quality-new.zip"`，再记录新文件摘要。脚本仅导出开发种子。Git 不包含输入包。
