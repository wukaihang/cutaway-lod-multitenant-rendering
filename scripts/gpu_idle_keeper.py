#!/usr/bin/env python3
"""Keep configurable memory and compute load on GPUs that were idle at startup.

The monitor starts a holder only after consecutive idle samples. Once started,
the holder runs until the monitor is explicitly stopped.
"""

from __future__ import annotations

import argparse
import ctypes
import logging
import math
import os
import random
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

LOGGER = logging.getLogger("gpu-idle-keeper")
MIB = 1024 * 1024


class NvidiaSmiError(RuntimeError):
    """Raised when an nvidia-smi snapshot cannot be collected."""


class CudaError(RuntimeError):
    """Raised when a CUDA Driver API call fails."""


@dataclass(frozen=True)
class GpuSnapshot:
    index: int
    uuid: str
    memory_total_mib: int
    memory_used_mib: int
    utilization_percent: int

    @property
    def memory_fraction(self) -> float:
        return self.memory_used_mib / self.memory_total_mib


def _run_nvidia_smi(query: str) -> str:
    command = [
        "nvidia-smi",
        f"--query-{query}",
        "--format=csv,noheader,nounits",
    ]
    try:
        result = subprocess.run(
            command,
            check=True,
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise NvidiaSmiError(f"failed to run {' '.join(command)}: {exc}") from exc
    return result.stdout


def read_gpu_snapshots() -> dict[int, GpuSnapshot]:
    output = _run_nvidia_smi(
        "gpu=index,uuid,memory.total,memory.used,utilization.gpu"
    )
    snapshots: dict[int, GpuSnapshot] = {}
    for line in output.splitlines():
        fields = [field.strip() for field in line.split(",")]
        if len(fields) != 5:
            continue
        try:
            snapshot = GpuSnapshot(
                index=int(fields[0]),
                uuid=fields[1],
                memory_total_mib=int(fields[2]),
                memory_used_mib=int(fields[3]),
                utilization_percent=int(fields[4]),
            )
        except ValueError as exc:
            raise NvidiaSmiError(f"unexpected GPU row: {line!r}") from exc
        snapshots[snapshot.index] = snapshot
    if not snapshots:
        raise NvidiaSmiError("nvidia-smi returned no GPU rows")
    return snapshots


def read_compute_pids() -> dict[str, set[int]]:
    output = _run_nvidia_smi("compute-apps=gpu_uuid,pid")
    pids_by_uuid: dict[str, set[int]] = {}
    for line in output.splitlines():
        fields = [field.strip() for field in line.split(",")]
        if len(fields) != 2:
            continue
        try:
            pid = int(fields[1])
        except ValueError:
            continue
        pids_by_uuid.setdefault(fields[0], set()).add(pid)
    return pids_by_uuid


class CudaDriver:
    def __init__(self) -> None:
        try:
            self.lib = ctypes.CDLL("libcuda.so.1")
        except OSError as exc:
            raise CudaError(f"cannot load libcuda.so.1: {exc}") from exc

        self.lib.cuInit.argtypes = [ctypes.c_uint]
        self.lib.cuInit.restype = ctypes.c_int
        self.lib.cuDeviceGet.argtypes = [ctypes.POINTER(ctypes.c_int), ctypes.c_int]
        self.lib.cuDeviceGet.restype = ctypes.c_int
        self.lib.cuCtxCreate_v2.argtypes = [
            ctypes.POINTER(ctypes.c_void_p),
            ctypes.c_uint,
            ctypes.c_int,
        ]
        self.lib.cuCtxCreate_v2.restype = ctypes.c_int
        self.lib.cuCtxDestroy_v2.argtypes = [ctypes.c_void_p]
        self.lib.cuCtxDestroy_v2.restype = ctypes.c_int
        self.lib.cuMemGetInfo_v2.argtypes = [
            ctypes.POINTER(ctypes.c_size_t),
            ctypes.POINTER(ctypes.c_size_t),
        ]
        self.lib.cuMemGetInfo_v2.restype = ctypes.c_int
        self.lib.cuMemAlloc_v2.argtypes = [
            ctypes.POINTER(ctypes.c_uint64),
            ctypes.c_size_t,
        ]
        self.lib.cuMemAlloc_v2.restype = ctypes.c_int
        self.lib.cuMemFree_v2.argtypes = [ctypes.c_uint64]
        self.lib.cuMemFree_v2.restype = ctypes.c_int
        self.lib.cuModuleLoadData.argtypes = [
            ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p
        ]
        self.lib.cuModuleLoadData.restype = ctypes.c_int
        self.lib.cuModuleGetFunction.argtypes = [
            ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p, ctypes.c_char_p
        ]
        self.lib.cuModuleGetFunction.restype = ctypes.c_int
        self.lib.cuModuleUnload.argtypes = [ctypes.c_void_p]
        self.lib.cuModuleUnload.restype = ctypes.c_int
        self.lib.cuLaunchKernel.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint, ctypes.c_uint, ctypes.c_uint,
            ctypes.c_uint, ctypes.c_uint, ctypes.c_uint,
            ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
        ]
        self.lib.cuLaunchKernel.restype = ctypes.c_int
        self.lib.cuCtxSynchronize.argtypes = []
        self.lib.cuCtxSynchronize.restype = ctypes.c_int

    def check(self, result: int, operation: str) -> None:
        if result != 0:
            raise CudaError(f"{operation} failed with CUDA error {result}")

    def init(self) -> None:
        self.check(self.lib.cuInit(0), "cuInit")

    def create_context(self, gpu_index: int) -> ctypes.c_void_p:
        device = ctypes.c_int()
        self.check(self.lib.cuDeviceGet(ctypes.byref(device), gpu_index), "cuDeviceGet")
        context = ctypes.c_void_p()
        self.check(
            self.lib.cuCtxCreate_v2(ctypes.byref(context), 0, device),
            "cuCtxCreate_v2",
        )
        return context

    def memory_info(self) -> tuple[int, int]:
        free_bytes = ctypes.c_size_t()
        total_bytes = ctypes.c_size_t()
        self.check(
            self.lib.cuMemGetInfo_v2(
                ctypes.byref(free_bytes), ctypes.byref(total_bytes)
            ),
            "cuMemGetInfo_v2",
        )
        return free_bytes.value, total_bytes.value

    def allocate(self, size_bytes: int) -> int:
        pointer = ctypes.c_uint64()
        self.check(
            self.lib.cuMemAlloc_v2(ctypes.byref(pointer), size_bytes),
            f"cuMemAlloc_v2({size_bytes})",
        )
        return pointer.value

    def free(self, pointer: int) -> None:
        self.check(self.lib.cuMemFree_v2(pointer), "cuMemFree_v2")

    def destroy_context(self, context: ctypes.c_void_p) -> None:
        self.check(self.lib.cuCtxDestroy_v2(context), "cuCtxDestroy_v2")

    def load_kernel(self, ptx: bytes) -> tuple[ctypes.c_void_p, ctypes.c_void_p]:
        module = ctypes.c_void_p()
        ptx_buffer = ctypes.create_string_buffer(ptx)
        self.check(
            self.lib.cuModuleLoadData(ctypes.byref(module), ptx_buffer),
            "cuModuleLoadData",
        )
        function = ctypes.c_void_p()
        try:
            self.check(
                self.lib.cuModuleGetFunction(
                    ctypes.byref(function), module, b"spin"
                ),
                "cuModuleGetFunction",
            )
        except CudaError:
            self.lib.cuModuleUnload(module)
            raise
        return module, function

    def launch_spin(self, function: ctypes.c_void_p, cycles: int) -> None:
        duration = ctypes.c_uint64(cycles)
        argument = ctypes.cast(ctypes.byref(duration), ctypes.c_void_p)
        arguments = (ctypes.c_void_p * 1)(argument)
        self.check(
            self.lib.cuLaunchKernel(
                function, 1, 1, 1, 1, 1, 1, 0, None, arguments, None
            ),
            "cuLaunchKernel",
        )
        self.check(self.lib.cuCtxSynchronize(), "cuCtxSynchronize")

    def unload_module(self, module: ctypes.c_void_p) -> None:
        self.check(self.lib.cuModuleUnload(module), "cuModuleUnload")


