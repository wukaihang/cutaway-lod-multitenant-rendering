"""DELEGATE-ENG-008 离线统计编排。

输入 JSONL 运行包（事件来自 src.protocol.Event / TerminalRecord），按预注册配置计算：
六终态对账、覆盖率与窗口、按时率/有效吞吐、分位数（含未观测判定）、
公平与零交付、截尾恢复、严格配对块、独立运行块 bootstrap、输入不足门控。
本模块不采集、不生成、不填补任何性能数值。
"""
import json
from collections import defaultdict
from pathlib import Path

from . import adapter, ch3, stats, validity

EK = adapter.EVENT_KIND


def load_json(path):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def load_bundle(path):
    records = []
    with open(path, "r", encoding="utf-8") as fh:
        for lineno, line in enumerate(fh, 1):
            line = line.strip()
            if not line:
                continue
            obj = json.loads(line)
            obj["_lineno"] = lineno
            records.append(obj)
    return records


def _getpath(obj, path):
    cur = obj
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def validate_fields(records, fields_cfg):
    """按字段依赖清单校验输入记录；返回缺失字段列表。"""
    missing = []
    specs = fields_cfg.get("records", {})
    by_type = defaultdict(list)
    for rec in records:
        by_type[rec.get("type")].append(rec)
    for rtype, spec in specs.items():
        for field_path in spec.get("required_fields", []):
            for obj in by_type.get(rtype, []):
                if _getpath(obj, field_path) is None:
                    missing.append({
                        "type": rtype,
                        "line": obj.get("_lineno"),
                        "field": field_path,
                    })
    return missing


def group_runs(records):
    """以独立运行为统计单元归组；孤立记录显式登记，不丢弃。"""
    runs = {}

    def blank():
        return {"meta": None, "events": [], "terminals": [],
                "requests": [], "feedbacks": [], "metrics": [], "orphan": False}

    for rec in records:
        if rec.get("type") == "run":
            rid = rec.get("run_id")
            if rid in runs:
                raise ValueError("重复 run_id: %s" % rid)
            runs[rid] = blank()
            runs[rid]["meta"] = rec
    for rec in records:
        rtype = rec.get("type")
        if rtype == "run":
            continue
        rid = rec.get("run_id")
        if rid not in runs:
            runs[rid] = blank()
            runs[rid]["orphan"] = True
        target = runs[rid]
        if rtype == "event":
            target["events"].append(rec.get("event", rec))
        elif rtype == "terminal":
            target["terminals"].append(rec.get("record", rec))
        elif rtype == "request":
            target["requests"].append(rec.get("record", rec))
        elif rtype == "feedback":
            target["feedbacks"].append(rec.get("record", rec))
        elif rtype == "metric":
            target["metrics"].append(rec)
    return runs


def _match_key(event, key):
    if key == "input_seq":
        return event.input_seq
    if key == "request_id":
        return event.request_id
    if key == "event_id":
        return event.event_id
    return event.payload.get(key)


def _in_window(value, window):
    if window is None:
        return True
    lo, hi = window
    return lo <= float(value) <= hi


def _window_from_config(config):
    wcfg = config.get("window", {})
    if not wcfg.get("require_explicit_window", True):
        return None
    start = wcfg.get("start")
    end = wcfg.get("end")
    if start is None or end is None:
        return None  # 用每运行自带 window 再补，见 analyze()
    return (float(start), float(end))


