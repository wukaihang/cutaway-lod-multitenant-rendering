"""Generate and validate the endpoint-QEM hierarchy for the single-card pilot."""
import ctypes as ct
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import time
import tempfile

import numpy as np
import pymetis
from scipy.sparse import csr_matrix

from .gdb import OUT
from .prepare import BLOCK, EXPECTED, require

DIVISORS = (2, 4, 8, 16)


def native(*, workdir=None):
    cpp = Path(__file__).with_name("qem.cpp")
    with tempfile.TemporaryDirectory(dir=OUT if workdir is None else workdir) as tmp:
        obj = Path(tmp) / "qem.so"
        subprocess.run(["g++", "-std=c++17", "-Wall", "-Wextra", "-O3", "-shared",
                    "-fPIC", str(cpp), "-o", str(obj)], check=True)
        lib = ct.CDLL(str(obj))
    i = ct.c_int
    array = np.ctypeslib.ndpointer
    f64 = array(np.float64, flags="C_CONTIGUOUS")
    i32 = array(np.int32, flags="C_CONTIGUOUS")
    u8 = array(np.uint8, flags="C_CONTIGUOUS")
    lib.simplify.argtypes = [i, f64, u8, i, i32, i, i32, i32, i32, f64, i, u8, i]
    lib.heights.argtypes = [f64, i, i32, i, i, f64]
    return lib


def boundary(faces):
    # The local IDs fit in 16 bits. Sort each undirected edge just once.
    a = faces.astype(np.uint32)
    b = a[:, [1, 2, 0]]
    keys, counts = np.unique((np.minimum(a, b) << 16) | np.maximum(a, b), return_counts=True)
    require(counts.max() <= 2, "Nonmanifold edge")
    return keys[counts == 1]


def partition_boundary(p, local):
    """C02 adaptation: dual graph of one horizon, fixed ~2048-face parent groups."""
    fixed = np.zeros(len(p), dtype=np.uint8)
    parts = (len(local)+2047)//2048
    if parts == 1:
        return fixed
    faces = p[local]
    centers = faces.mean(axis=1)
    normals = np.cross(faces[:,1]-faces[:,0], faces[:,2]-faces[:,0])
    normals /= np.linalg.norm(normals, axis=1, keepdims=True)
    a, b = local.astype(np.uint32), local[:, [1,2,0]].astype(np.uint32)
    edges = ((np.minimum(a,b)<<16) | np.maximum(a,b)).ravel()
    ids = np.argsort(edges)
    same = edges[ids[:-1]] == edges[ids[1:]]
    left, right = ids[:-1][same]//3, ids[1:][same]//3
    if not len(left):
        return fixed
    distance = np.linalg.norm(centers[left]-centers[right], axis=1)
    cosine = (normals[left]*normals[right]).sum(axis=1)
    weight = 1+np.rint(1000*(1+cosine)/(1+distance/250)).astype(int)
    adj = csr_matrix((weight,(left,right)),shape=(len(local),)*2)
    adj = adj+adj.T
    adj.sort_indices()
    graph = pymetis.CSRAdjacency(adj.indptr.tolist(), adj.indices.tolist())
    result = pymetis.part_graph(parts, adjacency=graph, eweights=adj.data.tolist(),
                                options=pymetis.Options(seed=3001))
    label = np.asarray(result.vertex_part)
    cut = edges[ids[:-1][same]][label[left]!=label[right]]
    fixed[cut>>16] = fixed[cut & 65535] = 1
    return fixed


