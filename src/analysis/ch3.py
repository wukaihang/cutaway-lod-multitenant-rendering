"""Third chapter. One stream per run, one client observation per external input."""
from collections import Counter, defaultdict
from math import isfinite

from src.metrics import compute_latencies, input_coverage
from src.metrics.latency import group_events
from src.protocol import EventKind as K, QualityState, TERMINAL_STATES, clock_difference, reconcile
from src.protocol.events import is_proxy_source

from . import adapter, stats


CLIENT = ("L_first", "L_fine", "L_conv")
SERVER = ("W", "S", "L_srv")
PRESENTATIONS = (K.CLIENT_FINE_PRESENTED, K.CLIENT_CONVERGED)
LOCAL = (K.CLIENT_INPUT, K.CLIENT_PROXY_QUALIFIED, K.CLIENT_PROXY_PRESENTED,
         K.CLIENT_VALID_FIRST, K.CLIENT_CONVERGED)


def _number(value):
    return type(value) in (float, int) and isfinite(value)


def window(meta, name, events, endpoint, issue):
    """Bounds are local to the specified endpoint. Never reuse server bounds on Mac."""
    spec = meta.get(name)
    if spec is None and endpoint == "server":
        spec = meta.get("window")
    if spec is None:
        return None
    lo, hi = spec.get("start"), spec.get("end")
    clocks = {(e.timestamp.host, e.timestamp.domain.value, e.timestamp.endpoint.value)
              for e in events}
    if (not _number(lo) or not _number(hi) or hi <= lo or len(clocks) > 1 or
            any(ep != endpoint or domain == "logical" or host != spec.get("host", host)
                or domain != spec.get("domain", domain)
                for host, domain, ep in clocks)):
        issue("invalid_window", name)
        return None
    return lo, hi


def inside(e, bounds):
    return bounds is None or bounds[0] <= e.timestamp.value < bounds[1]


def _audit(data, events, terminals, issue):
    """Check optional request / feedback evidence without manufacturing an arrival."""
    records = defaultdict(list)
    keys = {}
    for e in events:
        if e.request_id and e.kind not in LOCAL and not is_proxy_source(e.payload):
            keys[e.request_id] = (e.session_id, e.input_seq)
            records[e.request_id].append(e.payload)
    for t in terminals:
        if not t.is_proxy:
            records[t.request_id].append(t.to_dict())
    for r in data["feedbacks"]:
        if not is_proxy_source(r):
            records[r.get("request_id")].append(r)
    requests = {}
    for r in data["requests"]:
        rid = r.get("request_id")
        if rid in requests:
            issue("request_duplicate", rid)
        requests[rid] = r
        records[rid].append(r)

    conflicts = set()
    for rid, evidence in records.items():
        key = keys.get(rid)
        if not key:
            issue("request_without_event", rid)
            continue
        required = requests.get(rid, {}).get("min_quality")
        seen = {}
        for record in evidence:
            version = record.get("version") or {}
            for item in (record, version):
                if any(item.get(k) is not None and item[k] != expected
                       for k, expected in zip(("session_id", "input_seq"), key)):
                    conflicts.add(rid)
            for field in ("version", "quality", "payload_sha256", "scene_state"):
                value = record.get(field)
                if value is not None and seen.setdefault(field, value) != value:
                    conflicts.add(rid)
        if required and "quality" in seen:
            try:
                if not QualityState(**seen["quality"]).meets(QualityState(**required)):
                    conflicts.add(rid)
            except (TypeError, ValueError):
                conflicts.add(rid)
    for rid in sorted(conflicts):
        issue("request_evidence_mismatch", rid)
    return conflicts


def _quantiles(rows, names, spec):
    out = {}
    for name in names:
        samples = [r["latencies"][name] for r in rows]
        usable = [s for s in samples if s["status"] == "ok"]
        out[name] = {
            "quantiles": stats.quantile_table([s["value_seconds"] for s in usable], spec),
            "n": len(usable), "levels": sorted({s["level"] for s in usable}),
            "invalid_clock_count": sum(s["status"] == "clock_incomparable" for s in samples),
        }
    return out