SPIN_SOURCE = b'''
extern "C" __global__ void spin(unsigned long long cycles) {
    unsigned long long start = clock64();
    while (clock64() - start < cycles) { }
}
'''


def compile_spin_kernel() -> bytes:
    """Compile a small bounded kernel without needing nvcc on the service PATH."""
    try:
        nvrtc = ctypes.CDLL("libnvrtc.so.12")
    except OSError as exc:
        raise CudaError(f"cannot load libnvrtc.so.12: {exc}") from exc

    nvrtc.nvrtcCreateProgram.argtypes = [
        ctypes.POINTER(ctypes.c_void_p), ctypes.c_char_p, ctypes.c_char_p,
        ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p,
    ]
    nvrtc.nvrtcCreateProgram.restype = ctypes.c_int
    nvrtc.nvrtcCompileProgram.argtypes = [
        ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p
    ]
    nvrtc.nvrtcCompileProgram.restype = ctypes.c_int
    nvrtc.nvrtcGetPTXSize.argtypes = [
        ctypes.c_void_p, ctypes.POINTER(ctypes.c_size_t)
    ]
    nvrtc.nvrtcGetPTXSize.restype = ctypes.c_int
    nvrtc.nvrtcGetPTX.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    nvrtc.nvrtcGetPTX.restype = ctypes.c_int
    nvrtc.nvrtcGetProgramLogSize.argtypes = [
        ctypes.c_void_p, ctypes.POINTER(ctypes.c_size_t)
    ]
    nvrtc.nvrtcGetProgramLogSize.restype = ctypes.c_int
    nvrtc.nvrtcGetProgramLog.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    nvrtc.nvrtcGetProgramLog.restype = ctypes.c_int
    nvrtc.nvrtcDestroyProgram.argtypes = [ctypes.POINTER(ctypes.c_void_p)]
    nvrtc.nvrtcDestroyProgram.restype = ctypes.c_int

    program = ctypes.c_void_p()
    result = nvrtc.nvrtcCreateProgram(
        ctypes.byref(program), SPIN_SOURCE, b"gpu_idle_spin.cu", 0, None, None
    )
    if result:
        raise CudaError(f"nvrtcCreateProgram failed with error {result}")
    try:
        result = nvrtc.nvrtcCompileProgram(program, 0, None)
        if result:
            log_size = ctypes.c_size_t()
            nvrtc.nvrtcGetProgramLogSize(program, ctypes.byref(log_size))
            log = ctypes.create_string_buffer(log_size.value)
            nvrtc.nvrtcGetProgramLog(program, log)
            raise CudaError(f"nvrtcCompileProgram failed: {log.value.decode(errors='replace')}")
        ptx_size = ctypes.c_size_t()
        if nvrtc.nvrtcGetPTXSize(program, ctypes.byref(ptx_size)):
            raise CudaError("nvrtcGetPTXSize failed")
        ptx = ctypes.create_string_buffer(ptx_size.value)
        if nvrtc.nvrtcGetPTX(program, ptx):
            raise CudaError("nvrtcGetPTX failed")
        return ptx.raw
    finally:
        nvrtc.nvrtcDestroyProgram(ctypes.byref(program))


