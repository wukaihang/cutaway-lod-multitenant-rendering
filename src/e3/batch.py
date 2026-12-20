"""Fresh process per trajectory, one cooperative GPU reservation per batch."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import numpy as np
from .device import claim, workloads, verified, matches, snapshot
from .environment import bind, revision
from .design import CORE, GROUPS, SEEDS, STEPS
from .gdb import OUT
from .pack import CACHE
from .trajectories import generate
from .replay import digest

RESULTS = OUT.parent/"formal"


def external_traces(scene):
    folder=CACHE/scene
    dest=folder/"trajectories"
    dest.mkdir(exist_ok=True)
    name=json.loads((folder/"scene.json").read_text())["names"][0]
    points=np.load(folder/name/"samples.npy")
    build=np.repeat(points[:,None,:],2,axis=1)
    manifest={}
    for seed in (3001,*SEEDS):
        path=dest/f"{seed}.npz"
        trace=generate(seed,build)
        if path.exists():
            with np.load(path) as old:
                if not all(np.array_equal(old[key],val) for key,val in trace.items()):
                    raise ValueError(f"Frozen input changed: {path}")
        else:
            np.savez(path,**trace)
        manifest[seed]=dict(sha256=digest(path),build_index=trace["build_index"])
    (dest/"manifest.json").write_text(json.dumps(manifest,indent=2))


def plan(scene, group):
    if group=="core":
        jobs=[(m,4) for m in CORE]
    elif group=="budgets":
        jobs=[(m,d) for m in CORE for d in (8,2)]
    elif group=="joint":
        # Medium is already captured by the scene groups. D1 has all tiers.
        jobs=[(m,d) for m in ("B32","B33","FCH_CAFE","FLAT") for d in (2,8)]
    elif group=="ablation":
        jobs=[(m,4) for m in ("B31","QEM_CAFE","HEIGHT","GREEDY")]
    else:
        jobs=[(m,4) for m in ("B32","B33","FCH_CAFE","FLAT")]
    schedule=[]
    for seed in SEEDS:
        shuffled=list(jobs)
        np.random.default_rng(seed).shuffle(shuffled)
        if group=="core" or scene.startswith("step"):
            shuffled.insert(0,("REF",1))
        schedule.extend((scene,seed,m,d) for m,d in shuffled)
    return schedule


def completed(dest, card, hashes):
    if not (dest/"run.json").exists():
        return False
    previous=json.loads((dest/"run.json").read_text())
    original=json.loads((RESULTS/((dest/"batch").read_text().strip()+".json")).read_text())
    if not matches(previous["gpu"], card) or original["sources"] != hashes:
        raise RuntimeError(f"Different GPU or sources in {dest}. Use a new CUTAWAY_RUN.")
    required = ["frames.csv","gpu.txt","levels.npy"]
    if previous["scene"] == "D1" or previous["scene"].startswith("step"):
        required.append("visible.npy")
        if previous["mode"] == "REF":
            required.extend(["frustum.npy","kept.npy"])
    return previous["frames"] == 900 and all((dest/p).is_file() for p in required)


def matrix(groups=GROUPS):
    schedule=[]
    for group in groups:
        if group not in (*GROUPS,"joint"):
            raise ValueError(group)
        scenes = STEPS if group=="synthetic" else [group if group in ("D2","D3","full") else "D1"]
        if group=="joint":
            scenes = ["D2","D3","full"]
        for scene in scenes:
            schedule.extend(plan(scene,group))
    if len(set(schedule)) != len(schedule):
        raise ValueError("Duplicate experiments")
    return schedule


def run(groups):
    bind(3)
    card = verified()
    with claim() as lock:
        submit(groups, card, lock)


def submit(groups, card, lock):
    snapshot()
    schedule = matrix(groups)
    for scene in ("D2","D3"):
        if scene in groups:
            external_traces(scene)
    RESULTS.mkdir(parents=True,exist_ok=True)
    code=Path(__file__).parent
    inputs=[code/n for n in ("design.py","replay.py","environment.py","device.py","select.cpp","pilot.py","trajectories.py","batch.py","pack.py")]
    inputs+=[CACHE/"select.so",Path("requirements.txt"),Path("configs/e3/sources.md5")]
    hashes={p.name:digest(p) for p in inputs}
    tag=time.strftime("%Y%m%d-%H%M%S")+f"-{time.time_ns()}"
    manifest=dict(schedule=schedule,sources=hashes,gpu=card,git=revision(),python=sys.version)
    (RESULTS/f"{tag}.json").write_text(json.dumps(manifest,indent=2))
    for i,(scene,seed,mode,div) in enumerate(schedule):
        dest=RESULTS/scene/str(seed)/f"{mode}-{div}"
        if completed(dest, card, hashes):
            continue
        if dest.exists():
            dest.rename(dest.with_name(dest.name+"-failed-"+tag))
        dest.mkdir(parents=True)
        (dest/"batch").write_text(tag+"\n")
        if busy := workloads():
            raise RuntimeError(f"GPU {card} occupied {busy}")
        args=[sys.executable,"-m","src.e3.replay",scene,str(seed),mode,str(div),str(dest)]
        print(time.strftime("%T"),i+1,len(schedule),scene,seed,mode,div,flush=True)
        with (dest/"run.log").open("w") as log:
            result=subprocess.run(args,stdout=log,stderr=subprocess.STDOUT,
                pass_fds=(lock.fileno(),),env=dict(os.environ,OPENBLAS_NUM_THREADS="1",
                    CUTAWAY_RENTAL_FD=str(lock.fileno())))
        if result.returncode:
            print((dest/"run.log").read_text()[-1600:], flush=True)
            raise SystemExit(result.returncode)
    print(time.strftime("%T"),"finished",groups,flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("groups",nargs="+",choices=(*GROUPS,"joint"))
    parser.add_argument("--plan",action="store_true")
    args = parser.parse_args()
    if args.plan:
        for group in args.groups:
            jobs = matrix([group])
            print(group, len(jobs), "trials", len(jobs)*900, "frames")
    else:
        run(args.groups)
