"""独立 CPU 离线入口：只加载 src.protocol / src.metrics 的协议与指标自测。

不 import 渲染后端、不读原始数据、不访问真实设备。
运行：python3 -B -m src.protocol.offline_selftest
"""
import sys

from .selftest import main

if __name__ == "__main__":
    sys.exit(main(["--offline"]))
