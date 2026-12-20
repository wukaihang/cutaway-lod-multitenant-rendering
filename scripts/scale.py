"""Run paired mesh pilots on nested subsets of the same four rental GPUs."""
import argparse
import json
import time

from src import e4
from src.e3 import device
from scripts.rental import parse_indices


def jobs(options):
    for n in range(1, len(options.devices)+1):
        for policy in ("round_robin", "mct"):
            yield e4.parse([options.action, "--devices", ",".join(options.devices[:n]),
                "--policy", policy, "--rate", str(options.rate), "--seconds", str(options.seconds),
                "--sessions", str(options.sessions), "--scene", options.scene, "--mode", options.mode,
                "--seed", str(options.seed), "--deadline-ms", str(options.deadline_ms),
                "--name", f"{options.name}-{n}gpu-{policy}"])


def completed(dest, plan, inventory):
    if not (dest/"summary.json").is_file():
        return False
    past = json.loads((dest/"plan.json").read_text())
    summary = json.loads((dest/"summary.json").read_text())
    cards = [inventory[d] for d in plan["config"]["devices"]]
    if (past["devices"] != cards or past["sources"] != e4.sources()
            or any(past[k] != v for k,v in plan.items())
            or summary["requests_sha256"] != e4.digest(dest/"requests.jsonl")
            or sum(summary["counts"].values()) != plan["count"]):
        raise RuntimeError(f"Cannot reuse {dest}. Check files or change --name.")
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["plan","run"])
    parser.add_argument("--devices", type=parse_indices, default="0,1,2,3")
    parser.add_argument("--name", default="scale")
    parser.add_argument("--seed", type=int, default=e4.SEEDS[0])
    parser.add_argument("--sessions", type=int, default=16)
    parser.add_argument("--seconds", type=float, default=10)
    parser.add_argument("--rate", type=float, default=120)
    parser.add_argument("--deadline-ms", type=float, default=1000/30)
    parser.add_argument("--mode", default="FLAT")
    parser.add_argument("--scene", default="mixed")
    options = parser.parse_args()
    if len(options.devices) != 4:
        parser.error("Choose four distinct physical GPU indices")
    if options.action == "run":
        inventory = {c["index"]:c for c in device.roster()}
        if not set(options.devices) <= inventory.keys():
            parser.error("Device absent from campaign")
        receipt = e4.check_inputs()
    for args in jobs(options):
        rows = e4.trace(args)
        plan = e4.plan(args, rows)
        print(args.name, len(rows), plan["trace_sha256"], flush=True)
        if args.action == "plan":
            continue
        plan["inputs"] = receipt
        dest = e4.BASE/"chapter4"/args.name
        if completed(dest, plan, inventory):
            print("Already completed", dest)
            continue
        if dest.exists():
            dest.rename(dest.with_name(f"{dest.name}-incomplete-{time.time_ns()}"))
        e4.run(args, rows, plan)


if __name__ == "__main__":
    main()
