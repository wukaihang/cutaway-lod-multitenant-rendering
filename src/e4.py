"""Open-loop mesh pilot on the rental node. One persistent EGL process per card."""
import argparse
from collections import Counter, deque, OrderedDict
from contextlib import contextmanager
import hashlib
import json
import math
import multiprocessing as mp
from multiprocessing.connection import wait
import os
from pathlib import Path
import time
import traceback

import numpy as np

from scripts.rental import atomic, parse_indices
from scripts.handoff import check as check_inputs, proof_name
from .e3.design import SEEDS
from .workload import cost_key, coverage, render_task, trace
from .e3 import device
from .e3.environment import BASE, revision
from .e3.replay import CACHE, MeshRenderer, digest, states

NS = 10**9
MS = 10**6


def scenarios(args):
    if args.scene == "six":
        return ("D1","full","D2","D3")
    return ("D1","full") if args.scene in ("mixed","hotspot") else (args.scene,)


def release(mesh):
    for buf in mesh.geometry_buffers:
        buf.release()
    for vao, indirect, _ in mesh.draws:
        vao.release()
        indirect.release()
    for texture in mesh.fbo.color_attachments:
        texture.release()
    mesh.fbo.depth_attachment.release()
    mesh.fbo.release()
    mesh.program.release()


def worker(pipe, card, args):
    os.environ["CUTAWAY_GPU"] = card["uuid"]
    try:
        ctx, info = device.create()
        meshes = OrderedDict()
        loads = {}
        scenes = scenarios(args)
        capacity = args.cache_slots or len(scenes)
        cameras = {s:states(s,args.seed) for s in scenes}

        def acquire(scene):
            hit = scene in meshes
            if not hit:
                if len(meshes) >= capacity:
                    release(meshes.popitem(last=False)[1][0])
                load_start = time.monotonic_ns()
                mesh = MeshRenderer(ctx, scene, args.mode, evaluation=False)
                loads[scene] = time.monotonic_ns()-load_start
                meshes[scene] = mesh, np.empty(mesh.n, dtype=np.int8)
            meshes.move_to_end(scene)
            return (*meshes[scene],hit)

        def calibrate():
            marks = {}
            for scene in scenes:
                mesh, pick, _ = acquire(scene)
                mesh.fbo.use()
                sha, cm, cp = states(scene,3001)
                for div in (2,4,8) if args.scene == "six" or args.action == "calibrate" else (args.divisor,):
                    for first in (0,300,600):
                        samples, triangles, selections = [], [], []
                        for frame in range(first,first+300,30):
                            rc, select, ms = mesh.draw(cm[frame],cp[frame],div,pick)
                            if rc or int(mesh.cmd[:,0].sum()) != 3*mesh.result[1]:
                                raise RuntimeError(f"Invalid calibration {scene}/{div}/{frame}")
                            if frame != first:
                                samples.append(ms)
                                selections.append(select)
                                triangles.append(int(mesh.result[1]))
                        rgb = mesh.fbo.read(attachment=1,components=3,alignment=1)
                        if not np.frombuffer(rgb,np.uint8).any():
                            raise RuntimeError(f"Empty calibration frame {scene}")
                        task = render_task(scene,3001,first,args.mode,div)
                        marks[cost_key(task)] = dict(trajectory=sha, test_trajectory=cameras[scene][0],
                            rgb=hashlib.sha256(rgb).hexdigest(), samples_ms=samples,
                            median_ms=float(np.median(samples)), p95_ms=float(np.percentile(samples,95)),
                            triangles=triangles, select_ms=selections)
            return marks

        marks = calibrate()
        if not device.has_pid(device.smi(), os.getpid()):
            raise RuntimeError("Graphics PID not seen on selected GPU")
        device.idle_check()
        pipe.send(dict(gpu=info, calibration=marks, resident=list(meshes), load_ns=loads, loaded=device.snapshot()))
        while (request := pipe.recv()) is not None:
            if request == "calibrate":
                pipe.send(calibrate())
                continue
            rid, scene, frame, divisor = request
            _, matrices, planes = cameras[scene]
            begin = time.monotonic_ns()
            mesh, pick, hit = acquire(scene)
            loaded = time.monotonic_ns()
            mesh.fbo.use()
            rc, select_ms, elapsed = mesh.draw(matrices[frame], planes[frame], divisor, pick)
            end = time.monotonic_ns()
            if rc or int(mesh.result[1]) > int(mesh.result[0]):
                raise RuntimeError(f"Invalid selection on request {rid}")
            pipe.send(dict(id=rid, begin_ns=begin, gpu_done_ns=end, select_ms=select_ms,
                           cache_hit=hit, reload_ms=0 if hit else (loaded-begin)/MS,
                           budget=int(mesh.result[0]), lod_sha256=hashlib.sha256(pick.tobytes()).hexdigest(),
                           draw_and_select_ms=elapsed, triangles=int(mesh.result[1])))
        device.idle_check()
        pipe.send(device.snapshot())
        ctx.release()
    except Exception:
        pipe.send(dict(error=traceback.format_exc()))
    finally:
        pipe.close()


