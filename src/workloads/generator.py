"""确定性外部到达流生成与物化（W1–W6，顶层设计 §7.4）。

- 到达与截止期用**逻辑 tick**表示，不伪造秒数；绝对尺度 seconds_per_tick 必须由调用方
  提供（正式运行来自 E4-1/C_ref，离线自检来自标注为 synthetic 的夹具）；
- 生成函数只调用一次，随后把同一到达流交给所有调度器，保证配对公平；
- 不读取原始数据、不运行渲染、不产生任何实验数值。
"""
import random
from dataclasses import dataclass
from typing import List, Mapping, Optional, Sequence, Tuple

from .spec import TASK_BINDINGS, WorkloadSpec, validate_task_class


@dataclass(frozen=True)
class Arrival:
    """一条外部到达输入：逻辑时间 + 身份 + 任务类；不含任何服务耗时。"""
    index: int
    tenant_id: str
    task_class: str
    arrival_tick: int
    deadline_tick: Optional[int]
    session_id: str
    input_seq: int
    interaction_phase: str
    asset_override: Optional[str] = None  # W5 热点转移时指定真实测区，仅覆盖编号

    def to_dict(self) -> dict:
        return {"index": self.index, "tenant_id": self.tenant_id,
                "task_class": self.task_class, "arrival_tick": self.arrival_tick,
                "deadline_tick": self.deadline_tick, "session_id": self.session_id,
                "input_seq": self.input_seq,
                "interaction_phase": self.interaction_phase,
                "asset_override": self.asset_override}


def _tenants(spec: WorkloadSpec) -> List[str]:
    if spec.tenant_weights:
        return sorted(spec.tenant_weights)
    return ["t%02d" % i for i in range(1, spec.tenant_scale + 1)]


def _task_class_at(spec: WorkloadSpec, i: int, rng: random.Random) -> str:
    classes = spec.task_classes
    if spec.arrival_pattern == "heterogeneous":
        # 轮转 + 有界抖动，避免某类任务长期缺席；不含耗时信息。
        return classes[(i + rng.randint(0, 1)) % len(classes)]
    return classes[i % len(classes)]


