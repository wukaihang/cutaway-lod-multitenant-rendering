"""驻留服务状态 H0–H3 与分阶段代价项（设计 §7.1）。

这些状态描述“一张卡上完成任务所需的资源状态”，是代价查表与驻留状态机的共同键。
"""
from enum import Enum


class HState(str, Enum):
    H0 = "H0"  # 体数据与所需绘制资源均已驻留
    H1 = "H1"  # 体数据驻留，部分字段或绘制状态需要更新
    H2 = "H2"  # 体数据未驻留，需要加载与上传
    H3 = "H3"  # 需要驱逐或替换已有资源才能完成加载


class CostPhase(str, Enum):
    SETUP = "setup"        # 加载/上传/状态转换（含当前请求的加载，只计一次）
    RENDER = "render"      # 绘制
    READBACK = "readback"  # 读回
    ENCODE = "encode"      # 编码（与 GPU 绘制重叠时按实测依赖，不重复累加）


SERVICE_PHASES = (CostPhase.SETUP, CostPhase.RENDER,
                  CostPhase.READBACK, CostPhase.ENCODE)

_HSTATE_LABELS = {
    HState.H0: "体数据与所需绘制资源均已驻留",
    HState.H1: "体数据驻留，部分字段或绘制状态需要更新",
    HState.H2: "体数据未驻留，需要加载与上传",
    HState.H3: "需要驱逐或替换已有资源才能完成加载",
}


def hstate_label(state: HState) -> str:
    return _HSTATE_LABELS.get(state, "未知状态")


__all__ = ["HState", "CostPhase", "SERVICE_PHASES", "hstate_label"]
