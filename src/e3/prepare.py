"""E3-0 CPU stage. Keep the two sampling sets and all rejection reasons separate."""
import csv
import json
from pathlib import Path

import numpy as np
from pyogrio.raw import read
import shapely as sh

from .gdb import MICHIGAN, OUT, check_files, layers, sample

BLOCK = 128
ORIGIN = np.array([800000., 2400000.])
EXPECTED = {
    "Mi_10Trenton": (4251078, 8483430),
    "Mi_09BlackRiver": (3124028, 6236034),
    "Mi_08SaintPeter": (3371861, 6703928),
    "Mi_07PrairieduChein_Oneota": (4116140, 8204442),
}


def require(predicate, message):
    if not predicate:
        raise ValueError(message)


def valid_cells(mask):
    return mask[:-1, :-1] & mask[:-1, 1:] & mask[1:, :-1] & mask[1:, 1:]


def grid_mesh(z, transform):
    x, dx, rx, y, ry, dy = transform
    require(np.allclose([dx, rx, ry, dy], [250, 0, 0, -250]), transform)
    cells = valid_cells(np.isfinite(z))
    used = np.zeros_like(z, dtype=bool)
    rows, cols = cells.shape
    for i, j in [(0, 0), (1, 0), (0, 1), (1, 1)]:
        used[i:i+rows, j:j+cols] |= cells
    vertex_id = np.full(z.shape, -1, dtype=np.int32)
    r, c = np.nonzero(used)
    vertex_id[r, c] = np.arange(len(r), dtype=np.int32)
    vertices = np.column_stack((x + (c+.5)*dx - ORIGIN[0],
                                y + (r+.5)*dy - ORIGIN[1], z[r, c]))
    faces = np.empty((2*int(cells.sum()), 3), dtype=np.int32)
    blocks = []
    pos = 0
    for i in range(0, rows, BLOCK):
        for j in range(0, cols, BLOCK):
            rr, cc = np.nonzero(cells[i:i+BLOCK, j:j+BLOCK])
            if not len(rr):
                continue
            rr += i
            cc += j
            a, b = vertex_id[rr, cc], vertex_id[rr, cc+1]
            d, e = vertex_id[rr+1, cc+1], vertex_id[rr+1, cc]
            end = pos+2*len(rr)
            faces[pos:end:2] = np.column_stack((a, d, b))
            faces[pos+1:end:2] = np.column_stack((a, e, d))
            blocks.append((i, j, pos, end))
            pos = end
    require(pos == len(faces) and faces.min() >= 0, "Invalid mesh indices")
    return vertices, faces, np.asarray(blocks), vertex_id


def interpolate_mesh(vertex_id, vertices, transform, xy):
    """Independent readback via the compact vertex buffer and the fixed diagonal."""
    uv = (xy - [transform[0], transform[3]]) / [transform[1], transform[5]] - .5
    j, i = np.floor(uv).astype(int).T
    u, v = (uv - np.floor(uv)).T
    a = vertices[vertex_id[i, j], 2]
    d = vertices[vertex_id[i+1, j+1], 2]
    side = vertices[vertex_id[i+(v >= u), j+(u > v)], 2]
    return (1-np.maximum(u, v))*a + abs(u-v)*side + np.minimum(u, v)*d


