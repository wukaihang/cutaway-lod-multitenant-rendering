"""Open-loop mesh pilot on the rental node. One persistent EGL process per card."""
import argparse
from collections import Counter, deque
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
from scripts.handoff import check as check_inputs
from .e3.design import SEEDS
from .e3 import device
from .e3.environment import BASE, revision
from .e3.replay import CACHE, MeshRenderer, digest, states

NS = 10**9
MS = 10**6


def trace(args):
    """The same session/scene/camera sequence for every GPU count and policy."""
    count = math.ceil(args.rate * args.seconds)
    rows = []
    for rid in range(count):
        sid = rid % args.sessions
        scene = args.scene
        offset = round(rid * NS / args.rate)
        if scene == "mixed":
            scene = "full" if (sid + int(2 * rid / count)) % 2 else "D1"
        rows.append(dict(id=rid, sid=sid, scene=scene, frame=(rid//args.sessions+sid*37)%900,
                         seed=args.seed, offset_ns=offset))
    return rows


def worker(pipe, card, args):
    os.environ["CUTAWAY_GPU"] = card["uuid"]
    try:
        ctx, info = device.create()
        scenes = ("D1","full") if args.scene == "mixed" else (args.scene,)
        meshes = {}
        marks = {}
        for scene in scenes:
            mesh = MeshRenderer(ctx, scene, args.mode, evaluation=False)
            sha, matrices, planes = states(scene, args.seed)
            pick = np.empty(mesh.n, dtype=np.int8)
            meshes[scene] = mesh, matrices, planes, pick
            # Calibration uses its own trajectory, before the measurement barrier.
            _, cm, cp = states(scene, 3001)
            costs = []
            for frame in (0, 100, 200, 300, 400, 500, 600, 700, 800):
                rc, _, ms = mesh.draw(cm[frame], cp[frame], args.divisor, pick)
                if rc or int(mesh.cmd[:,0].sum()) != 3*mesh.result[1]:
                    raise RuntimeError(f"Invalid calibration frame {scene} {frame}")
                if frame:
                    costs.append(ms)
            rgb = mesh.fbo.read(attachment=1, components=3, alignment=1)
            if not np.frombuffer(rgb, np.uint8).any():
                raise RuntimeError(f"Empty calibration frame {scene}")
            marks[scene] = dict(trajectory=sha, rgb=hashlib.sha256(rgb).hexdigest(),
                                median_ms=float(np.median(costs)), samples_ms=costs)
        if not device.has_pid(device.smi(), os.getpid()):
            raise RuntimeError("Graphics PID not seen on selected GPU")
        device.idle_check()
        pipe.send(dict(gpu=info, calibration=marks, loaded=device.snapshot()))
        while (request := pipe.recv()) is not None:
            rid, scene, frame = request
            mesh, matrices, planes, pick = meshes[scene]
            begin = time.monotonic_ns()
            mesh.fbo.use()
            rc, select_ms, elapsed = mesh.draw(matrices[frame], planes[frame], args.divisor, pick)
            end = time.monotonic_ns()
            if rc or int(mesh.result[1]) > int(mesh.result[0]):
                raise RuntimeError(f"Invalid selection on request {rid}")
            pipe.send(dict(id=rid, begin_ns=begin, gpu_done_ns=end, select_ms=select_ms,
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
            costs = {d: round(r["calibration"][row["scene"]]["median_ms"]*MS)
                     for d,r in start_info.items()}
            if args.policy == "round_robin":
                d = args.devices[next_id % len(pipes)]
            else:
                d = min(pipes, key=lambda g: max(now, free_at[g]) + costs[g])
            free_at[d] = max(now, free_at[d]) + costs[d]
            row.update(device=d, arrival_ns=at, deadline_ns=at+round(args.deadline_ms*MS),
                       estimate_ns=costs[d])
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
                pipes[d].send((row["id"],row["scene"],row["frame"]))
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
    paths = [root/"e4.py", CACHE/"select.so", Path("scripts/rental.py")]
    paths += [root/"e3"/p for p in ("replay.py","pilot.py","device.py","environment.py","select.cpp")]
    return {p.name:digest(p) for p in paths}


def run(args, rows, info):
    info["inputs"] = check_inputs()
    inventory = {r["index"]:r for r in device.roster()}
    cards = [inventory[d] for d in args.devices]
    probe = json.loads((BASE/"probe.json").read_text())
    if not all(any(device.matches(r, card) for r in probe["devices"]) for card in cards):
        raise ValueError("Probe mismatch")
    dest = BASE/"chapter4"/args.name
    dest.mkdir(exist_ok=False,parents=True)
    info.update(devices=cards, revision=revision(), sources=sources())
    atomic(dest/"plan.json",info)
    with workers(cards,args) as pipes:
        ready = {d:receive(p) for d,p in pipes.items()}
        for d, record in ready.items():
            if not device.matches(record["gpu"],inventory[d]):
                raise RuntimeError(f"GPU mapping mismatch on {d}")
        for scene in ready[args.devices[0]]["calibration"]:
            if len({(r["calibration"][scene]["trajectory"],r["calibration"][scene]["rgb"])
                    for r in ready.values()}) != 1:
                raise RuntimeError(f"Input or image mismatch for {scene}")
        atomic(dest/"ready.json",ready)
        start = replay(rows,pipes,ready,args)
        for p in pipes.values():
            p.send(None)
        snapshots = {d:receive(p) for d,p in pipes.items()}
    with (dest/"requests.jsonl").open("x") as f:
        for row in rows:
            print(json.dumps(row),file=f)
    counts = Counter(r["status"] for r in rows)
    completed = [(r["returned_ns"]-r["arrival_ns"])/MS for r in rows if "gpu_done_ns" in r]
    if not completed:
        raise RuntimeError("No completed frames")
    elapsed = (max(r["returned_ns"] for r in rows)-start)/NS
    summary = dict(start_ns=start, counts=counts, on_time=counts["on_time"]/len(rows),
                   observed_s=elapsed, completed_per_second=len(completed)/elapsed,
                   worker_busy_ms={d:sum(r["gpu_done_ns"]-r["begin_ns"] for r in rows
                                         if r["device"]==d and "gpu_done_ns" in r)/MS for d in args.devices},
                   completed_p95_ms=float(np.percentile(completed,95)),
                   completed_per_gpu={d:sum(r["device"]==d and "gpu_done_ns" in r for r in rows)
                                      for d in args.devices}, final=snapshots,
                   requests_sha256=digest(dest/"requests.jsonl"))
    atomic(dest/"summary.json",summary)
    print(json.dumps(summary,indent=2))


def plan(args, rows):
    return dict(config=vars(args),count=len(rows),trace_sha256=hashlib.sha256(
        json.dumps(rows,sort_keys=True).encode()).hexdigest())


def parse(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=["plan","run"])
    parser.add_argument("--devices",type=parse_indices,default="0,1,2,3")
    parser.add_argument("--scene",choices=["D1","full","mixed"],default="D1")
    parser.add_argument("--seed",type=int,choices=SEEDS,default=SEEDS[0])
    parser.add_argument("--policy",choices=["round_robin","mct"],default="round_robin")
    parser.add_argument("--mode",choices=["B32","B33","FCH_CAFE","FLAT"],default="FLAT")
    parser.add_argument("--divisor",type=int,choices=[2,4,8],default=4)
    parser.add_argument("--sessions",type=int,default=16)
    parser.add_argument("--rate",type=float,default=120)
    parser.add_argument("--seconds",type=float,default=10)
    parser.add_argument("--deadline-ms",type=float,default=1000/30)
    parser.add_argument("--name",default="pilot")
    args = parser.parse_args(argv)
    if not all(math.isfinite(x) and x>0 for x in (args.rate,args.seconds,args.sessions,args.deadline_ms,
                                                  args.rate*args.seconds)):
        parser.error("Use positive finite workload parameters")
    if Path(args.name).name != args.name or args.name in ("",".."):
        parser.error("Use a single output name")
    return args


def main():
    args = parse()
    rows = trace(args)
    info = plan(args, rows)
    if args.action == "plan":
        print(json.dumps(info,indent=2))
    else:
        run(args,rows,info)


if __name__=="__main__":
    main()
