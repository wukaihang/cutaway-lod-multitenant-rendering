"""D7 Poseidon 分块网格：半开范围 + fail closed。

预期键全集 = 裁剪范围按 128 上取整的块笛卡尔积；边界块按半开裁剪取子集；
缺任一预期键即判定不完整。禁止按相邻块（常量块）推填。
"""
from dataclasses import dataclass, field
from typing import Dict, FrozenSet, Iterable, List, Tuple

CHUNK_XYZ = (128, 128, 128)

# 半开裁剪范围 (x0,x1), (y0,y1), (z0,z1)，与 audit/poseidon_large.py 一致。
D7_ORIGINAL_CROP = ((640, 2176), (1024, 2560), (0, 1501))     # 1728 键
D7_EXTENDED_CROP = ((512, 2560), (1024, 3072), (0, 1501))     # 3072 键
D7_MISSING_KEY = "12-22-0"  # 初核历史缺键，A4 已取回

# 共享源目录：只读审计曾经观察，本包禁止向其中写入任何文件。
SHARED_SOURCE_DIR = (
    "/nvme_data/wukaihang/multi-gpu-geological-rendering/datasets/processed/"
    "poseidon/poseidon-near-z1501-y1536-x1536-v1/source_chunks"
)
SHARED_SOURCE_SYMLINK = (
    "/home/wukaihang/geo-data/poseidon/"
    "poseidon-near-z1501-y2048-x2048-v1/source_chunks"
)


@dataclass(frozen=True)
class ChunkReport:
    asset_id: str
    expected_count: int
    present_count: int
    missing: Tuple[str, ...]
    extra: Tuple[str, ...]
    coverage: float
    complete: bool
    status: str
    reasons: Tuple[str, ...] = ()
    ignored_extra: Tuple[str, ...] = ()

    def to_dict(self):
        return {
            "asset_id": self.asset_id,
            "expected_count": self.expected_count,
            "present_count": self.present_count,
            "missing": list(self.missing),
            "extra": list(self.extra),
            "ignored_extra": list(self.ignored_extra),
            "coverage": self.coverage,
            "complete": self.complete,
            "status": self.status,
            "reasons": list(self.reasons),
        }


def chunk_key_range(crop_xyz, chunk_xyz=CHUNK_XYZ) -> Dict[str, range]:
    """返回 x/y/z 三轴的块索引半开 range。

    lo//c 到 ceil(hi/c)，即 range(lo//c, (hi + c - 1)//c)。
    """
    if len(crop_xyz) != 3:
        raise ValueError("crop_xyz 必须是 ((x0,x1),(y0,y1),(z0,z1))")
    out = {}
    for axis, (lo, hi), c in zip(("x", "y", "z"), crop_xyz, chunk_xyz):
        if hi <= lo:
            raise ValueError("裁剪上界必须大于下界: %s %r" % (axis, (lo, hi)))
        out[axis] = range(lo // c, (hi + c - 1) // c)
    return out


def expected_chunk_keys(crop_xyz, chunk_xyz=CHUNK_XYZ) -> FrozenSet[str]:
    rng = chunk_key_range(crop_xyz, chunk_xyz)
    return frozenset(
        "%d-%d-%d" % (x, y, z)
        for x in rng["x"] for y in rng["y"] for z in rng["z"]
    )


def validate_chunk_inventory(expected: Iterable[str],
                             present: Iterable[str],
                             asset_id: str = "chunks") -> ChunkReport:
    expected_set = frozenset(str(k) for k in expected)
    present_set = frozenset(str(k) for k in present)
    missing = tuple(sorted(expected_set - present_set))
    extra = tuple(sorted(present_set - expected_set))
    total = len(expected_set)
    hit = len(expected_set & present_set)
    coverage = (hit / total) if total else 0.0
    complete = (len(missing) == 0)
    reasons: List[str] = []
    if missing:
        reasons.append("缺 %d 个预期键，禁止按相邻块推填: %s" %
                       (len(missing), ", ".join(missing[:10])))
    if extra:
        reasons.append("存在 %d 个预期外键，需单独登记: %s" %
                       (len(extra), ", ".join(extra[:10])))
    status = "PASS" if complete else "FAIL_CLOSED"
    return ChunkReport(
        asset_id=asset_id,
        expected_count=total,
        present_count=len(present_set),
        missing=missing,
        extra=extra,
        coverage=coverage,
        complete=complete,
        status=status,
        reasons=tuple(reasons),
    )


def validate_d7_original(present_keys: Iterable[str]) -> ChunkReport:
    """D7 原裁剪按自身 1728 键集核验。

    共享 source_chunks 中属于扩展裁剪的外环块（初核 1343、A4 记录 1344）只登记为 ignored_extra，
    不参与原裁剪缺失/覆盖/状态判定，避免外环块污染原裁剪结论。
    """
    expected = expected_chunk_keys(D7_ORIGINAL_CROP)
    present = frozenset(str(k) for k in present_keys)
    missing = tuple(sorted(expected - present))
    outer = tuple(sorted(present - expected))
    total = len(expected)
    hit = len(expected & present)
    coverage = (hit / total) if total else 0.0
    complete = (len(missing) == 0)
    reasons: List[str] = []
    if missing:
        reasons.append("原裁剪缺 %d 个预期键，禁止按相邻块推填: %s" %
                       (len(missing), ", ".join(missing[:10])))
    status = "PASS" if complete else "FAIL_CLOSED"
    return ChunkReport(
        asset_id="D7-original",
        expected_count=total,
        present_count=hit,
        missing=missing,
        extra=(),
        coverage=coverage,
        complete=complete,
        status=status,
        reasons=tuple(reasons),
        ignored_extra=outer,
    )


def validate_d7_extended(present_keys: Iterable[str]) -> ChunkReport:
    """D7 扩展裁剪整体验证。缺 12-22-0.blosc 或无专属 manifest/NPY 即 fail closed。"""
    expected = expected_chunk_keys(D7_EXTENDED_CROP)
    present = frozenset(str(k) for k in present_keys)
    report = validate_chunk_inventory(expected, present, asset_id="D7-extended")
    reasons = list(report.reasons)
    if D7_MISSING_KEY not in present:
        reasons.append(
            "输入键集缺历史键 %s，"
            "不得按相邻块推填" % D7_MISSING_KEY)
    # 无专属 manifest / amplitude.npy / 下载日志，无法端到端哈希，维持 fail closed。
    reasons.append("扩展裁剪无专属 manifest.json / amplitude.npy / 日志，无法端到端哈希校验")
    return ChunkReport(
        asset_id=report.asset_id,
        expected_count=report.expected_count,
        present_count=report.present_count,
        missing=report.missing,
        extra=report.extra,
        coverage=report.coverage,
        complete=False,
        status="FAIL_CLOSED",
        reasons=tuple(reasons),
        ignored_extra=report.ignored_extra,
    )


def assert_no_write_to_shared_source(path: str) -> None:
    """拒绝把任何输出写入 D7 共享源目录（含符号链接路径）。"""
    import os
    resolved = os.path.realpath(path)
    for guard in (SHARED_SOURCE_DIR, SHARED_SOURCE_SYMLINK):
        if resolved == guard or resolved.startswith(guard.rstrip("/") + "/"):
            raise PermissionError("禁止写入共享源目录: %s -> %s" % (path, resolved))