def run_compute_load(
    driver: CudaDriver,
    function: ctypes.c_void_p,
    gpu_index: int,
    min_utilization_percent: int,
    max_utilization_percent: int,
    stop_event: threading.Event,
) -> None:
    """Use short kernels with a randomly varying target utilization range."""
    period_seconds = 0.1
    target_utilization_percent = random.uniform(
        min_utilization_percent, max_utilization_percent
    )
    duty_fraction = target_utilization_percent / 100
    next_feedback = time.monotonic() + 2.0
    while not stop_event.is_set():
        period_start = time.monotonic()
        busy_seconds = period_seconds * duty_fraction
        busy_until = period_start + busy_seconds
        while time.monotonic() < busy_until and not stop_event.is_set():
            driver.launch_spin(function, 4_000_000)
        stop_event.wait(max(0, period_start + period_seconds - time.monotonic()))
        if time.monotonic() >= next_feedback and not stop_event.is_set():
            try:
                snapshot = read_gpu_snapshots()[gpu_index]
            except (NvidiaSmiError, KeyError) as exc:
                LOGGER.warning("GPU %d utilization feedback unavailable: %s", gpu_index, exc)
            else:
                error = target_utilization_percent - snapshot.utilization_percent
                duty_fraction = min(0.95, max(0.0, duty_fraction + 0.2 * error / 100))
                target_utilization_percent = random.uniform(
                    min_utilization_percent, max_utilization_percent
                )
                LOGGER.debug(
                    "GPU %d measured utilization %d%%; compute duty %.1f%%; next target %.1f%%",
                    gpu_index,
                    snapshot.utilization_percent,
                    duty_fraction * 100,
                    target_utilization_percent,
                )
            next_feedback = time.monotonic() + 2.0


