"""事件接口对接：使用已落地的 src.protocol；src.metrics 尚缺，留可核验的衔接点。

本层只做反序列化、终态对账与时钟判定，不实现任何渲染或调度逻辑。
"""
from src import protocol as _protocol


def protocol_contract():
    return {
        "module": "src.protocol",
        "status": "available",
        "event_kinds": [k.value for k in _protocol.EventKind],
        "terminal_states": list(_protocol.TERMINAL_STATES),
        "failure_reasons": list(_protocol.FAILURE_REASONS),
        "clock_domains": [d.value for d in _protocol.ClockDomain],
    }


def metrics_bridge_status():
    """src.metrics 若后续补充再检查衔接；当前以可核验状态登记，不臆造其事件。"""
    try:
        import src.metrics as _m  # noqa: F401
    except ImportError:
        return {
            "available": False,
            "status": "src.metrics 尚未落地；本层仅从 src.protocol 事件推导指标，"
                      "待其落地后按字段依赖表核对事件类型再衔接",
        }
    kinds = getattr(_m, "METRIC_EVENT_KINDS", None)
    if kinds is None:
        kinds = getattr(_m, "EVENT_KINDS", [])
    return {"available": True, "event_kinds": [str(k) for k in kinds]}


def event_from_dict(data):
    return _protocol.Event.from_dict(data)


def terminal_from_dict(data):
    return _protocol.TerminalRecord.from_dict(data)


def reconcile(arrival_ids, records):
    return _protocol.reconcile(arrival_ids, records)


def clock_difference(a, b):
    return _protocol.clock_difference(a, b)


EVENT_KIND = _protocol.EventKind