def simplify_block(lib, xyz, faces, extra, samples, c02, snap_grid=False):
    ids, local = np.unique(faces.ravel(), return_inverse=True)
    local = local.reshape(-1, 3).astype(np.int32)
    p = xyz[ids].copy()
    offset = p.min(axis=0)
    p -= offset
    samples = np.ascontiguousarray(samples.reshape(-1, 3) - offset)
    part = partition_boundary(p, local) if c02 else np.zeros(len(p), dtype=np.uint8)
    grid = p.copy()
    grid[:, :2] = np.rint(p[:, :2] / 250.)
    require(len(p) <= (BLOCK+1)**2 and grid[:, :2].max() <= BLOCK, "Oversized block")
    edge = boundary(local)
    fixed = np.isin(ids, extra).astype(np.uint8)
    fixed[edge >> 16] = 1
    fixed[edge & 65535] = 1
    targets = np.asarray([len(local)//d for d in DIVISORS], dtype=np.int32)
    counts = np.empty_like(targets)
    buffer = np.empty((len(targets), *local.shape), dtype=np.int32)
    if snap_grid:
        # A sub-nanometre affine roundoff can make a collinear collapse appear CCW.
        require(np.max(abs(p[:,:2]-250*grid[:,:2])) < 1e-7, "Unexpected grid drift")
        p[:,:2] = 250*grid[:,:2]
    code = lib.simplify(len(p), p, fixed, len(local), local, len(targets), targets,
                        buffer, counts, samples, len(samples), part, c02)
    require(code == 0, f"Simplification failed with code {code}")
    col, row = grid[:, :2].astype(int).T
    output = []
    previous = len(local)
    for k, count in enumerate(counts):
        if count == previous:
            continue
        reduced = buffer[k, :count]
        require(np.array_equal(boundary(reduced), edge), "Changed outer or hole boundary")
        require(np.all(np.isin(np.flatnonzero(fixed), reduced)), "Lost a locked vertex")
        heights = np.full((BLOCK+1, BLOCK+1), np.nan)
        require(lib.heights(grid, count, reduced, BLOCK+1, BLOCK+1, heights) == 0, "Folded face")
        err = abs(heights[row, col] - grid[:, 2]).max()
        require(np.isfinite(err), "Hole in grid coverage")
        output.append((ids[reduced], float(err)))
        previous = count
    return output, int(fixed.sum()), len(ids)


def build(name, lib, folder, method, root=OUT):
    with np.load(root / "ref" / f"{name}.npz") as source:
        xyz, faces, blocks = (source[key] for key in ("xyz", "faces", "blocks"))
        extra = np.array([], dtype=np.int32)
        if name == "Mi_10Trenton":
            r, c = np.load(OUT / "ref" / "locked.npy").T
            index = source["index"]
            extra = np.unique([index[r+i, c+j] for i in (0,1) for j in (0,1)])
            require(extra.min() >= 0, "Missing a locked cell")
    by_block = {}
    if name == "Mi_10Trenton" and method == "fch":
        with np.load(OUT/"ref/build.npz") as f:
            for pair, rc in zip(f["xyz"], f["cells"]//BLOCK):
                if np.array_equal(rc[0], rc[1]):
                    by_block.setdefault(tuple(rc[0]), []).append(pair)

    def reduce(block):
        r, c, start, end = block
        samples = np.asarray(by_block.get((r//BLOCK, c//BLOCK), []))
        # The full-scale run retained already validated layers 01–16. From
        # layer 17 onward use the nominal lattice for orientation tests.
        return simplify_block(lib, xyz, faces[start:end], extra, samples, method == "b33",
                              snap_grid=root.name=="full" and int(name[3:5])>=17)
    # REF indices occupy the first segment. Per-level table: start, count, E_z.
    table = np.zeros((len(blocks), len(DIVISORS)+1, 3))
    table[:, 1:, 2] = np.inf
    table[:, 0, 0] = blocks[:, 2]
    table[:, 0, 1] = blocks[:, 3]-blocks[:, 2]
    chunks = [faces]
    offset = len(faces)
    fixed = total = 0
    with ThreadPoolExecutor(max_workers=6) as pool:
        for i, (levels, locked, nv) in enumerate(pool.map(reduce, blocks)):
            fixed += locked
            total += nv
            for k, (indices, error) in enumerate(levels, 1):
                table[i, k] = (offset, len(indices), error)
                chunks.append(indices)
                offset += len(indices)
    np.savez(folder/f"{name}.npz", faces=np.concatenate(chunks), table=table)
    return dict(blocks=len(blocks), locked_block_vertices=fixed, block_vertices=total,
                level_counts=np.bincount(np.isfinite(table[:,:,2]).sum(axis=1)).tolist(),
                min_triangles=int(np.where(table[:,:,1]>0, table[:,:,1], np.inf).min(axis=1).sum()))


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("method", choices=["qem", "fch", "b33"])
    method = parser.parse_args().method
    folder = OUT / method
    folder.mkdir(exist_ok=True, parents=True)
    lib = native()
    summary = {}
    for name in EXPECTED:
        t = time.monotonic()
        if method == "fch" and name != "Mi_10Trenton":
            # Pair constraints only apply to Trenton, reuse the identical QEM geometry.
            target = folder/f"{name}.npz"
            if not target.is_symlink():
                target.symlink_to(f"../qem/{name}.npz")
            summary[name] = json.loads((OUT/"qem/summary.json").read_text())[name]
            continue
        summary[name] = build(name, lib, folder, method)
        summary[name]["seconds"] = time.monotonic()-t
        print(name, summary[name], flush=True)
    (folder/"summary.json").write_text(json.dumps(summary, indent=2)+"\n")


if __name__ == "__main__":
    main()