def run_holder(
    gpu_index: int,
    min_fraction: float,
    max_fraction: float,
    min_utilization_percent: int,
    max_utilization_percent: int,
) -> int:
    stop_event = threading.Event()

    def request_stop(_signum: int, _frame: object) -> None:
        stop_event.set()

    signal.signal(signal.SIGINT, request_stop)
    signal.signal(signal.SIGTERM, request_stop)

    driver = CudaDriver()
    context: ctypes.c_void_p | None = None
    module: ctypes.c_void_p | None = None
    allocations: list[int] = []
    try:
        driver.init()
        pinned = os.environ.get("CUTAWAY_HOLDER_UUID")
        if pinned and (os.environ.get("CUDA_VISIBLE_DEVICES") != pinned
                       or read_gpu_snapshots()[gpu_index].uuid != pinned):
            raise CudaError("GPU UUID mismatch")
        context = driver.create_context(0 if pinned else gpu_index)
        free_bytes, total_bytes = driver.memory_info()
        initial_used = total_bytes - free_bytes
        target_fraction = random.uniform(min_fraction, max_fraction)
        target_used = math.ceil(total_bytes * target_fraction)
        bytes_to_allocate = max(0, target_used - initial_used)

        chunk_size = 1024 * MIB
        remaining = bytes_to_allocate
        while remaining > 0:
            allocation_size = min(chunk_size, remaining)
            allocations.append(driver.allocate(allocation_size))
            remaining -= allocation_size

        free_after, total_after = driver.memory_info()
        used_after = total_after - free_after
        LOGGER.info(
            "holder ready: GPU %d, PID %d, target fraction %.1f%%, allocated %.1f MiB, device usage %.2f%%",
            gpu_index,
            os.getpid(),
            target_fraction * 100,
            bytes_to_allocate / MIB,
            used_after / total_after * 100,
        )
        if max_utilization_percent:
            module, function = driver.load_kernel(compile_spin_kernel())
            LOGGER.info(
                "GPU %d compute load enabled: target utilization %d-%d%%",
                gpu_index,
                min_utilization_percent,
                max_utilization_percent,
            )
            run_compute_load(
                driver,
                function,
                gpu_index,
                min_utilization_percent,
                max_utilization_percent,
                stop_event,
            )
        else:
            stop_event.wait()
        return 0
    except (CudaError, OSError) as exc:
        LOGGER.error("holder failed on GPU %d: %s", gpu_index, exc)
        return 1
    finally:
        if module is not None:
            try:
                driver.unload_module(module)
            except CudaError as exc:
                LOGGER.warning("failed to unload GPU module: %s", exc)
        for pointer in reversed(allocations):
            try:
                driver.free(pointer)
            except CudaError as exc:
                LOGGER.warning("failed to free GPU allocation: %s", exc)
        if context is not None:
            try:
                driver.destroy_context(context)
            except CudaError as exc:
                LOGGER.warning("failed to destroy CUDA context: %s", exc)


