"""DELEGATE-ENG-008 统一统计与实验有效性检查（设计 §8）。

只从 src.protocol 事件与预注册配置推导统计量，不采集、不伪造性能数值。
对外入口：analyze(records, config, fields_cfg) -> report dict。
"""
from .analyze import (
    analyze, analyze_ch3, load_bundle, load_json, validate_fields, group_runs,
)
from .validity import ConclusionGate
from . import stats, adapter

__all__ = [
    "analyze", "analyze_ch3", "load_bundle", "load_json", "validate_fields", "group_runs",
    "ConclusionGate", "stats", "adapter",
]
