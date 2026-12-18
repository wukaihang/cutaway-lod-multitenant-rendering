"""SHA-256 流式哈希与审计截断记录的比对。"""
import hashlib
import os
from typing import Tuple

DEFAULT_CHUNK_BYTES = 16 * 1024 * 1024  # 16 MiB，与 ENG-001 审计口径一致


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: str, chunk_bytes: int = DEFAULT_CHUNK_BYTES) -> Tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with open(path, "rb") as handle:
        while True:
            block = handle.read(chunk_bytes)
            if not block:
                break
            size += len(block)
            digest.update(block)
    return digest.hexdigest(), size


def hash_matches(recorded, computed: str, algorithm: str = "sha256") -> bool:
    """比对记录值与重算值。recorded 允许审计里的 "前…后" 截断写法。

    完整值必须逐字节相等；截断值要求 computed  simultaneously 以该前缀开头、以后缀结尾，
    且前后缀长度之和不超过 computed 长度（避免错配）。
    """
    if not recorded:
        return False
    recorded = str(recorded).strip()
    computed = str(computed).strip().lower()
    if "…" in recorded or "..." in recorded:
        sep = "…" if "…" in recorded else "..."
        prefix, suffix = recorded.split(sep, 1)
        prefix = prefix.strip().lower()
        suffix = suffix.strip().lower()
        if len(prefix) + len(suffix) > len(computed):
            return False
        return computed.startswith(prefix) and computed.endswith(suffix)
    normalized = recorded.lower()
    if normalized.startswith(algorithm + ":"):
        normalized = normalized.split(":", 1)[1]
    return normalized == computed