def receive(pipe, timeout=180):
    if not pipe.poll(timeout):
        raise TimeoutError("GPU worker timed out")
    result = pipe.recv()
    if "error" in result:
        raise RuntimeError(result["error"])
    return result


@contextmanager
def workers(cards, args):
    ctx = mp.get_context("spawn")
    pipes, children = {}, []
    try:
        for card in cards:
            parent, child = ctx.Pipe()
            proc = ctx.Process(target=worker, args=(child,card,args))
            proc.start()
            child.close()
            children.append(proc)
            pipes[card["index"]] = parent
        yield pipes
    finally:
        for pipe in pipes.values():
            pipe.close()
        for proc in children:
            proc.join(3)
            if proc.is_alive():
                proc.terminate()
                proc.join(5)
            if proc.is_alive():
                proc.kill()
                proc.join()


def replay(rows, pipes, start_info, args):
    queues = {d: deque() for d in pipes}
    free_at = dict.fromkeys(pipes, 0)
    active = {}
    resident = {d:list(info.get("resident",[])) for d,info in start_info.items()}
    capacity = getattr(args,"cache_slots",0)
    def touch(cache, scene):
        if scene in cache:
            cache.remove(scene)
        cache.append(scene)
        if capacity and len(cache)>capacity:
            cache.pop(0)
    def penalty(d, scene):
        if args.policy != "cache_mct":
            return 0
        projected = resident[d].copy()
        for pending in queues[d]:
            touch(projected,pending["scene"])
        return 0 if scene in projected else start_info[d]["load_ns"][scene]
    start = time.monotonic_ns()
    next_id = 0
    while next_id < len(rows) or active or any(queues.values()):
        now = time.monotonic_ns()
        for d in list(active):
            row = active[d]
            if now - row["dispatch_ns"] > 30 * NS:
                raise TimeoutError(f"Stalled GPU {d}")
            if not pipes[d].poll():
                continue
            result = receive(pipes[d])
            arrived = time.monotonic_ns()
            if result["id"] != row["id"] or not (
                row["dispatch_ns"] <= result["begin_ns"] <= result["gpu_done_ns"] <= arrived
            ):
                raise ValueError(f"Bad reply for GPU {d}")
            row.update(result, returned_ns=arrived,
                       status="on_time" if arrived <= row["deadline_ns"] else "late")
            del active[d]
            free_at[d] = arrived + sum(item["estimate_ns"] for item in queues[d])
        while next_id < len(rows) and start + rows[next_id]["offset_ns"] <= now:
            row = rows[next_id]
            at = start + row["offset_ns"]
            decision = time.monotonic_ns()
            costs = {}
            for d, record in start_info.items():
                table = record["calibration"]
                key = cost_key(row) if cost_key(row) in table else row["scene"]
                costs[d] = round(table[key]["median_ms"]*MS) + penalty(d,row["scene"])
            if args.policy == "round_robin":
                d = args.devices[next_id % len(pipes)]
            elif args.policy == "least_work":
                d = min(pipes,key=lambda g: (max(0, free_at[g]-now), len(queues[g])+int(g in active)))
            elif args.policy == "shortest_queue":
                d = min(pipes,key=lambda g: len(queues[g])+int(g in active))
            else:
                d = min(pipes, key=lambda g: max(now, free_at[g]) + costs[g])
            free_at[d] = max(now, free_at[d]) + costs[d]
            row.update(device=d, arrival_ns=at, deadline_ns=at+round(args.deadline_ms*MS),
                       estimate_ns=costs[d], decision_ns=time.monotonic_ns()-decision)
            queues[d].append(row)
            next_id += 1
        for d, queue in queues.items():
            while queue and time.monotonic_ns() >= queue[0]["deadline_ns"]:
                expired = queue.popleft()
                expired.update(status="expired",returned_ns=time.monotonic_ns())
                free_at[d] -= expired["estimate_ns"]
            if queue and d not in active:
                row = active[d] = queue.popleft()
                row["dispatch_ns"] = time.monotonic_ns()
                touch(resident[d],row["scene"])
                pipes[d].send((row["id"],row["scene"],row["frame"],row["divisor"]))
        deadlines = [q[0]["deadline_ns"] for q in queues.values() if q]
        if next_id < len(rows):
            deadlines.append(start + rows[next_id]["offset_ns"])
        delay = min(1., max(0., (min(deadlines)-time.monotonic_ns())/NS)) if deadlines else 1.
        if active:
            wait([pipes[d] for d in active], timeout=delay)
        elif deadlines and delay:
            time.sleep(delay)
    return start


