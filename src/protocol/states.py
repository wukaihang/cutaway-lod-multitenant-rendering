"""三类状态标识：K_s 场景状态、K_v 请求版本、K_q 质量状态（设计 §6.1）。

- K_s 决定“内容是否匹配”；- K_v 决定“结果是否仍然有效”；
- K_q 决定“是否达到本阶段要求并允许精化”。
所有签名使用稳定序列化（排序键、无空格），跨端一致。
"""
import json
from dataclasses import dataclass
from enum import Enum
from typing import Any, Tuple

from .events import require_id, require_input_seq


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, default=str)


class ProxyLevel(str, Enum):
    P0 = "P0"   # 关闭端侧代理
    P1 = "P1"
    P2 = "P2"
    P3 = "P3"


_PROXY_ORDER = {ProxyLevel.P0.value: 0, ProxyLevel.P1.value: 1,
                ProxyLevel.P2.value: 2, ProxyLevel.P3.value: 3}


def proxy_rank(level: str) -> int:
    return _PROXY_ORDER.get(str(level), -1)


@dataclass(frozen=True)
class SceneState:
    """K_s：数据版本、属性、相机、传递函数、裁剪、多视图布局。"""
    data_version: str
    field: str
    camera: Any
    clipping: Any
    transfer_function_id: str
    layout: str
    view_set: Tuple[str, ...] = ()

    def signature(self) -> str:
        return canonical_json({
            "data_version": self.data_version,
            "field": self.field,
            "camera": self.camera,
            "clipping": self.clipping,
            "transfer_function_id": self.transfer_function_id,
            "layout": self.layout,
            "view_set": sorted(self.view_set),
        })

    def matches(self, other: "SceneState") -> bool:
        return self.signature() == other.signature()

    def to_dict(self) -> dict:
        return {
            "data_version": self.data_version, "field": self.field,
            "camera": self.camera, "clipping": self.clipping,
            "transfer_function_id": self.transfer_function_id,
            "layout": self.layout, "view_set": list(self.view_set),
            "signature": self.signature(),
        }


@dataclass(frozen=True)
class RequestVersion:
    """K_v：会话、输入序号、状态代次。用于判定结果是否仍有效。"""
    session_id: str
    input_seq: int
    state_generation: int = 0

    def __post_init__(self):
        require_id("session_id", self.session_id)
        require_input_seq(self.input_seq)
        if type(self.state_generation) is not int:
            raise ValueError("版本代次必须为整数")

    def key(self) -> Tuple[str, int, int]:
        return (self.session_id, self.input_seq, self.state_generation)

    def compare(self, other: "RequestVersion") -> str:
        if self.session_id != other.session_id:
            return "incomparable"
        a = (self.input_seq, self.state_generation)
        b = (other.input_seq, other.state_generation)
        if a > b:
            return "newer"
        if a < b:
            return "older"
        return "equal"

    def is_newer_than(self, other: "RequestVersion") -> bool:
        return self.compare(other) == "newer"

    def to_dict(self) -> dict:
        return {"session_id": self.session_id, "input_seq": self.input_seq,
                "state_generation": self.state_generation}


@dataclass(frozen=True)
class QualityState:
    """K_q：代理级别、分辨率、采样步长、编码档位；is_fine 区分代理与云端精帧。"""
    proxy_level: str
    width: int
    height: int
    sample_step: float
    encode_tier: str
    is_fine: bool = False

    def rank(self) -> Tuple[int, int, int, float]:
        return (1 if self.is_fine else 0, proxy_rank(self.proxy_level),
                self.width * self.height, -self.sample_step)

    def meets(self, minimum: "QualityState") -> bool:
        """是否达到最低要求。proxy 可满足非精帧下限；下限要求精帧则 proxy 不合格。"""
        if minimum is None:
            return True
        if minimum.is_fine and not self.is_fine:
            return False
        if proxy_rank(self.proxy_level) < proxy_rank(minimum.proxy_level):
            return False
        if self.width < minimum.width or self.height < minimum.height:
            return False
        if self.sample_step > minimum.sample_step + 1e-12:
            return False
        return True

    def to_dict(self) -> dict:
        return {"proxy_level": self.proxy_level, "width": self.width,
                "height": self.height, "sample_step": self.sample_step,
                "encode_tier": self.encode_tier, "is_fine": self.is_fine}