class GpuIdleKeeper:
    def __init__(
        self,
        gpu_indices: Iterable[int],
        target_fraction: float | None = None,
        target_utilization_percent: int | None = None,
        interval_seconds: float = 10.0,
        idle_samples: int = 2,
        idle_memory_fraction: float = 0.10,
        idle_utilization_percent: int = 5,
        *,
        min_fraction: float = 0.60,
        max_fraction: float = 0.80,
        min_utilization_percent: int = 40,
        max_utilization_percent: int = 70,
    ) -> None:
        if target_fraction is not None:
            min_fraction = max_fraction = target_fraction
        if target_utilization_percent is not None:
            min_utilization_percent = max_utilization_percent = (
                target_utilization_percent
            )
        self.gpu_indices = tuple(gpu_indices)
        self.min_fraction = min_fraction
        self.max_fraction = max_fraction
        self.min_utilization_percent = min_utilization_percent
        self.max_utilization_percent = max_utilization_percent
        self.interval_seconds = interval_seconds
        self.idle_samples_required = idle_samples
        self.idle_memory_fraction = idle_memory_fraction
        self.idle_utilization_percent = idle_utilization_percent
        self.idle_samples = {index: 0 for index in self.gpu_indices}
        self.holders: dict[int, subprocess.Popen[bytes]] = {}
        self.stop_event = threading.Event()

    def request_stop(self, _signum: int, _frame: object) -> None:
        self.stop_event.set()

    def start_holder(self, gpu_index: int) -> None:
        command = [
            sys.executable,
            str(Path(__file__).resolve()),
            "hold",
            "--gpu",
            str(gpu_index),
            "--min-fraction",
            str(self.min_fraction),
            "--max-fraction",
            str(self.max_fraction),
            "--min-utilization",
            str(self.min_utilization_percent),
            "--max-utilization",
            str(self.max_utilization_percent),
        ]
        process = subprocess.Popen(command)
        self.holders[gpu_index] = process
        LOGGER.info(
            "started holder PID %d on GPU %d (memory %.1f%%-%.1f%%, compute %d%%-%d%%)",
            process.pid,
            gpu_index,
            self.min_fraction * 100,
            self.max_fraction * 100,
            self.min_utilization_percent,
            self.max_utilization_percent,
        )

    def stop_holder(self, gpu_index: int, reason: str) -> None:
        process = self.holders.pop(gpu_index, None)
        if process is None:
            return
        LOGGER.info(
            "stopping holder PID %d on GPU %d: %s", process.pid, gpu_index, reason
        )
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                LOGGER.warning("holder PID %d did not stop; sending SIGKILL", process.pid)
                process.kill()
                process.wait(timeout=3)

    def reap_holders(self) -> None:
        for gpu_index, process in list(self.holders.items()):
            return_code = process.poll()
            if return_code is not None:
                LOGGER.warning(
                    "holder PID %d on GPU %d exited with status %d",
                    process.pid,
                    gpu_index,
                    return_code,
                )
                self.holders.pop(gpu_index, None)
                self.idle_samples[gpu_index] = 0

    def sample(self) -> None:
        self.reap_holders()
        snapshots = read_gpu_snapshots()
        compute_pids = read_compute_pids()

        missing = sorted(set(self.gpu_indices) - set(snapshots))
        if missing:
            raise NvidiaSmiError(f"configured GPU indices do not exist: {missing}")

        for gpu_index in self.gpu_indices:
            snapshot = snapshots[gpu_index]
            holder = self.holders.get(gpu_index)
            if holder is not None:
                continue

            is_idle = (
                not compute_pids.get(snapshot.uuid)
                and snapshot.memory_fraction <= self.idle_memory_fraction
                and snapshot.utilization_percent <= self.idle_utilization_percent
            )
            if not is_idle:
                self.idle_samples[gpu_index] = 0
                continue

            self.idle_samples[gpu_index] += 1
            if self.idle_samples[gpu_index] >= self.idle_samples_required:
                self.start_holder(gpu_index)
                self.idle_samples[gpu_index] = 0

    def run(self) -> int:
        signal.signal(signal.SIGINT, self.request_stop)
        signal.signal(signal.SIGTERM, self.request_stop)
        LOGGER.info(
            "monitoring GPUs %s every %.1fs; memory target=%.1f%%-%.1f%%, compute target=%d%%-%d%%, idle_samples=%d",
            ",".join(map(str, self.gpu_indices)),
            self.interval_seconds,
            self.min_fraction * 100,
            self.max_fraction * 100,
            self.min_utilization_percent,
            self.max_utilization_percent,
            self.idle_samples_required,
        )
        try:
            while not self.stop_event.is_set():
                try:
                    self.sample()
                except NvidiaSmiError as exc:
                    LOGGER.error("GPU snapshot failed: %s", exc)
                self.stop_event.wait(self.interval_seconds)
        finally:
            for gpu_index in list(self.holders):
                self.stop_holder(gpu_index, "monitor shutting down")
        return 0