def sources():
    root = Path(__file__).parent
    paths = [root/"e4.py", root/"workload.py", CACHE/"select.so", Path("scripts/rental.py")]
    paths += [root/"e3"/p for p in ("replay.py","pilot.py","device.py","environment.py","select.cpp")]
    return {p.name:digest(p) for p in paths}


def load_proofs(rows, ready, required):
    proofs = {}
    for row in rows:
        key = (row["scene"],row["seed"],row["mode"],row["divisor"])
        if key in proofs:
            continue
        path = BASE/"quality"/proof_name(*key)
        if not path.exists():
            if required:
                raise ValueError(f"Missing E3 quality record {path}")
            proofs[key] = None
            continue
        data = json.loads(path.read_text())
        if data["trajectory"] != ready["calibration"][cost_key(row)]["test_trajectory"]:
            raise ValueError("Changed camera trajectory")
        proofs[key] = data["levels"]
    return proofs


def check_decisions(rows, proofs):
    checked = 0
    for row in rows:
        levels = proofs[row["scene"],row["seed"],row["mode"],row["divisor"]]
        if levels is None or "gpu_done_ns" not in row:
            continue
        if levels[row["frame"]] != row["lod_sha256"]:
            raise ValueError(f"LOD differs from E3 on request {row['id']}")
        checked += 1
    return checked