def _latencies(events, config, diagnostics, run_id):
    out = {}
    for name, definition in config.get("latency_metrics", {}).items():
        start_kind = definition["start"]
        end_kind = definition["end"]
        match_key = definition.get("match", "request_id")
        starts, ends = {}, {}
        for ev in events:
            if ev.kind.value == start_kind:
                key = _match_key(ev, match_key)
                if key is not None and key not in starts:
                    starts[key] = ev.timestamp
            elif ev.kind.value == end_kind:
                key = _match_key(ev, match_key)
                if key is not None and key not in ends:
                    ends[key] = ev.timestamp
        values, levels, invalid = [], [], 0
        for key in sorted(set(starts) & set(ends), key=str):
            ok, note, level = adapter.clock_difference(starts[key], ends[key])
            if not ok:
                invalid += 1
                diagnostics["clock_invalid_count"] += 1
                diagnostics["anomalies"].append({
                    "category": "clock_invalid", "run": run_id,
                    "metric": name, "key": key, "detail": note,
                })
                continue
            values.append(ends[key].value - starts[key].value)
            levels.append(level)
        if starts and ends:
            for key in set(starts) ^ set(ends):
                diagnostics["anomalies"].append({
                    "category": "latency_endpoint_missing", "run": run_id,
                    "metric": name, "key": key,
                })
        out[name] = {
            "quantiles": stats.quantile_table(values, config.get("quantiles", {})),
            "n": len(values),
            "levels": sorted(set(levels)),
            "invalid_clock_count": invalid,
        }
    return out


def _anomalies_from_reconciliation(report, run_id, diagnostics):
    for violation in report.violations:
        if "到达重复" in violation:
            category = "arrival_duplicate"
        elif "不互斥" in violation:
            category = "terminal_duplicate"
        elif "无对应到达" in violation:
            category = "terminal_without_arrival"
        elif "未知终态" in violation:
            category = "unknown_terminal"
        else:
            category = "terminal_other"
        diagnostics["anomalies"].append({
            "category": category, "run": run_id, "detail": violation,
        })
    for rid in report.pending:
        diagnostics["anomalies"].append({
            "category": "missing_terminal" if report.window_closed else "pending_window_open", "run": run_id, "request_id": rid,
        })


def _count_ratio(numerator, denominator, name, run_id, diagnostics):
    value = stats.safe_ratio(numerator, denominator)
    if value is None:
        diagnostics["zero_denominators"].append(
            {"run": run_id, "metric": name, "numerator": numerator,
             "denominator": denominator})
    return value


