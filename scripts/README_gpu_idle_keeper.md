# GPU 占位常用命令

## 本项目 GPU 1 的自动交接

在仓库根目录操作。守护服务通过 `scripts/gpu_idle_keeper.py hold --gpu 1` 占位。每秒检查一次，连续两次满足显存不超过 128 MiB、利用率不超过 5%、无其他计算或图形作业时启动。忽略 Xorg，遇到其他作业只终止自己的占位子进程。设备按 UUID 和 PCI 地址核对。

`src.e3.pilot` 已自动申请用卡。其他命令需要在启动前释放显存时，使用以下入口，将示例中的查询命令换成实际任务。

```bash
python3 -m scripts.gpu1 run nvidia-smi -i 1
```

任务按本用户的文件锁串行执行。守护进程回收占位子进程后，任务才能启动。退出或异常中断后，内核自动释放锁。包装命令通过 UUID 只暴露物理 GPU 1，CUDA 程序内使用逻辑设备 0。绕过入口直接启动的程序只能在驱动显示其进程后触发让卡，可能在首次分配时遇到显存不足。

查看服务、日志和停止服务的命令如下。当前为用户级临时服务，用户管理器停止或主机重启时结束。

```bash
systemctl --user status cutaway-gpu1-keeper
journalctl --user -u cutaway-gpu1-keeper -n 30
systemctl --user stop cutaway-gpu1-keeper
```

如需在服务停止后重新启动，在本仓库根目录运行以下命令。

```bash
systemd-run --user --unit=cutaway-gpu1-keeper --collect \
  --property=Restart=on-failure --property=RestartSec=4 \
  --working-directory="$PWD" /usr/bin/python3 -m scripts.gpu1 monitor
```

## 手动占位命令

以下命令仅供没有运行自动交接服务时使用。在仓库根目录执行。

```bash
cd /home/wukaihang/projects/cutaway-lod-multitenant-rendering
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