def _coverage(events):
    result = input_coverage(events).to_dict()
    result["client_inputs"] = result["inputs"]
    result["inputs_without_cloud_request"] = result["inputs"] - result["cloud_request_hits"]
    return result


def _rows(events, terms, conflicts, closed, issue):
    # Reconciliation has already retained all arrivals. A duplicated arrival cannot
    # supply a unique start for server timing. Keep the input and its cloud flag.
    duplicate = {rid for rid, n in Counter(e.request_id for e in events
                                           if e.kind == K.SERVER_ARRIVAL).items() if n > 1}
    seen = set()
    accepted = []
    for e in events:
        if e.kind == K.SERVER_ARRIVAL:
            if e.request_id in seen:
                continue
            seen.add(e.request_id)
        if e.request_id in conflicts and e.kind in PRESENTATIONS:
            continue
        accepted.append(e)
    groups, starts, _ = group_events(accepted)
    last = defaultdict(lambda: -1)
    for session, seq in starts:
        last[session] = max(last[session], seq)
    clients, requests = [], []
    by_id = defaultdict(list)
    for t in terms:
        if not t.is_proxy:
            by_id[t.request_id].append(t.to_dict())
    for key, group in sorted(groups.items()):
        session, seq = key
        ids = sorted({e.request_id for e in group if e.request_id is not None})
        cloud = {e.request_id for e in group if e.kind not in LOCAL and not is_proxy_source(e.payload)}
        # compute_latencies normally takes a whole run. On this partition, enforce
        # the same last-input rule before evaluating individual requests.
        selected = [e for e in group if e.kind != K.CLIENT_VALID_FIRST
                    and (e.kind != K.CLIENT_CONVERGED or seq == last[session])]
        observations = []
        identity = {"session_id": session, "input_seq": seq}
        for rid in ids or [None]:
            metrics = compute_latencies(selected, rid, input_key=key).to_dict()
            observations.append(metrics)
            if rid in cloud:
                if rid in duplicate:
                    for m in SERVER:
                        metrics[m].update(status="ambiguous_arrival", value_seconds=None)
                requests.append(dict(identity, request_id=rid, terminals=by_id[rid],
                                     latencies={m: metrics[m] for m in SERVER}))
        if key not in starts:
            issue("missing_input", key)
            continue
        def earliest(m):
            return min((o[m] for o in observations),
                       key=lambda s: (s["status"] != "ok", s["status"] == "missing_event",
                                      s["value_seconds"], s["end_event_id"] or ""))
        lat = {m: earliest(m) for m in CLIENT}
        first = lat["L_first"]
        markers = [e for e in group if e.kind == K.CLIENT_VALID_FIRST]
        source = next((e for e in group if e.event_id == first["end_event_id"]), None)
        if len(markers) > 1 or any(first["status"] != "ok" or
                m.payload.get("source_event_id") != first["end_event_id"] or
                not clock_difference(source.timestamp, m.timestamp)[0] for m in markers):
            issue("invalid_first_marker", key)
        states = [t["state"] for rid in cloud for t in by_id[rid]]
        if lat["L_fine"]["status"] == "ok":
            outcome = "presented"
        elif not cloud:
            outcome = "no_cloud"
        elif not closed or any(not by_id[rid] for rid in cloud):
            outcome = "right_censored" if not closed else "missing_terminal"
        elif any(s in ("failed", "rejected", "expired", "superseded") for s in states):
            outcome = "failed"
        else:
            outcome = "missing_presentation"
        clients.append(dict(identity, request_ids=sorted(cloud), latencies=lat,
                            input_event_id=starts[key].event_id, fine_outcome=outcome))
    return clients, requests, accepted, starts


