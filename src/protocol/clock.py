"""时钟域与产生端标注。

硬约束（设计 §8.1）：每个时间戳注明产生端、时钟及跨机可比性；优先同机单调时钟作差；
浏览器调度事件只能按软件呈现代理时延报告，不能推断物理显示时间。
"""
import math
from dataclasses import dataclass
from enum import Enum
from typing import Tuple


class ClockDomain(str, Enum):
    HOST_MONOTONIC = "host_monotonic"   # 同机单调时钟，可安全作差
    HOST_WALL = "host_wall"             # 主机墙上时钟，跨机需显式同步记录
    BROWSER_PROXY = "browser_proxy"     # 浏览器呈现代理，仅软件语义
    LOGICAL = "logical"                 # 逻辑序号，无物理时间单位


class Endpoint(str, Enum):
    CLIENT = "client"
    SERVER = "server"


@dataclass(frozen=True)
class Timestamp:
    value: float
    domain: ClockDomain
    endpoint: Endpoint
    host: str
    note: str = ""

    def __post_init__(self):
        if not isinstance(self.host, str) or not self.host.strip():
            raise ValueError("缺少时钟主机")
        if type(self.value) not in (int, float) or not math.isfinite(self.value):
            raise ValueError("时钟读数必须为有限数")

    @property
    def is_monotonic(self) -> bool:
        return self.domain == ClockDomain.HOST_MONOTONIC

    @property
    def cross_machine_comparable(self) -> bool:
        return False  # 本接口不携带跨机同步及误差证据

    def to_dict(self) -> dict:
        return {
            "value": self.value,
            "domain": self.domain.value,
            "endpoint": self.endpoint.value,
            "host": self.host,
            "note": self.note,
            "cross_machine_comparable": self.cross_machine_comparable,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Timestamp":
        return cls(
            value=d["value"],
            domain=ClockDomain(d["domain"]),
            endpoint=Endpoint(d["endpoint"]),
            host=d["host"],
            note=d.get("note", ""),
        )


def clock_difference(a: Timestamp, b: Timestamp) -> Tuple[bool, str, str]:
    """判断 b - a 是否可计算，并返回 (允许, 说明, 级别)。

    level ∈ {monotonic, proxy, wall, logical}；proxy 表示仅软件呈现代理时延，
    不能推断物理显示时间；wall 表示跨机需同步记录方可比较。
    """
    if a.domain != b.domain:
        return False, "时钟域不一致，禁止作差", "invalid"
    if a.host != b.host or a.endpoint != b.endpoint:
        return False, "产生端/主机不一致，禁止作差", "invalid"
    if b.value < a.value:
        return False, "终点早于起点，负时长", "invalid"
    if a.domain == ClockDomain.HOST_MONOTONIC:
        return True, "同机单调时钟差，可直接作差", "monotonic"
    if a.domain == ClockDomain.BROWSER_PROXY:
        return True, "浏览器呈现代理时钟：仅软件呈现语义，非物理显示时间", "proxy"
    if a.domain == ClockDomain.HOST_WALL:
        return True, "墙上时钟：跨机比较需附同步记录与误差范围", "wall"
    return False, "逻辑时钟只允许判序", "logical"


class ClockSource:
    """可注入的时钟源，便于离线合成样本校验。"""

    def now(self) -> Timestamp:
        raise NotImplementedError


class HostClockSource(ClockSource):
    def __init__(self, host: str, endpoint: Endpoint):
        self.host = host
        self.endpoint = endpoint

    def now(self) -> Timestamp:
        import time
        return Timestamp(time.monotonic(), ClockDomain.HOST_MONOTONIC,
                         self.endpoint, self.host)


class ManualClockSource(ClockSource):
    """离线测试用：按给定序列返回时间戳，超出后重复末值。"""

    def __init__(self, values, host: str, endpoint: Endpoint,
                 domain: ClockDomain = ClockDomain.HOST_MONOTONIC,
                 notes=None):
        self._values = list(values)
        self._i = 0
        self.host = host
        self.endpoint = endpoint
        self.domain = domain
        self._notes = list(notes or [])

    def now(self) -> Timestamp:
        idx = min(self._i, len(self._values) - 1)
        value = self._values[idx]
        note = self._notes[min(self._i, len(self._notes) - 1)] if self._notes else ""
        self._i += 1
        return Timestamp(value, self.domain, self.endpoint, self.host, note)
