"""Export development-only mesh probes on the archive host. No GPU required."""
import argparse
import ctypes as ct
import json
from pathlib import Path
import tempfile

import numpy as np

from scripts.audit_section import FRAMES, STATIONS, block_ids, stations
from src.e3.build_lod import native
from src.e3.prepare import require
from src.e3.replay import digest


def sample(lib, layer, ref, table, xy, matrices):
    valid, ids, n = block_ids(ref, xy)
    require(n == len(table), "Block count mismatch")
    vertices = np.load(layer/"vertices.npy").astype("f8")
    faces = np.load(layer/"qem-faces.npy", mmap_mode="r")
    window = np.column_stack((xy[valid], np.zeros(len(valid))))
    heights = np.full((len(valid), table.shape[1]), np.nan)
    for block in np.unique(ids):
        q = np.flatnonzero(ids == block)
        points = window[q]
        for level, row in enumerate(table[block]):
            start, count = map(int, row[:2])
            if count:
                z = np.empty(len(q))
                rc = lib.probe(vertices, faces[start:start+count], count, points, len(q), z)
                require(not rc and np.isfinite(z).all(), f"Probe failed {layer.name}/{block}/{level}")
                heights[q, level] = z
    frame = valid // len(STATIONS)
    points = np.column_stack((xy[valid], heights[:, 0], np.ones(len(valid))))
    clip = (matrices[frame] @ points[:, :, None])[:, :, 0]
    view = (abs(clip[:, :3]) <= clip[:, 3:]).all(axis=1) & (clip[:, 3] > 0)
    return frame[view], ids[view], heights[view]


def export(lib, root, scene, output):
    folder = root/"packed"/scene
    names = json.loads((folder/"scene.json").read_text())["names"]
    traces = root/"e3-1/trajectories" if scene == "D1" else folder/"trajectories"
    refs = (root/"e3-0" if scene == "D1" else root/"expanded"/scene)/"ref"
    manifest = json.loads((traces/"manifest.json").read_text())
    seeds = np.arange(3101, 3111)
    xy, matrices, planes, picks = [], [], [], []
    for seed in seeds:
        path = traces/f"{seed}.npz"
        trial = root/f"formal/{scene}/{seed}/B32-4"
        run = json.loads((trial/"run.json").read_text())
        require(digest(path) == manifest[str(seed)]["sha256"] == run["sha256"]
                and run["mode"] == "B32" and run["divisor"] == 4 and not run["infeasible"]
                and run["scene"] == scene and run["seed"] == seed, "Unpaired input")
        with np.load(path) as trace:
            xy.append(stations(trace["planes"][FRAMES], trace["target"]))
            matrices.append(trace["matrices"][FRAMES])
            planes.append(trace["planes"][600:])
        picks.append(np.load(trial/"levels.npy")[600:])
    xy = np.vstack(xy).reshape(-1, 2)
    matrices = np.vstack(matrices)
    tables, bounds, frames, blocks, heights = [], [], [], [], []
    offset = 0
    for name in names:
        layer = folder/name
        table = np.load(layer/"qem-levels.npy")
        f, b, z = sample(lib, layer, refs/(name+".npz"), table, xy, matrices)
        tables.append(table)
        bounds.append(np.load(layer/"meta.npy")[:, :6])
        frames.append(f)
        blocks.append(b+offset)
        heights.append(z)
        offset += len(table)
    table = np.vstack(tables)
    require(offset == picks[0].shape[1], "Unexpected B32 layout")
    np.savez_compressed(output/f"{scene}.npz", scene=scene, seeds=seeds, frames=FRAMES,
                        planes=planes, bounds=np.vstack(bounds), count=table[:, :, 1].astype(int),
                        surface=table[:, :, 2], levels=np.asarray(picks, dtype=np.int8),
                        frame=np.concatenate(frames), block=np.concatenate(blocks),
                        height=np.vstack(heights))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--scenes", choices=["D1", "D2", "D3"], nargs="+", default=["D1"])
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        lib = native(workdir=Path(tmp))
        f64 = np.ctypeslib.ndpointer(np.float64, flags="C_CONTIGUOUS")
        i32 = np.ctypeslib.ndpointer(np.int32, flags="C_CONTIGUOUS")
        lib.probe.argtypes = [f64, i32, ct.c_int, f64, ct.c_int, f64]
        for scene in args.scenes:
            export(lib, args.run, scene, args.output)