def _measures(data, events, issue):
    measures = defaultdict(list)
    for record in data["metrics"]:
        measures[record.get("metric_id")].append(record.get("value"))

    def single(name):
        values = measures.get(name, [])
        if not values:
            return None
        if len(values) != 1 or not _number(values[0]) or values[0] < 0:
            issue("invalid_measure", name)
            return None
        return values[0]

    sizes = [e.payload.get("png_bytes") for e in events if e.kind == K.SERVER_ENCODE_DONE]
    size = sum(sizes) if sizes and all(type(v) is int and v >= 0 for v in sizes) else None
    quality = {}
    for name in ("psnr", "ssim", "abs_error", "boundary_f1", "category_accuracy", "minority_retention"):
        samples = [v for v in measures.get(name, []) if _number(v)]
        quality[name] = {"n": len(samples), "mean": stats.aggregate(samples)}
    return {"quality": quality, "metrics": data["metrics"],
            "bytes": {"encoded_png_bytes": size, "bytes_per_session": single("bytes_per_session")},
            "initialization": {"init_bytes": single("init_bytes"), "init_seconds": single("init_seconds")}}


def one_run(run_id, data, config, diagnostics):
    meta = data["meta"] or {}
    issues = []

    def issue(category, detail):
        item = {"category": category, "run": run_id, "detail": detail}
        issues.append(item)
        diagnostics["anomalies"].append(item)

    events, terms = [], []
    for field, target, decode in (("events", events, adapter.event_from_dict),
                                   ("terminals", terms, adapter.terminal_from_dict)):
        for raw in data[field]:
            try:
                target.append(decode(raw))
            except (KeyError, ValueError, TypeError) as exc:
                issue(field + "_decode_error", str(exc))
    closed = meta.get("window_closed") is True
    arrivals = [e for e in events if e.kind == K.SERVER_ARRIVAL and not is_proxy_source(e.payload)]
    all_report = reconcile([e.request_id for e in arrivals], terms, window_closed=closed)
    inputs = [e for e in events if e.kind == K.CLIENT_INPUT]
    encodes = [e for e in events if e.kind == K.SERVER_ENCODE_DONE and not is_proxy_source(e.payload)]
    iw = window(meta, "input_window", inputs, "client", issue)
    aw = window(meta, "arrival_window", arrivals, "server", issue)
    cw = window(meta, "completion_window", encodes, "server", issue)
    cohort = [e.request_id for e in arrivals if inside(e, aw)]
    ids = set(cohort)
    cohort_terms = [t for t in terms if not t.is_proxy and t.request_id in ids]
    win_report = reconcile(cohort, cohort_terms, window_closed=closed)
    conflicts = _audit(data, events, terms, issue)
    clients, requests, accepted, starts = _rows(events, terms, conflicts, closed, issue)
    spec = config["quantiles"]

    def phase(bounds, ready=None):
        def include(key):
            return key in starts and inside(starts[key], bounds) and (
                ready is None or starts[key].timestamp.value >= ready)
        rows = [r for r in clients if include((r["session_id"], r["input_seq"]))]
        selected = [e for e in accepted if include((e.session_id, e.input_seq))]
        return {"coverage": _coverage(selected), "latencies": _quantiles(rows, CLIENT, spec)}

    complete = phase(None)
    observed = phase(iw)
    ready = meta.get("proxy_ready_at")
    post = phase(iw, ready) if _number(ready) and iw else None
    observed["latencies"].update(_quantiles([r for r in requests if r["request_id"] in ids],
                                            SERVER, spec))
    diagnostics["clock_invalid_count"] += sum(
        m["invalid_clock_count"] for m in observed["latencies"].values())
    ontime = {t.request_id for t in terms if not t.is_proxy and t.state.value == "ontime"}
    successful = {t.request_id for t in terms if not t.is_proxy and t.state.value in ("ontime", "late")}
    encoded = [e.request_id for e in encodes]
    if len(set(encoded)) != len(encoded) or successful.difference(encoded):
        issue("ambiguous_or_missing_encoding", sorted(successful.difference(encoded)))
    if set(encoded).difference(all_report.arrival_counts):
        issue("encoding_without_arrival", sorted(set(encoded).difference(all_report.arrival_counts)))
    measures = _measures(data, encodes, issue)
    completed = [e.request_id for e in encodes if inside(e, cw)] if cw else None
    drain = [e.request_id for e in encodes if e.timestamp.value >= cw[1]] if cw else None
    ok = all_report.conserved and win_report.conserved and not issues
    rates = {"arrivals_window": len(cohort), "counts": win_report.counts,
             "completions_window": completed, "drain_completions": drain,
             "goodput": None, "raw_throughput": None}
    for state in TERMINAL_STATES:
        rates[state + "_rate"] = stats.safe_ratio(win_report.counts[state], len(cohort)) if (
            all_report.conserved and win_report.conserved) else None
    if ok and cw and arrivals:
        duration = cw[1] - cw[0]
        rates["goodput"] = len(ontime.intersection(completed)) / duration
        rates["raw_throughput"] = len(completed) / duration
    return {
        "run_id": run_id, "has_metadata": data["meta"] is not None, "orphan": data["orphan"],
        "method": meta.get("method"), "block_id": meta.get("block_id"), "role": meta.get("role"),
        "fixed_conditions": {k: meta.get(k) for k in config["pairing"]["fixed_fields"]},
        "window": aw, "input_window": iw, "completion_window": cw,
        "reconciliation_all": all_report.to_dict(), "reconciliation_window": win_report.to_dict(),
        "inputs": clients, "requests": requests, **observed, **measures,
        "full_session": complete, "proxy_ready": post, "rates": rates,
        "issues": issues, "valid_for_pairing": ok and meta.get("failure") is None,
        "failure": meta.get("failure"),
        "tail_shortfalls": {name: [q for q, x in item["quantiles"].items()
                                    if x["status"] != "estimable"]
                            for name, item in observed["latencies"].items()},
    }