def run(args, rows, info):
    if args.action == "calibrate":
        from .e3.environment import bind
        bind(3)
    else:
        info["inputs"] = check_inputs()
    inventory = {r["index"]:r for r in device.roster()}
    cards = [inventory[d] for d in args.devices]
    probe = json.loads((BASE/"probe.json").read_text())
    if not all(any(device.matches(r, card) for r in probe["devices"]) for card in cards):
        raise ValueError("Probe mismatch")
    dest = (BASE/"chapter3"/"calibration" if args.action=="calibrate" else BASE/"chapter4")/args.name
    dest.mkdir(exist_ok=False,parents=True)
    info.update(devices=cards, revision=revision(), sources=sources())
    atomic(dest/"plan.json",info)
    with workers(cards,args) as pipes:
        ready = {d:receive(p,600) for d,p in pipes.items()}
        for d, record in ready.items():
            if not device.matches(record["gpu"],inventory[d]):
                raise RuntimeError(f"GPU mapping mismatch on {d}")
        for scene in ready[args.devices[0]]["calibration"]:
            if len({(r["calibration"][scene]["trajectory"],r["calibration"][scene]["rgb"])
                    for r in ready.values()}) != 1:
                raise RuntimeError(f"Input or image mismatch for {scene}")
        if args.cost_profile:
            from .e3.environment import identifier
            path = BASE/"calibration"/identifier(args.cost_profile)/"costs.json"
            costs = json.loads(path.read_text())
            if costs["mode"] != args.mode or costs["seed"] != 3001:
                raise ValueError("Incompatible chapter 3 calibration")
            for d, record in ready.items():
                if inventory[d] not in costs["devices"]:
                    raise ValueError("Different hardware: recalibrate on this host")
                for key, mark in record["calibration"].items():
                    source = costs[args.cost_phase][d][key]
                    if any(mark[k]!=source[k] for k in ("trajectory","rgb","triangles")):
                        raise ValueError(f"Different calibration inputs {key}")
                    mark["local_median_ms"] = mark["median_ms"]
                    mark["median_ms"] = source["median_ms"]
                record["cost_sha256"] = digest(path)
        atomic(dest/"ready.json",ready)
        if args.action == "calibrate":
            if len(cards) != 4:
                raise ValueError("Four cards required")
            isolated = {}
            for d, pipe in pipes.items():
                pipe.send("calibrate")
                isolated[d] = receive(pipe,600)
            for pipe in pipes.values():
                pipe.send("calibrate")
            concurrent = {d:receive(p,600) for d,p in pipes.items()}
            for pipe in pipes.values():
                pipe.send(None)
            for pipe in pipes.values():
                receive(pipe)
            for key in next(iter(isolated.values())):
                if len({(v[key]["trajectory"], v[key]["rgb"], tuple(v[key]["triangles"]))
                        for group in (isolated,concurrent) for v in group.values()}) != 1:
                    raise RuntimeError(f"Calibration mismatch {key}")
            atomic(dest/"costs.json",dict(isolated=isolated, concurrent=concurrent,
                                          devices=cards, mode=args.mode, seed=3001))
            return
        proofs = load_proofs(rows,ready[args.devices[0]],args.require_quality)
        start = replay(rows,pipes,ready,args)
        for p in pipes.values():
            p.send(None)
        snapshots = {d:receive(p) for d,p in pipes.items()}
    with (dest/"requests.jsonl").open("x") as f:
        for row in rows:
            print(json.dumps(row),file=f)
    verified = check_decisions(rows,proofs)
    counts = Counter(r["status"] for r in rows)
    completed = [(r["returned_ns"]-r["arrival_ns"])/MS for r in rows if "gpu_done_ns" in r]
    if not completed:
        raise RuntimeError("No completed frames")
    elapsed = (max(r["returned_ns"] for r in rows)-start)/NS
    summary = dict(quality_checked=verified,start_ns=start, counts=counts, on_time=counts["on_time"]/len(rows),
                   observed_s=elapsed, completed_per_second=len(completed)/elapsed,
                   worker_busy_ms={d:sum(r["gpu_done_ns"]-r["begin_ns"] for r in rows
                                         if r["device"]==d and "gpu_done_ns" in r)/MS for d in args.devices},
                   completed_p95_ms=float(np.percentile(completed,95)),
                   completed_per_gpu={d:sum(r["device"]==d and "gpu_done_ns" in r for r in rows)
                                      for d in args.devices}, final=snapshots,
                   requests_sha256=digest(dest/"requests.jsonl"))
    summary["decision_p95_ms"] = float(np.percentile([r["decision_ns"] for r in rows],95))/MS
    summary["coverage"] = coverage(rows)
    summary["cache_hit_rate"] = sum(r.get("cache_hit",False) for r in rows)/len(completed)
    if args.scene == "hotspot":
        summary["phases"] = []
        for phase in range(3):
            part = [r for r in rows if 3*r["id"]//len(rows)==phase]
            summary["phases"].append(dict(heavy=sum(r["scene"]=="full" for r in part),
                                           counts=dict(Counter(r["status"] for r in part))))
    summary["cache_hits"] = sum(r.get("cache_hit",False) for r in rows)
    summary["reload_ms"] = sum(r.get("reload_ms",0) for r in rows)
    summary["on_time_per_second"] = counts["on_time"]/elapsed
    summary["sessions"] = {str(sid):dict(Counter(r["status"] for r in rows if r["sid"]==sid))
                           for sid in sorted({r["sid"] for r in rows})}
    rates = [x.get("on_time",0)/sum(x.values()) for x in summary["sessions"].values()]
    summary["jain_on_time"] = (sum(rates)**2/(len(rates)*sum(x*x for x in rates))
                               if any(rates) else None)
    atomic(dest/"summary.json",summary)
    print(json.dumps(summary,indent=2))


def plan(args, rows):
    workload = [{k:v for k,v in row.items() if k != "mode"} for row in rows]
    return dict(config=vars(args),coverage=coverage(rows),count=len(rows),
                workload_sha256=hashlib.sha256(json.dumps(workload,sort_keys=True).encode()).hexdigest(),
                trace_sha256=hashlib.sha256(json.dumps(rows,sort_keys=True).encode()).hexdigest())


def parse(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=["plan","run","calibrate"])
    parser.add_argument("--devices",type=parse_indices,default="0,1,2,3")
    parser.add_argument("--scene",choices=["D1","full","D2","D3","mixed","hotspot","six"],default="D1")
    parser.add_argument("--seed",type=int,choices=SEEDS,default=SEEDS[0])
    parser.add_argument("--policy",choices=["round_robin","shortest_queue","least_work","mct","cache_mct"],default="round_robin")
    parser.add_argument("--mode",choices=["B32","B33","FCH_CAFE","FLAT"],default="FLAT")
    parser.add_argument("--divisor",type=int,choices=[2,4,8],default=4)
    parser.add_argument("--sessions",type=int,default=16)
    parser.add_argument("--rate",type=float,default=120)
    parser.add_argument("--seconds",type=float,default=10)
    parser.add_argument("--deadline-ms",type=float,default=1000/30)
    parser.add_argument("--name",default="pilot")
    parser.add_argument("--require-quality",action="store_true")
    parser.add_argument("--cost-profile",help="Published chapter 3 calibration name")
    parser.add_argument("--cost-phase",choices=["isolated","concurrent"],default="isolated")
    parser.add_argument("--cache-slots",type=int,choices=range(5),default=0,
                        help="Resident models per GPU, zero keeps all")
    args = parser.parse_args(argv)
    if args.action == "calibrate":
        if len(args.devices) != 4 or args.cache_slots or args.cost_profile:
            parser.error("Calibration requires four cards with all requested scenes resident")
        args.seed = 3001
    if args.scene == "six" and args.action != "calibrate" and (args.sessions < 6 or args.sessions % 6):
        parser.error("Use a multiple of six sessions")
    if not all(math.isfinite(x) and x>0 for x in (args.rate,args.seconds,args.sessions,args.deadline_ms,
                                                  args.rate*args.seconds)):
        parser.error("Use positive finite workload parameters")
    if Path(args.name).name != args.name or args.name in ("",".."):
        parser.error("Use a single output name")
    return args


def main():
    args = parse()
    rows = [] if args.action == "calibrate" else trace(args)
    info = plan(args, rows)
    if args.action == "plan":
        print(json.dumps(info,indent=2))
    else:
        run(args,rows,info)


if __name__=="__main__":
    main()