def _one_run(run_id, data, config, diagnostics):
    meta = data["meta"]
    events = []
    for raw in data["events"]:
        try:
            events.append(adapter.event_from_dict(raw))
        except Exception as exc:  # 损坏事件登记为异常，不静默丢弃
            diagnostics["anomalies"].append({
                "category": "event_decode_error", "run": run_id,
                "detail": "%s: %s" % (type(exc).__name__, exc),
            })
    window_cfg = config.get("window", {})
    window = _window_from_config(config)
    if window is None and meta is not None:
        w = meta.get("window") or {}
        if w.get("start") is not None and w.get("end") is not None:
            window = (float(w["start"]), float(w["end"]))
    if window is not None and window[1] <= window[0]:
        diagnostics["anomalies"].append({
            "category": "invalid_window", "run": run_id, "detail": str(window)})
        window = None

    # 到达集合：请求记录 ∪ SERVER_ARRIVAL 事件
    arrivals = set()
    arrival_time = {}
    for req in data["requests"]:
        rid = req.get("request_id")
        if not rid:
            continue
        arrivals.add(rid)
        arr = req.get("arrival") or {}
        if arr.get("value") is not None:
            arrival_time[rid] = float(arr["value"])
    for ev in events:
        if ev.kind == EK.SERVER_ARRIVAL and ev.request_id:
            arrivals.add(ev.request_id)
            arrival_time.setdefault(ev.request_id, ev.timestamp.value)

    terminals = []
    for raw in data["terminals"]:
        try:
            terminals.append(adapter.terminal_from_dict(raw))
        except Exception as exc:
            diagnostics["anomalies"].append({
                "category": "terminal_decode_error", "run": run_id,
                "detail": "%s: %s" % (type(exc).__name__, exc),
            })

    recon_all = adapter.reconcile(arrivals, terminals)
    _anomalies_from_reconciliation(recon_all, run_id, diagnostics)

    if window is None:
        win_arrivals = set(arrivals)
    else:
        win_arrivals = {rid for rid in arrivals
                        if rid in arrival_time and _in_window(arrival_time[rid], window)}
    win_terms = [t for t in terminals if t.request_id in win_arrivals]
    out_window = [t for t in terminals if t.request_id not in win_arrivals]
    diagnostics["out_of_window_terminals"] += len(out_window)
    for t in out_window:
        diagnostics["anomalies"].append({
            "category": "out_of_window_terminal", "run": run_id,
            "request_id": t.request_id,
        })
    recon_win = adapter.reconcile(win_arrivals, win_terms)

    latencies = _latencies(events, config, diagnostics, run_id)

    # 覆盖率：以外部输入为分母；未产生云端请求的输入必须被记录
    inputs = [e for e in events if e.kind == EK.CLIENT_INPUT]
    input_keys = {e.input_seq for e in inputs}
    valid_first = {_match_key(e, "input_seq")
                   for e in events if e.kind == EK.CLIENT_VALID_FIRST}
    fine = {_match_key(e, "input_seq")
            for e in events if e.kind == EK.CLIENT_FINE_PRESENTED}
    cloud_kinds = {EK.UPLINK_SENT.value, EK.SERVER_ARRIVAL.value}
    cloud = {_match_key(e, "input_seq")
             for e in events if e.kind.value in cloud_kinds}
    n_inputs = len(inputs)
    valid_hits = len(valid_first & input_keys)
    fine_hits = len(fine & input_keys)
    cloud_hits = len(cloud & input_keys)
    coverage = {
        "client_inputs": n_inputs,
        "valid_first_hits": valid_hits,
        "fine_hits": fine_hits,
        "cloud_request_hits": cloud_hits,
        "valid_first_coverage": _count_ratio(
            valid_hits, n_inputs, "valid_first_coverage", run_id, diagnostics),
        "fine_coverage": _count_ratio(
            fine_hits, n_inputs, "fine_coverage", run_id, diagnostics),
        "cloud_request_coverage": _count_ratio(
            cloud_hits, n_inputs, "cloud_request_coverage", run_id, diagnostics),
        "inputs_without_cloud_request": n_inputs - cloud_hits,
    }

    counts = recon_win.counts
    rates = {
        "arrivals_window": len(win_arrivals),
        "counts": counts,
        "ontime_rate": _count_ratio(
            counts.get("ontime", 0), len(win_arrivals), "ontime_rate", run_id, diagnostics),
        "late_rate": _count_ratio(
            counts.get("late", 0), len(win_arrivals), "late_rate", run_id, diagnostics),
        "expired_rate": _count_ratio(
            counts.get("expired", 0), len(win_arrivals), "expired_rate", run_id, diagnostics),
        "superseded_rate": _count_ratio(
            counts.get("superseded", 0), len(win_arrivals), "superseded_rate", run_id, diagnostics),
        "rejected_rate": _count_ratio(
            counts.get("rejected", 0), len(win_arrivals), "rejected_rate", run_id, diagnostics),
        "failed_rate": _count_ratio(
            counts.get("failed", 0), len(win_arrivals), "failed_rate", run_id, diagnostics),
    }
    duration = (window[1] - window[0]) if window else None
    rates["goodput"] = _count_ratio(
        counts.get("ontime", 0), duration, "goodput", run_id, diagnostics)

    fairness = _fairness(data, win_arrivals, win_terms, window,
                         config, diagnostics, run_id)

    return {
        "run_id": run_id,
        "has_metadata": meta is not None,
        "orphan": data["orphan"],
        "method": meta.get("method") if meta else None,
        "block_id": meta.get("block_id") if meta else None,
        "role": meta.get("role") if meta else None,
        "fixed_conditions": {
            key: (meta.get(key) if meta else None)
            for key in config.get("pairing", {}).get("fixed_fields", [])
        },
        "window": window,
        "reconciliation_all": recon_all.to_dict(),
        "reconciliation_window": recon_win.to_dict(),
        "latencies": latencies,
        "coverage": coverage,
        "rates": rates,
        "fairness": fairness,
    }


