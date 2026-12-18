"""Small, hand-checkable protocol trace. No measured values."""
from src.protocol import ClockDomain, Endpoint, Event, EventKind, TerminalRecord, TerminalState, Timestamp


def fixture(duplicate=False):
    records = [{
        "type": "run", "run_id": "hand", "method": "B3-2", "block_id": "b",
        "input_fingerprint": "synthetic", "seed": 1, "initial_state": "cold",
        "link_profile": "fixture", "hardware": "CPU", "config_hash": "draft",
        "scene_id": "demo", "window_closed": True,
        "input_window": {"start": 100, "end": 110},
        "arrival_window": {"start": 0, "end": 10},
        "completion_window": {"start": 0, "end": 10},
        "window": {"start": 0, "end": 10}, "proxy_ready_at": 104,
    }]

    def stamp(t, server=True):
        return Timestamp(t, ClockDomain.HOST_MONOTONIC,
                         Endpoint.SERVER if server else Endpoint.CLIENT,
                         "srv" if server else "mac")

    def add(kind, t, seq, rid=None, session="A", **payload):
        eid = "e%d" % len(records)
        event = Event(eid, EventKind(kind), stamp(t, kind.startswith("server_")),
                      rid, session, seq, payload=payload)
        records.append({"type": "event", "run_id": "hand", "event": event.to_dict()})
        return eid

    def term(rid, state, time, seq, session="A"):
        terminal = TerminalRecord(rid, TerminalState(state), "", stamp(time),
                                  session_id=session, input_seq=seq)
        records.append({"type": "terminal", "run_id": "hand", "record": terminal.to_dict()})

    add("client_input", 100, 1)
    first = add("client_proxy_qualified", 101, 1)
    add("client_valid_first", 102, 1, source_event_id=first)
    add("server_arrival", -1, 1, "r1")
    add("server_queue_exit", 0, 1, "r1")
    add("server_encode_done", 1, 1, "r1", png_bytes=50)
    add("client_fine_presented", 103, 1, "r1")
    term("r1", "late", 2, 1)
    add("server_arrival", 1, 1, "r2")
    if duplicate:
        add("server_arrival", 2, 1, "r2")
    add("server_encode_done", 4, 1, "r2", png_bytes=60)
    add("client_fine_presented", 102, 1, "r2")
    term("r2", "ontime", 5, 1)
    add("client_input", 100, 1, session="B")
    add("client_proxy_qualified", 104, 1, session="B")
    add("client_input", 104, 2)
    add("client_input", 105, 3)
    add("server_arrival", 5, 3, "r3")
    add("server_queue_exit", 6, 3, "r3")
    add("server_data_ready", 7, 3, "r3")
    term("r3", "failed", 8, 3)
    add("client_input", 106, 4)
    add("server_arrival", 8, 4, "r4")
    add("server_queue_exit", 9, 4, "r4")
    add("server_encode_done", 11, 4, "r4", png_bytes=70)
    add("client_fine_presented", 109, 4, "r4")
    add("client_converged", 111, 4, "r4", stable=True, target_met=True)
    term("r4", "ontime", 12, 4)
    for name, value in (("ssim", 0.8), ("init_bytes", 12), ("init_seconds", 2),
                        ("bytes_per_session", 212)):
        records.append({"type": "metric", "run_id": "hand", "metric_id": name, "value": value})
    return records