def pair_runs(runs, config):
    """Match one and only one independent run per arm; retain excluded run IDs."""
    by_block = defaultdict(lambda: defaultdict(list))
    violations, blocks = [], []
    for r in runs:
        if not r["block_id"]:
            violations.append("missing block_id: %s" % r["run_id"])
            continue
        by_block[r["block_id"]][r["method"]].append(r)
    summaries = {}
    for c in config["comparisons"]:
        if c.get("chapter") != "ch3":
            continue
        cid = c["id"]
        diffs = defaultdict(list)
        for bid, arms in by_block.items():
            baseline, treatment = arms[c["baseline"]], arms[c["treatment"]]
            block = {"block_id": bid, "comparisons": [],
                     "run_ids": [r["run_id"] for r in baseline + treatment]}
            blocks.append(block)
            if len(baseline) != 1 or len(treatment) != 1:
                violations.append("%s/%s missing or duplicate arm: %s" % (cid, bid, block["run_ids"]))
                continue
            b, t = baseline[0], treatment[0]
            fixed = b["fixed_conditions"]
            mismatch = [k for k, v in fixed.items() if v in (None, "") or v != t["fixed_conditions"][k]]
            if mismatch or not (b["valid_for_pairing"] and t["valid_for_pairing"]):
                violations.append("%s/%s invalid run or fixed conditions: %s" % (cid, bid, mismatch))
                continue
            bq, tq = [r["latencies"]["L_first"]["quantiles"]["p95"] for r in (b, t)]
            delta = stats.paired_diffs([(tq["value"], bq["value"])])
            status = ("undefined" if not delta else
                      "estimable" if bq["status"] == tq["status"] == "estimable" else "descriptive_only")
            block["comparisons"].append({
                "id": cid, "scene_id": fixed["scene_id"], "baseline_run_id": b["run_id"],
                "treatment_run_id": t["run_id"], "baseline_value": bq["value"],
                "treatment_value": tq["value"], "primary_quantile_status": status,
                "difference_seconds": delta[0] if delta else None,
            })
            if delta:
                diffs[fixed["scene_id"]].extend(delta)
        minimum = config["validity"]["min_independent_repeats"]
        scenes = {scene: {"n_blocks": len(values), "median_difference_seconds": stats.percentile(values, .5),
                          "insufficient_repeats": len(values) < minimum}
                  for scene, values in diffs.items()}
        summaries[cid] = {"n_blocks": sum(len(values) for values in diffs.values()), "scenes": scenes,
                          "equal_scene_median_seconds": stats.percentile(
                              [s["median_difference_seconds"] for s in scenes.values()], .5)}
    return {"blocks": blocks, "violations": violations}, summaries
