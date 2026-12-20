"""Commission a rented NVIDIA node. No persistent holder or system service."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
import json
import multiprocessing as mp
import os
from pathlib import Path
import platform
import shutil
import sys
import time

from src.e3 import device
from src.e3.environment import BASE, RUN, revision


def parse_indices(value):
    items = value.split(",")
    if not all(s.isascii() and s.isdigit() and str(int(s)) == s for s in items):
        raise argparse.ArgumentTypeError("Use comma-separated nvidia-smi indices, e.g. 0,1,2,3")
    if len(set(items)) != len(items):
        raise argparse.ArgumentTypeError("Duplicate GPU")
    return items


def atomic(path, value):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, indent=2, allow_nan=False)+"\n")
    tmp.replace(path)


def exercise(card):
    os.environ["CUTAWAY_GPU"] = card["uuid"]
    ctx, record = device.create(probing=True)
    try:
        # Distinct byte patterns prevent a blank buffer passing as a successful render.
        fbo = ctx.simple_framebuffer((16,16))
        fbo.use()
        value = (int(card["index"]) % 200) + 32
        fbo.clear(value / 255, 0, 1, 1)
        ctx.finish()
        if fbo.read(components=3, alignment=1) != bytes([value,0,255])*256:
            raise RuntimeError("Bad framebuffer readback")
        if not device.has_pid(device.smi(), os.getpid()):
            raise RuntimeError("Graphics PID missing on selected GPU. Check PID namespace.")
        device.idle_check()
        return record
    finally:
        ctx.release()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["probe", "verify"])
    parser.add_argument("--devices", type=parse_indices)
    args = parser.parse_args()
    if not RUN:
        parser.error("Set CUTAWAY_RUN to a new campaign name")
    cards = device.validate(device.query(device.IDENTITY))
    inventory = {c["index"]:c for c in cards}
    if args.action == "probe":
        indices = args.devices or ["0","1","2","3"]
        if not set(indices) <= set(inventory):
            parser.error(f"Requested {indices}, found {list(inventory)}")
        selected = [inventory[i] for i in indices]
        BASE.mkdir(parents=True, exist_ok=True)
        meta = dict(devices=selected, git=revision(), hostname=platform.node(), kernel=platform.release(),
                    cpu_count=os.cpu_count(), cpu_affinity=sorted(os.sched_getaffinity(0)),
                    memory=Path("/proc/meminfo").read_text().splitlines()[0],
                    disk_free=shutil.disk_usage(BASE).free, python=sys.version,
                    topology=device.command("topo","-m"), started=time.time())
        with device.INVENTORY.open("x") as f:
            json.dump(meta, f, indent=2)
    else:
        selected = device.roster()
        if args.devices and args.devices != [c["index"] for c in selected]:
            parser.error("Device list differs from the frozen campaign")
        if any(inventory.get(c["index"]) != c for c in selected):
            raise RuntimeError("Device, bus or driver changed. Use a new CUTAWAY_RUN.")
    # Do not keep an older successful probe if a fresh verification fails.
    (BASE/"probe.json").unlink(missing_ok=True)
    # Each child uses exactly one device and exits after its probe.
    with ProcessPoolExecutor(max_workers=len(selected), mp_context=mp.get_context("spawn"),
                             max_tasks_per_child=1) as pool:
        records = list(pool.map(exercise, selected))
    if len({r["egl_index"] for r in records}) != len(records):
        raise RuntimeError("Duplicate EGL device mappings")
    atomic(BASE/"probe.json", dict(checked=datetime.now(timezone.utc).isoformat(), devices=records))
    for r in records:
        print(r["index"],r["uuid"],r["renderer"],r["opengl"])
    print("Verified", BASE)


if __name__ == "__main__":
    main()