def _asset_override(spec: WorkloadSpec, tick: int) -> Optional[str]:
    if spec.arrival_pattern != "hotspot_shift" or not spec.hotspot_assets:
        return None
    block = max(1, spec.horizon_ticks // max(1, len(spec.hotspot_assets)))
    idx = min(len(spec.hotspot_assets) - 1, tick // block)
    return spec.hotspot_assets[idx]


def generate(spec: WorkloadSpec, pressure_level: float = 0.85,
             seed: Optional[int] = None) -> Tuple[Arrival, ...]:
    """生成一条可冻结的外部到达流。pressure_level 按设计 §7.4 的 C_ref 倍数缩放间隔。"""
    if pressure_level <= 0:
        raise ValueError("pressure_level 必须为正（0.50/0.85/1.15 档待 E4-1 标定）")
    if pressure_level not in spec.pressure_levels:
        raise ValueError("压力档 %r 不在冻结集合 %r" %
                         (pressure_level, list(spec.pressure_levels)))
    for cls in spec.task_classes:
        validate_task_class(cls)

    rng = random.Random(spec.seed if seed is None else seed)
    tenants = _tenants(spec)
    # 到达率 = level * C_ref，故间隔 ∝ 1/level；tick 为逻辑单位。
    step = max(1, int(round(spec.base_interarrival_ticks / pressure_level)))
    out: List[Arrival] = []
    tick = 0
    seq_by_tenant = {t: 0 for t in tenants}

    while tick <= spec.horizon_ticks:
        if spec.arrival_pattern == "burst":
            burst = [tick] * spec.burst_size
            tick += spec.burst_gap_ticks
        else:
            jitter = rng.randint(0, 1) if spec.arrival_pattern in (
                "heterogeneous", "closed_loop") else 0
            burst = [tick + jitter]
            tick += step

        for t in burst:
            i = len(out)
            tenant = tenants[i % len(tenants)]
            cls = spec.task_classes[i % len(spec.task_classes)]
            seq_by_tenant[tenant] += 1
            deadline = (t + spec.deadline_slack_ticks
                        if spec.deadline_slack_ticks is not None else None)
            out.append(Arrival(
                index=i, tenant_id=tenant, task_class=cls,
                arrival_tick=t, deadline_tick=deadline,
                session_id="s-%s" % tenant, input_seq=seq_by_tenant[tenant],
                interaction_phase=("closed_loop" if spec.closed_loop else "steady"),
                asset_override=(spec.hotspot_assets[
                    (t // max(1, spec.horizon_ticks // len(spec.hotspot_assets)))
                    % len(spec.hotspot_assets)] or None)
                if spec.hotspot_assets else None,
            ))
    return tuple(out)


def _scene(arrival: Arrival):
    from src.protocol.states import SceneState
    binding = TASK_BINDINGS[arrival.task_class]
    assets = binding.assets
    if arrival.asset_override:
        assets = (arrival.asset_override,)
    field = binding.field
    if len(assets) > 1:
        field = binding.field + "+multi"
    return SceneState(
        data_version=binding.data_version, field=field,
        camera={"layout": binding.layout, "phase": arrival.interaction_phase},
        clipping={}, transfer_function_id="tf-fixed-for-offline-check",
        layout=binding.layout, view_set=binding.view_set,
    )


def materialize(arrivals: Sequence[Arrival], seconds_per_tick: float,
                source: str) -> list:
    """把逻辑到达转为 RenderRequest。

    seconds_per_tick 与其来源必须由调用方给出；source 为空时拒绝转换，
    避免以默认时间尺度伪造实验数值。时间戳保持 LOGICAL 域，不冒充物理秒。
    """
    from src.protocol.clock import ClockDomain, Endpoint, Timestamp
    from src.protocol.request import RenderRequest
    from src.protocol.states import ProxyLevel, QualityState, RequestVersion

    if not source or not str(source).strip():
        raise ValueError("materialize 需要 seconds_per_tick 的来源标记，拒绝无来源时间尺度")
    if isinstance(seconds_per_tick, bool) or not isinstance(seconds_per_tick, (int, float)) \
            or seconds_per_tick <= 0:
        raise ValueError("seconds_per_tick 必须为正数")

    reqs = []
    for a in arrivals:
        created = Timestamp(float(a.arrival_tick), ClockDomain.LOGICAL,
                            Endpoint.CLIENT, "synthetic-arrival", source)
        deadline = None
        deadline_clock = None
        if a.deadline_tick is not None:
            deadline = Timestamp(float(a.deadline_tick), ClockDomain.LOGICAL,
                                 Endpoint.CLIENT, "synthetic-arrival", source)
            deadline_clock = "logical_tick->seconds:%s" % source
        reqs.append(RenderRequest(
            request_id="%s-%d" % (a.tenant_id, a.index),
            session_id=a.session_id, input_seq=a.input_seq,
            tenant_id=a.tenant_id, scene_state=_scene(a),
            version=RequestVersion(a.session_id, a.input_seq, 0),
            min_quality=QualityState(ProxyLevel.P0.value, 16, 16, 4.0, "png", False),
            target_quality=QualityState(ProxyLevel.P3.value, 1920, 1080, 1.0, "png", True),
            interaction_phase=a.interaction_phase,
            created_at=created, deadline=deadline, deadline_clock=deadline_clock,
            arrival=created,
            service_hint={"task_class": a.task_class,
                          "asset_override": a.asset_override or "",
                          "arrival_tick": a.arrival_tick,
                          "deadline_tick": a.deadline_tick,
                          "time_source": source},
        ))
    return reqs


def deadline_offset_seconds(arrival: Arrival, now_tick: int,
                            seconds_per_tick: float, source: str) -> Optional[float]:
    """d - now（秒）。仅由逻辑 tick 差与带来源的时间尺度换算，不含未来信息。"""
    if arrival.deadline_tick is None:
        return None
    if not source:
        raise ValueError("deadline_offset_seconds 需要来源标记")
    return max(0.0, (arrival.deadline_tick - now_tick) * seconds_per_tick)


__all__ = ["Arrival", "generate", "materialize", "deadline_offset_seconds"]
