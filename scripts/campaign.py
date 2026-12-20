"""Plan E4 comparisons or launch one explicitly named group. No implicit GPU runs."""
import argparse
from itertools import product
import json
import subprocess
import sys

from src.e3.design import SEEDS

GROUPS = tuple(f"E4-{i}" for i in range(1,9))


def cases(group, mode):
    # GPU count, scenario, sessions, routing policy, cache capacity, LOD.
    axes = {
        "E4-1": ([1], ["D1","full","six"], [6], ["round_robin"], [0], [mode]),
        "E4-2": ([2,4], ["six"], [6], ["round_robin","shortest_queue","least_work","mct"], [0], [mode]),
        "E4-3": ([2,4], ["six"], [6,12,24,48], ["round_robin","mct"], [0], [mode]),
        "E4-4": ([1,2,3,4], ["six"], [6], ["round_robin","mct"], [0], [mode]),
        "E4-5": ([2,4], ["hotspot"], [12], ["round_robin","mct"], [0], [mode]),
        "E4-6": ([4], ["six"], [6], ["round_robin","mct"], [0,2,1], [mode]),
        "E4-7": ([4], ["six"], [6], ["shortest_queue","least_work","mct","cache_mct"], [2], [mode]),
        "E4-8": ([2,4], ["six"], [6], ["round_robin","mct"], [0], ["B32",mode]),
    }
    return product(*axes[group])


def commands(args):
    for n, scene, sessions, policy, slots, mode in cases(args.group,args.mode):
        rate = args.rate
        if getattr(args,"rates",None):
            rate = args.rates[n-1]
        if getattr(args,"per_session",False):
            rate *= sessions
        name = f"{args.group}-{args.seed}-{n}-{scene}-{sessions}-{policy}-{slots}-{mode}-{rate}-{args.seconds}"
        cmd = [sys.executable,"-m","src.e4","run","--devices",",".join(args.devices[:n]),
               "--scene",scene,"--sessions",str(sessions),"--mode",mode,"--policy",policy,
               "--cache-slots",str(slots),"--name",name,"--seed",str(args.seed),
               "--rate",str(rate),"--seconds",str(args.seconds)]
        cmd.append("--require-quality")
        if args.published:
            cmd.extend(["--cost-profile",mode,"--cost-phase",args.phase])
        yield cmd


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("group",choices=GROUPS)
    parser.add_argument("--devices",type=lambda s:s.split(","),default="0,1,2,3")
    rates = parser.add_mutually_exclusive_group(required=True)
    rates.add_argument("--rate",type=float)
    rates.add_argument("--rates",type=float,nargs=4,help="Total rates for 1, 2, 3, 4 GPUs")
    parser.add_argument("--per-session",action="store_true",help="Multiply rate by session count")
    parser.add_argument("--seconds",type=float,default=10)
    parser.add_argument("--seed",type=int,choices=SEEDS,default=SEEDS[0])
    parser.add_argument("--mode",choices=["FLAT","FCH_CAFE","B33"],default="FLAT")
    parser.add_argument("--published",action="store_true")
    parser.add_argument("--phase",choices=["isolated","concurrent"],default="isolated")
    parser.add_argument("--execute",action="store_true")
    args = parser.parse_args()
    if len(args.devices)!=4 or len(set(args.devices))!=4 or not all(d.isdigit() for d in args.devices):
        parser.error("Choose four distinct GPUs")
    for cmd in commands(args):
        print(json.dumps(cmd),flush=True)
        if args.execute:
            subprocess.run(cmd,check=True)