def fraction(value: str) -> float:
    parsed = float(value)
    if not 0.50 < parsed < 0.95:
        raise argparse.ArgumentTypeError("must be greater than 0.50 and less than 0.95")
    return parsed


def positive_float(value: str) -> float:
    parsed = float(value)
    if parsed <= 0:
        raise argparse.ArgumentTypeError("must be positive")
    return parsed


def positive_int(value: str) -> int:
    parsed = int(value)
    if parsed <= 0:
        raise argparse.ArgumentTypeError("must be positive")
    return parsed


def utilization_target(value: str) -> int:
    parsed = int(value)
    if not 0 <= parsed <= 95:
        raise argparse.ArgumentTypeError("must be between 0 and 95")
    return parsed


def gpu_list(value: str) -> tuple[int, ...]:
    try:
        parsed = tuple(dict.fromkeys(int(part.strip()) for part in value.split(",")))
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be comma-separated GPU indices") from exc
    if not parsed or any(index < 0 for index in parsed):
        raise argparse.ArgumentTypeError("must contain non-negative GPU indices")
    return parsed


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    monitor = subparsers.add_parser("monitor", help="monitor GPUs and manage holders")
    monitor.add_argument("--gpus", type=gpu_list, default=(0, 1))
    monitor.add_argument("--min-fraction", type=fraction, default=0.60)
    monitor.add_argument("--max-fraction", type=fraction, default=0.80)
    monitor.add_argument("--min-utilization", type=utilization_target, default=40)
    monitor.add_argument("--max-utilization", type=utilization_target, default=70)
    monitor.add_argument("--target-fraction", type=fraction, default=None)
    monitor.add_argument("--target-utilization", type=utilization_target, default=None)
    monitor.add_argument("--interval", type=positive_float, default=10.0)
    monitor.add_argument("--idle-samples", type=positive_int, default=2)
    monitor.add_argument("--idle-memory-fraction", type=float, default=0.10)
    monitor.add_argument("--idle-utilization", type=int, default=5)

    holder = subparsers.add_parser("hold", help=argparse.SUPPRESS)
    holder.add_argument("--gpu", type=int, required=True)
    holder.add_argument("--min-fraction", type=fraction, default=0.60)
    holder.add_argument("--max-fraction", type=fraction, default=0.80)
    holder.add_argument("--min-utilization", type=utilization_target, default=40)
    holder.add_argument("--max-utilization", type=utilization_target, default=70)
    holder.add_argument("--target-fraction", type=fraction, default=None)
    holder.add_argument("--target-utilization", type=utilization_target, default=None)
    return parser


def resolve_ranges(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    if args.target_fraction is not None:
        args.min_fraction = args.max_fraction = args.target_fraction
    if args.target_utilization is not None:
        args.min_utilization = args.max_utilization = args.target_utilization
    if args.min_fraction > args.max_fraction:
        parser.error("--min-fraction must not exceed --max-fraction")
    if args.min_utilization > args.max_utilization:
        parser.error("--min-utilization must not exceed --max-utilization")


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    parser = build_parser()
    args = parser.parse_args()
    resolve_ranges(parser, args)
    if args.command == "hold":
        return run_holder(
            args.gpu,
            args.min_fraction,
            args.max_fraction,
            args.min_utilization,
            args.max_utilization,
        )

    keeper = GpuIdleKeeper(
        gpu_indices=args.gpus,
        min_fraction=args.min_fraction,
        max_fraction=args.max_fraction,
        min_utilization_percent=args.min_utilization,
        max_utilization_percent=args.max_utilization,
        interval_seconds=args.interval,
        idle_samples=args.idle_samples,
        idle_memory_fraction=args.idle_memory_fraction,
        idle_utilization_percent=args.idle_utilization,
    )
    return keeper.run()


if __name__ == "__main__":
    raise SystemExit(main())