def trace_sets(folder, z, tr, index, vertices):
    base = f"/vsizip/{MICHIGAN}/Mi_Basin_Shapefiles.zip/Mi_Basin_Shapefiles"
    meta, _, wkb, _ = read(base + "/TrentonLevelStructure.shp")
    lines, feature = sh.get_parts(sh.from_wkb(wkb), return_index=True)
    require("5070" in meta["crs"] and len(lines) == 232, "Wrong trace source")
    tree = sh.STRtree(lines)
    results = {}
    for kind, start, offset, expected in [
        ("build", 125, 250, 13751), ("eval", 250, 250, 13681), ("wide", 250, 500, 13093)
    ]:
        steps = [np.arange(start, line.length-250, 250) for line in lines]
        ids = np.repeat(np.arange(len(lines)), list(map(len, steps)))
        t = np.concatenate(steps)

        def at(delta):
            return sh.get_coordinates(sh.line_interpolate_point(lines[ids], t+delta))

        p = at(0)
        chord = at(125) - at(-125)
        norm = np.linalg.norm(chord, axis=1)
        normal = chord[:, ::-1]*[-1, 1]/np.where(norm > 0, norm, 1)[:, None]
        xy = np.stack((p + normal*offset, p - normal*offset), axis=1)
        heights = np.stack([sample(z, tr, xy[:, i]) for i in range(2)], axis=1)
        a, b = tree.query(sh.points(p), predicate="dwithin", distance=offset)
        near = np.zeros(len(t), dtype=bool)
        near[a[ids[a] != b]] = True
        reason = np.select([norm == 0, near, ~np.isfinite(heights).all(axis=1)],
                           ["zero_chord", "another_part", "outside_or_nodata"], default="ok")
        ok = reason == "ok"
        require(ok.sum() == expected and len(np.unique(ids[ok])) == 232, kind)
        with (folder / f"{kind}.csv").open("w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow("feature0 part0 arc_m offset_m x_l y_l x_r y_r z_l z_r reason".split())
            for i, part in enumerate(ids):
                writer.writerow([feature[part], part, t[i], offset, *xy[i].flat, *heights[i], reason[i]])
        xy, heights = xy[ok], heights[ok]
        recovered = interpolate_mesh(index, vertices, tr, xy.reshape(-1, 2)).reshape(-1, 2)
        err = float(abs(recovered-heights).max())
        require(err == 0, f"{kind} REF readback error {err}")
        delta = heights[:, 0]-heights[:, 1]
        cells = np.floor((xy-[tr[0], tr[3]])/[tr[1], tr[5]]-.5).astype(int)[:, :, ::-1]
        np.savez(folder / f"{kind}.npz", part=ids[ok], arc=t[ok], cells=cells,
                 xyz=np.dstack((xy-ORIGIN, heights)), delta=delta)
        stats = {"counts": dict(zip(*np.unique(reason, return_counts=True))),
                 "ref_max_m": err, "abs_height_p50_p95_m": np.percentile(abs(delta), [50, 95]).tolist()}
        if kind == "build":
            cross = (cells[:, 0]//BLOCK != cells[:, 1]//BLOCK).any(axis=1)
            locked = np.unique(cells[cross].reshape(-1, 2), axis=0)
            require((cross.sum(), len(locked)) == (269, 513), "Invalid cross-block locks")
            np.save(folder / "locked.npy", locked)
            stats.update(cross_block=int(cross.sum()), locked_cells=len(locked))
        results[kind] = stats
    return results


def synthetic(folder, z):
    """Cut one real, fully valid patch along nonintersecting piecewise-linear curves."""
    n = 256
    centers = [(i, j) for i in range(0, len(z)-n, BLOCK)
               for j in range(0, z.shape[1]-n, BLOCK)
               if np.isfinite(z[i:i+n+1, j:j+n+1]).all()]
    i, j = min(centers, key=lambda rc: np.linalg.norm(np.array(rc)+n/2-np.array(z.shape)/2))
    patch = z[i:i+n+1, j:j+n+1].astype(float)
    rr, cc = np.indices(patch.shape)
    checks = []
    for faults in [1, 4, 8]:
        split = np.arange(1, faults+1)*n//(faults+1)
        for step in (0, 5, 20):
            chunks, faces, seams = [], [], []
            count = 0
            previous = None
            for k, cols in enumerate(np.split(np.arange(n+1), split)):
                x, h = cc[:, cols].astype(float), patch[:, cols]
                # Add a common seam XY column to each side, with independent Z.
                for side in (-1, 1):
                    edge = k-1 if side == -1 else k
                    if not 0 <= edge < faults:
                        continue
                    col = split[edge]
                    alpha = .5 + .4*np.sin(np.arange(n+1)*2*np.pi/64 + edge)
                    seam_z = (1-alpha)*patch[:, col-1]+alpha*patch[:, col]
                    idx = 0 if side == -1 else x.shape[1]
                    x = np.insert(x, idx, col-1+alpha, axis=1)
                    h = np.insert(h, idx, seam_z, axis=1)
                ids = np.arange(x.size).reshape(x.shape)+count
                if previous is not None:
                    seams.append(np.column_stack((previous, ids[:, 0])))
                previous = ids[:, -1]
                chunks.append(np.stack((x*250, -rr[:, :1]*np.ones_like(x)*250, h+k*step), axis=-1).reshape(-1,3))
                a, b, d, e = ids[:-1,:-1], ids[:-1,1:], ids[1:,1:], ids[1:,:-1]
                faces.append(np.stack((a,d,b,a,e,d), axis=-1).reshape(-1,3))
                count += x.size
            verts, pairs = np.vstack(chunks), np.vstack(seams)
            jump = verts[pairs[:,1]] - verts[pairs[:,0]]
            error = float(abs(jump-[0,0,step]).max())
            require(error < 1e-10, "Injected jump mismatch")
            np.savez(folder/f"step_{faults}_{step}.npz", xyz=verts, faces=np.vstack(faces).astype("i4"),
                     seam=pairs, source_rc=[i,j])
            checks.append(dict(faults=faults, step_m=step, max_error_m=error, pairs=len(pairs)))
    return {"source_rc": [i,j], "cells_per_side": n, "cases": checks}


def main():
    folder = OUT / "ref"
    folder.mkdir(parents=True, exist_ok=True)
    summary = {"inputs": check_files(MICHIGAN), "origin_xy": ORIGIN.tolist(), "layers": {}}
    with layers(MICHIGAN) as (ds, read_grid):
        require(len(ds) == 41, "Expected 41 rasters")
        for name, counts in EXPECTED.items():
            z, tr = read_grid(ds[name])
            vertices, faces, blocks, index = grid_mesh(z, tr)
            require((np.isfinite(z).sum(), len(faces)) == counts, name)
            np.savez(folder/f"{name}.npz", xyz=vertices, faces=faces, blocks=blocks,
                     transform=tr, index=index, valid=np.isfinite(z))
            stats = dict(vertices=len(vertices), triangles=len(faces), blocks=len(blocks), transform=tr)
            print(name, stats, flush=True)
            summary["layers"][name] = stats
            if name == "Mi_10Trenton":
                summary["samples"] = trace_sets(folder, z, tr, index, vertices)
                summary["synthetic"] = synthetic(folder, z)
    (folder/"summary.json").write_text(json.dumps(summary, indent=2, default=int)+"\n")


if __name__ == "__main__":
    main()