def _fairness(data, win_arrivals, win_terms, window, config, diagnostics, run_id):
    fcfg = config.get("fairness", {})
    miss_states = fcfg.get("miss_states", ["late", "expired", "rejected", "failed"])
    tenant_of = {r.get("request_id"): r.get("tenant_id")
                 for r in data["requests"] if r.get("request_id")}
    session_of = {r.get("request_id"): r.get("session_id")
                  for r in data["requests"] if r.get("request_id")}
    state_by_request = {t.request_id: t.state.value for t in win_terms}

    per_tenant = defaultdict(lambda: {"arrivals": 0, "ontime": 0, "points": []})
    per_session = defaultdict(lambda: {"arrivals": 0, "ontime": 0})
    for rid in win_arrivals:
        tenant = tenant_of.get(rid)
        if tenant is None:
            diagnostics["anomalies"].append({
                "category": "unknown_tenant", "run": run_id, "request_id": rid})
            tenant = "UNKNOWN"
        per_tenant[tenant]["arrivals"] += 1
        state = state_by_request.get(rid)
        if state == "ontime":
            per_tenant[tenant]["ontime"] += 1
        session = session_of.get(rid, "UNKNOWN_SESSION")
        per_session[session]["arrivals"] += 1
        if state == "ontime":
            per_session[session]["ontime"] += 1
    for term in win_terms:
        tenant = tenant_of.get(term.request_id, "UNKNOWN")
        per_tenant[tenant]["points"].append(
            (term.observed_at.value, term.state.value))

    x_values = []
    tenants = []
    for tenant in sorted(per_tenant):
        item = per_tenant[tenant]
        rate = _count_ratio(
            item["ontime"], item["arrivals"], "tenant_ontime_rate:%s" % tenant,
            run_id, diagnostics)
        if rate is not None:
            x_values.append(rate)
        rec = stats.recovery_stats(item["points"],
                                   window[1] if window else None, miss_states)
        tenants.append({
            "tenant": tenant, "arrivals": item["arrivals"],
            "ontime": item["ontime"], "ontime_rate": rate,
            "recovery": rec,
        })

    jain = stats.jain_index(x_values)
    zero_delivery = sorted(
        sid for sid, v in per_session.items()
        if v["arrivals"] > 0 and v["ontime"] == 0)
    return {
        "jain": jain,
        "jain_undefined": jain is None,
        "n_tenants": len(tenants),
        "worst_ontime_rate": min(
            (t["ontime_rate"] for t in tenants if t["ontime_rate"] is not None),
            default=None),
        "zero_delivery_sessions": zero_delivery,
        "tenants": tenants,
        "weighting": "equal" if not fcfg.get("weighted", False) else "weighted",
        "weighted_note": "加权服务量依赖 stats/fairness 中登记的需求上限与 SLA 权重，"
                         "未登记时保持等权口径",
    }


def _metric_value(report, comp_cfg):
    """按 metric_path 取任意统计量；兼容分位数/按时率/公平等终点。"""
    path = comp_cfg.get("metric_path")
    if not path:
        path = "latencies.%s.quantiles.%s.value" % (
            comp_cfg["metric"], comp_cfg.get("quantile", "p95"))
    value = _getpath(report, path)
    status = "estimable" if value is not None else "undefined"
    if ".quantiles." in path:
        stem = path.split(".quantiles.", 1)[1]
        qname = stem.split(".", 1)[0]
        qpath = path.rsplit(".value", 1)[0] + ".status"
        status = _getpath(report, qpath) or "undefined"
        if qname is None:
            status = "undefined"
    return value, status, path


