"""Bind a headless EGL worker to a verified rental GPU, never to the lab keeper."""
import csv
import ctypes as ct
import fcntl
import json
import os
from pathlib import Path
import subprocess

import moderngl

from .environment import BASE, RUN

INVENTORY = BASE / "devices.json"
IDENTITY = ("index", "uuid", "pci.bus_id", "name", "driver_version", "memory.total")
_job_lock = None


def command(*args):
    return subprocess.check_output(["nvidia-smi", *args], text=True, timeout=15).strip()


def query(keys, *options):
    rows = command(*options, "--query-gpu="+",".join(keys), "--format=csv,noheader,nounits")
    return [dict(zip(keys, row, strict=True)) for row in csv.reader(rows.splitlines(), skipinitialspace=True)]


def validate(devices):
    if not devices or any(not r["index"].isdigit() or not r["uuid"].startswith("GPU-")
                          or not r["memory.total"].isdigit() or not r["pci.bus_id"]
                          for r in devices):
        raise ValueError("Invalid NVIDIA device inventory")
    for key in ("index", "uuid", "pci.bus_id"):
        if len({r[key] for r in devices}) != len(devices):
            raise ValueError(f"Duplicate GPU {key}")
    return devices


def roster():
    if not RUN:
        raise RuntimeError("Set CUTAWAY_RUN and run python -m scripts.rental probe first")
    return validate(json.loads(INVENTORY.read_text())["devices"])


def selected():
    cards = roster()
    value = os.getenv("CUTAWAY_GPU", cards[0]["index"])
    for card in cards:
        if value in (card["index"], card["uuid"]):
            return card
    raise ValueError(f"GPU {value!r} absent from {INVENTORY}")


def smi(*args):
    return command("-i", selected()["uuid"], *args)


def verified():
    card = selected()
    proof = BASE/"probe.json"
    if not proof.exists() or not any(matches(r,card) for r in json.loads(proof.read_text())["devices"]):
        raise RuntimeError("Run python -m scripts.rental verify before collecting data")
    return card


def snapshot():
    card = selected()
    keys = IDENTITY + ("temperature.gpu","clocks.sm","power.draw","memory.used","utilization.gpu")
    row, = query(keys, "-i", card["uuid"])
    if any(row[key] != card[key] for key in IDENTITY):
        raise RuntimeError(f"Rental GPU or driver changed. Start another campaign: {row}")
    return row


def claim():
    """Pass the same advisory lock through the E3 batch subprocess boundary."""
    card = selected()
    folder = Path.home()/".cache"/"cutaway-rental"
    folder.mkdir(parents=True, exist_ok=True)
    lock = (folder/card["uuid"]).open("a+")
    key = "CUTAWAY_RENTAL_FD"
    if key in os.environ:
        fd = int(os.environ[key])
        if not os.path.samestat(os.fstat(fd), os.fstat(lock.fileno())):
            lock.close()
            raise RuntimeError("Inherited lock targets another GPU")
        lock.close()
        lock = os.fdopen(os.dup(fd), "a+")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        lock.close()
        raise
    os.environ["CUDA_VISIBLE_DEVICES"] = card["uuid"]
    return lock


def workloads():
    card = selected()
    rows = command("pmon", "-i", card["index"], "-c", "1", "-s", "m")
    pids = set()
    seen = False
    for line in rows.splitlines():
        fields = line.split()
        if not fields or fields[0].startswith("#"):
            continue
        if fields[0] != card["index"] or len(fields) < 4:
            raise RuntimeError(f"Unexpected pmon row: {line}")
        seen = True
        if fields[1] == "-" or fields[2] == "G" and fields[-1] == "Xorg":
            continue
        pids.add(int(fields[1]))
    if not seen:
        raise RuntimeError("Missing GPU process telemetry")
    return pids


def idle_check():
    foreign = workloads() - {os.getpid()}
    if foreign:
        raise RuntimeError(f"Other processes on selected GPU: {foreign}")


def has_pid(text, pid, index=None):
    # Match the PID column of the NVIDIA process table, not a memory reading.
    if index is None:
        index = selected()["index"]
    return any(len(t) >= 6 and t[0] == "|" and t[1] == str(index)
               and t[4] == str(pid) and "G" in t[5] for t in map(str.split, text.splitlines()))


def render_nodes(bus):
    pci = bus.lower()[-12:]
    nodes = set()
    link = Path("/dev/dri/by-path", f"pci-{pci}-render")
    if link.exists():
        nodes.add(link.resolve())
    for entry in Path("/sys/bus/pci/devices", pci, "drm").glob("renderD*"):
        node = Path("/dev/dri", entry.name)
        if node.exists():
            nodes.add(node.resolve())
    return nodes


def egl_index(card):
    lib = ct.CDLL("libEGL.so.1")
    lib.eglGetProcAddress.restype = ct.c_void_p
    def function(name, result, *args):
        addr = lib.eglGetProcAddress(name.encode())
        if not addr:
            raise RuntimeError(f"Missing EGL function {name}")
        return ct.CFUNCTYPE(result, *args)(addr)
    ptr, integer = ct.c_void_p, ct.c_int
    devices, n = (ptr*32)(), integer()
    query_devices = function("eglQueryDevicesEXT", ct.c_uint, integer, ptr, ptr)
    string = function("eglQueryDeviceStringEXT", ct.c_char_p, ptr, integer)
    if not query_devices(len(devices), devices, ct.byref(n)):
        raise RuntimeError("Cannot enumerate EGL devices")
    nodes = render_nodes(card["pci.bus_id"])
    matches = []
    for i, device in enumerate(devices[:n.value]):
        if b"EGL_NV_device_cuda" not in (string(device, 0x3055) or b"").split():
            continue
        node = string(device, 0x3377)
        if node and Path(os.fsdecode(node)).resolve() in nodes:
            matches.append((i, os.fsdecode(node)))
    if len(matches) != 1:
        raise RuntimeError(f"Expected a unique NVIDIA EGL DRM node for {card}, got {matches}. "
                           "Check graphics driver, /dev/dri and PCI sysfs access.")
    return matches[0]


def create(*, probing=False):
    global _job_lock
    if not probing:
        verified()
    if _job_lock is None:
        _job_lock = claim()
    record = snapshot()
    idle_check()
    index, node = egl_index(record)
    ctx = moderngl.create_standalone_context(backend="egl", device_index=index, require=430)
    if "NVIDIA" not in ctx.info["GL_VENDOR"] or ctx.version_code < 430:
        raise RuntimeError(f"Need NVIDIA OpenGL >=4.3: {ctx.info['GL_VENDOR']}")
    record.update(egl_index=index, render_node=node, pid=os.getpid(),
                  renderer=ctx.info["GL_RENDERER"], opengl=ctx.info["GL_VERSION"])
    return ctx, record


def evidence_device():
    """Offline readers may check the frozen historical ledger without probing hardware."""
    if RUN:
        return selected()
    from .environment import REPORT
    old = json.loads((REPORT/"tables/evidence.json").read_text())
    return {"uuid": old["gpu"], "index": "1"}


def matches(record, expected):
    return all(record.get(k) == v for k,v in expected.items())
