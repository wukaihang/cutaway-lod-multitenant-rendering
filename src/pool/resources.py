"""真实资源模型：常驻资源、共享对象、工作区与显存容量检查（设计 §4.2、§7.2）。

约束 M_base,g + M(R'_g) + M_work,i,g <= M_physical,g。
共享对象按稳定 key 去重，只计一次；工作区按资源生命周期显式传入，不与常驻重复。
字节数必须由调用方提供实测/诊断值，本模块不生成任何默认显存数值。
"""
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, Iterable, Optional, Tuple

from .errors import PoolError


def _require_labels(**labels):
    for name, value in labels.items():
        if not isinstance(value, str) or not value.strip():
            raise PoolError("%s 必须是非空字符串" % name)


class ResourceKind(str, Enum):
    VOLUME_FIELD = "volume_field"        # 体数据字段
    RENDER_STATE = "render_state"        # 绘制程序/状态
    TEXTURE = "texture"                  # 纹理
    TRANSFER_FUNCTION = "transfer_function"
    INDEX = "index"                      # 索引/元数据
    SHARED_ENCODE = "shared_encode"      # 共享编码资源


@dataclass(frozen=True)
class ResourceObject:
    """一个常驻资源。bytes 必须是实测或诊断值；source 给出来源。"""
    key: str
    kind: ResourceKind
    bytes: int
    version: str = ""
    source: str = ""
    last_used_seq: int = 0  # 逻辑序号，仅记录已发生的访问，不含未来信息

    def __post_init__(self):
        _require_labels(key=self.key, source=self.source)
        if isinstance(self.bytes, bool) or not isinstance(self.bytes, int) or self.bytes < 0:
            raise PoolError("资源 bytes 必须为非负整数: %r" % (self.bytes,))

    def to_dict(self) -> dict:
        return {"key": self.key, "kind": self.kind.value, "bytes": self.bytes,
                "version": self.version, "source": self.source,
                "last_used_seq": self.last_used_seq}


@dataclass
class ResourceSet:
    """驻留集合；按 key 去重，共享对象天然只计一次。"""
    _objects: Dict[str, ResourceObject] = field(default_factory=dict)

    def add(self, obj: ResourceObject) -> "ResourceSet":
        old = self.get(obj.key)
        if old and (old.kind != obj.kind or
                    (old.version == obj.version and old.bytes != obj.bytes)):
            raise PoolError("同一对象的类型或同版本大小冲突: " + obj.key)
        self._objects[obj.key] = obj
        return self

    def discard(self, key: str) -> None:
        self._objects.pop(key, None)

    def get(self, key: str) -> Optional[ResourceObject]:
        return self._objects.get(key)

    def contains(self, key: str, version: Optional[str] = None) -> bool:
        obj = self._objects.get(key)
        if obj is None:
            return False
        if version is not None and obj.version != version:
            return False
        return True

    def touch(self, key: str, seq: int) -> None:
        obj = self._objects.get(key)
        if obj is not None:
            self._objects[key] = ResourceObject(
                obj.key, obj.kind, obj.bytes, obj.version, obj.source, seq)

    def bytes(self) -> int:
        return sum(o.bytes for o in self._objects.values())

    def keys(self) -> Tuple[str, ...]:
        return tuple(sorted(self._objects))

    def objects(self) -> Tuple[ResourceObject, ...]:
        return tuple(self._objects.values())

    def copy(self) -> "ResourceSet":
        return ResourceSet(dict(self._objects))

    def to_dict(self) -> dict:
        return {"bytes": self.bytes(), "objects": [o.to_dict() for o in self.objects()]}


@dataclass(frozen=True)
class Workspace:
    """任务级工作区；生命周期随任务，计入时不得与常驻重复。"""
    key: str
    bytes: int
    source: str
    lifecycle: str = "task"

    def __post_init__(self):
        if isinstance(self.bytes, bool) or not isinstance(self.bytes, int) or self.bytes < 0:
            raise PoolError("工作区 bytes 必须为非负整数")
        _require_labels(key=self.key, source=self.source, lifecycle=self.lifecycle)

    def to_dict(self) -> dict:
        return {"key": self.key, "bytes": self.bytes,
                "source": self.source, "lifecycle": self.lifecycle}


@dataclass(frozen=True)
class GpuCapacity:
    """单卡真实容量。physical/base 必须由实测提供，不得设人为上限。"""
    gpu_id: str
    physical_bytes: int
    base_bytes: int
    source: str
    status: str = "measured"
    device_id: str = ""

    def __post_init__(self):
        for name in ("physical_bytes", "base_bytes"):
            v = getattr(self, name)
            if isinstance(v, bool) or not isinstance(v, int) or v <= 0:
                raise PoolError("%s 必须为正整数字节: %r" % (name, v))
        if self.base_bytes > self.physical_bytes:
            raise PoolError("base_bytes 不得超过 physical_bytes")
        _require_labels(gpu_id=self.gpu_id, source=self.source, device_id=self.device_id)
        if self.status not in ("measured", "synthetic"):
            raise PoolError("未核验容量")

    def to_dict(self) -> dict:
        return {"gpu_id": self.gpu_id, "physical_bytes": self.physical_bytes,
                "base_bytes": self.base_bytes, "source": self.source,
                "status": self.status, "device_id": self.device_id}


@dataclass(frozen=True)
class CapacityCheck:
    gpu_id: str
    feasible: bool
    resident_bytes: int
    workspace_bytes: int
    total_bytes: int
    physical_bytes: int
    headroom_bytes: int
    reason: str

    def to_dict(self) -> dict:
        return {"gpu_id": self.gpu_id, "feasible": self.feasible,
                "resident_bytes": self.resident_bytes,
                "workspace_bytes": self.workspace_bytes,
                "total_bytes": self.total_bytes,
                "physical_bytes": self.physical_bytes,
                "headroom_bytes": self.headroom_bytes, "reason": self.reason}


def check_capacity(capacity: GpuCapacity, resident: ResourceSet,
                   workspaces: Iterable[Workspace]) -> CapacityCheck:
    """M_base + M(R') + M_work <= M_physical；共享对象已在 R' 中去重。"""
    r_bytes = resident.bytes()
    work = {}
    for w in workspaces:
        if resident.contains(w.key) or (w.key in work and work[w.key] != w):
            raise PoolError("工作区身份与常驻或其他工作区冲突: " + w.key)
        work[w.key] = w
    w_bytes = sum(w.bytes for w in work.values())
    total = capacity.base_bytes + r_bytes + w_bytes
    feasible = total <= capacity.physical_bytes
    return CapacityCheck(
        capacity.gpu_id, feasible, r_bytes, w_bytes, total,
        capacity.physical_bytes, capacity.physical_bytes - total,
        "容量可行" if feasible else "真实容量不足，需合法驱逐或拒绝")


__all__ = ["ResourceKind", "ResourceObject", "ResourceSet", "Workspace",
           "GpuCapacity", "CapacityCheck", "check_capacity"]