def _effect(b_val, t_val, direction, unit, diagnostics, cid, block_id):
    if b_val is None or t_val is None:
        return None
    if direction == "lower":
        difference = b_val - t_val
    else:
        difference = t_val - b_val
    if unit == "absolute":
        return difference
    if abs(float(b_val)) == 0.0:
        diagnostics["zero_denominators"].append(
            {"comparison": cid, "block": block_id,
             "metric": "relative_effect", "denominator": b_val})
        return None
    return difference / abs(float(b_val))


def _pairing(run_reports, config, diagnostics):
    by_block = defaultdict(dict)
    for rep in run_reports:
        if rep["block_id"] is None:
            continue
        by_block[rep["block_id"]][rep["method"]] = rep

    fixed = config.get("pairing", {}).get("fixed_fields", [])
    violations = []
    blocks = []

    for block_id in sorted(by_block, key=str):
        methods = by_block[block_id]
        values = list(methods.values())
        first = values[0]
        for field in fixed:
            base = first["fixed_conditions"].get(field)
            if any(r["fixed_conditions"].get(field) != base for r in values[1:]):
                violations.append(
                    "区块 %s 固定条件 %s 不一致" % (block_id, field))
        comps = []
        for comp_cfg in config.get("comparisons", []):
            base_m = comp_cfg["baseline"]
            treat_m = comp_cfg["treatment"]
            if base_m not in methods or treat_m not in methods:
                violations.append(
                    "区块 %s 缺少比较 %s 的 %s/%s" % (
                        block_id, comp_cfg["id"], treat_m, base_m))
                continue
            b_val, b_status, _ = _metric_value(methods[base_m], comp_cfg)
            t_val, t_status, _ = _metric_value(methods[treat_m], comp_cfg)
            status = ("estimable"
                      if b_status == "estimable" and t_status == "estimable"
                      else "descriptive_only")
            direction = comp_cfg.get("direction", "lower")
            unit = comp_cfg.get("threshold_unit", "absolute")
            unit = "relative" if str(unit).startswith("relative") else "absolute"
            improvement = _effect(b_val, t_val, direction, unit,
                                  diagnostics, comp_cfg["id"], block_id)
            comps.append({
                "id": comp_cfg["id"],
                "metric_path": comp_cfg.get("metric_path")
                or "latencies.%s.quantiles.%s.value" % (
                    comp_cfg["metric"], comp_cfg.get("quantile", "p95")),
                "baseline": base_m, "treatment": treat_m,
                "baseline_value": b_val, "treatment_value": t_val,
                "improvement": improvement,
                "direction": direction, "effect_unit": unit,
                "primary_quantile_status": status,
            })
        blocks.append({"block_id": block_id, "comparisons": comps})
    return {"blocks": blocks, "violations": violations}


def _comparisons(pairing, config, diagnostics):
    bcfg = config.get("bootstrap", {})
    out = {}
    for comp_cfg in config.get("comparisons", []):
        cid = comp_cfg["id"]
        improvements = []
        for block in pairing["blocks"]:
            for comp in block["comparisons"]:
                if comp["id"] == cid and comp["improvement"] is not None:
                    improvements.append(comp["improvement"])
        ci = stats.block_bootstrap_ci(
            improvements,
            n_boot=bcfg.get("n_boot", 2000),
            alpha=bcfg.get("alpha", 0.05),
            seed=bcfg.get("seed", 0),
            method=bcfg.get("aggregation", "mean"))
        threshold = comp_cfg.get("threshold")
        meets = (ci is not None and threshold is not None
                 and ci["point"] is not None and ci["point"] >= float(threshold))
        if ci is None or ci["ci_low"] is None:
            ci_supports = False
        elif comp_cfg.get("ci_rule") == "non_inferiority" and threshold is not None:
            ci_supports = ci["ci_low"] >= float(threshold)
        else:
            ci_supports = ci["ci_low"] > 0
        out[cid] = {
            "metric_path": comp_cfg.get("metric_path")
            or "latencies.%s.quantiles.%s.value" % (
                comp_cfg["metric"], comp_cfg.get("quantile", "p95")),
            "direction": comp_cfg.get("direction", "lower"),
            "threshold": threshold,
            "threshold_unit": comp_cfg.get("threshold_unit"),
            "n_blocks": len(improvements),
            "bootstrap": ci,
            "meets_threshold": meets,
            "ci_supports_improvement": ci_supports,
            "primary": bool(comp_cfg.get("primary", False)),
            "chapter": comp_cfg.get("chapter"),
        }
        if len(improvements) < int(config.get("validity", {}).get(
                "min_independent_repeats", 3)):
            diagnostics["anomalies"].append({
                "category": "insufficient_repeats_for_comparison",
                "comparison": cid, "n_blocks": len(improvements),
            })
    return out


