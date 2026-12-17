# GPU 占位常用命令

在仓库根目录执行：

```bash
cd /home/wukaihang/projects/multi-gpu-geological-rendering
```

默认行为：每次启动在 60%–80% 显存、40%–70% 算力区间内随机取值（显存启动时随机选一次，算力每 2 秒在区间内随机重选目标）。

## 占指定卡（GPU1）

```bash
setsid nohup python3 scripts/gpu_idle_keeper.py hold --gpu 1 </dev/null >/tmp/gpu1-idle-holder.log 2>&1 &
sleep 3
pgrep -f '[g]pu_idle_keeper.py hold --gpu 1' > /tmp/gpu1-idle-holder.pid
```

停止：

```bash
kill "$(cat /tmp/gpu1-idle-holder.pid)"
```

## 占双卡（GPU0 + GPU1；需两卡均空闲）

```bash
for GPU in 0 1; do
  setsid nohup python3 scripts/gpu_idle_keeper.py hold --gpu "$GPU" </dev/null >"/tmp/gpu${GPU}-idle-holder.log" 2>&1 &
done
sleep 3
for GPU in 0 1; do pgrep -f "[g]pu_idle_keeper.py hold --gpu $GPU" > "/tmp/gpu${GPU}-idle-holder.pid"; done
```

停止：

```bash
for GPU in 0 1; do kill "$(cat "/tmp/gpu${GPU}-idle-holder.pid")"; done
```

## 自定义随机区间（改值需重启占位进程）

```bash
setsid nohup python3 scripts/gpu_idle_keeper.py hold --gpu 1 \
  --min-fraction 0.6 --max-fraction 0.8 \
  --min-utilization 40 --max-utilization 70 \
  </dev/null >/tmp/gpu1-idle-holder.log 2>&1 &
sleep 3
pgrep -f '[g]pu_idle_keeper.py hold --gpu 1' > /tmp/gpu1-idle-holder.pid
```

停止：

```bash
kill "$(cat /tmp/gpu1-idle-holder.pid)"
```

`--min-fraction` / `--max-fraction` 为显存占用比例的随机区间（0.50–0.95），`--min-utilization` / `--max-utilization` 为算力目标的随机区间（0–95）。如需固定占用，把区间两端设成同一个值；旧参数 `--target-fraction`、`--target-utilization` 仍可使用，等价于固定占用。