_CONFIG = Path(__file__).resolve().parents[2] / "configs" / "statistics"


def analyze_ch3(records, config=None, fields_cfg=None):
    """Offline run bundle. Explicitly limited to descriptive chapter 3 pilot results."""
    if config is None:
        config = load_json(_CONFIG / "preregistration.json")
    if fields_cfg is None:
        fields_cfg = load_json(_CONFIG / "fields.json")
    pilot = load_json(_CONFIG / "ch3.json")
    if config.get("scope") == "ch3_pilot":
        pilot.update(config)
    return analyze(list(records), {**config, **pilot}, fields_cfg)


def analyze(records, config, fields_cfg):
    diagnostics = {
        "clock_invalid_count": 0,
        "anomalies": [],
        "zero_denominators": [],
        "out_of_window_terminals": 0,
        "fairness_registered": True,
    }
    field_missing = validate_fields(records, fields_cfg)
    runs = group_runs(records)
    pilot = config.get("scope") == "ch3_pilot"
    if not pilot and runs and all(str((r["meta"] or {}).get("method", "")).startswith("B3-")
                                  for r in runs.values()):
        return analyze_ch3(records, config, fields_cfg)
    run_reports = []
    for run_id in sorted(runs, key=str):
        if pilot:
            result = ch3.one_run(run_id, runs[run_id], config, diagnostics)
        else:
            result = _one_run(run_id, runs[run_id], config, diagnostics)
        run_reports.append(result)

    # 主终点时钟：只允许预注册允许的级别（默认仅单调时钟；呈现代理需显式列白名单）
    vcfg = config.get("validity", {})
    primary_metric = vcfg.get("primary_metric", "L_first")
    allowed_levels = set(vcfg.get("allowed_clock_levels", ["monotonic"]))
    primary_ok = True
    for rep in run_reports:
        if not rep["has_metadata"]:
            primary_ok = False
            continue
        entry = rep["latencies"].get(primary_metric)
        if entry is None or entry["n"] == 0:
            primary_ok = False
            continue
        if not set(entry["levels"]).issubset(allowed_levels):
            primary_ok = False
    diagnostics["primary_clock_ok"] = primary_ok

    if pilot:
        pairing, comparisons = ch3.pair_runs(run_reports, config)
    else:
        pairing = _pairing(run_reports, config, diagnostics)
        comparisons = _comparisons(pairing, config, diagnostics)
    report = {
        "schema_version": "1.0",
        "task_id": "DELEGATE-ENG-008",
        "field_validation": {
            "missing": field_missing,
            "ok": not field_missing,
        },
        "interfaces": {
            "protocol": adapter.protocol_contract(),
            "metrics_bridge": adapter.metrics_bridge_status(),
        },
        "unit_is_run": (
            config.get("record_unit") == "independent_run"
            and all(r["has_metadata"] for r in run_reports)),
        "runs": run_reports,
        "pairing": pairing,
        "comparisons": comparisons,
        "diagnostics": diagnostics,
    }
    report["verdict"] = validity.assess(report, config).to_dict()
    if pilot:
        report["scope"] = "ch3_pilot"
        report["verdict"]["strong_conclusion_allowed"] = False
        report["verdict"]["reasons"].append("第三章预验证仅描述运行内分布和配对差，配置未正式冻结")
    return report
