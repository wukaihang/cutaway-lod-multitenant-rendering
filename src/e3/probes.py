"""Height lookups for the pilot. Only build samples may guide selection."""
import ctypes as ct
import json

import numpy as np

from .build_lod import native
from .gdb import OUT
from .prepare import BLOCK, require


def main():
    lib = native()
    f64 = np.ctypeslib.ndpointer(np.float64, flags="C_CONTIGUOUS")
    i32 = np.ctypeslib.ndpointer(np.int32, flags="C_CONTIGUOUS")
    lib.probe.argtypes = [f64, i32, ct.c_int, f64, ct.c_int, f64]
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("method", choices=["qem", "fch", "b33"])
    folder = OUT / parser.parse_args().method
    with np.load(OUT/"ref/Mi_10Trenton.npz") as f:
        vertices, blocks = f["xyz"], f["blocks"]
    with np.load(folder/"Mi_10Trenton.npz") as f:
        table, faces = f["table"], f["faces"]
    by_rc = {tuple(b[:2]//BLOCK): i for i, b in enumerate(blocks)}
    stats = {}
    for kind in ("build", "eval", "wide"):
        with np.load(OUT/"ref"/f"{kind}.npz") as f:
            points = f["xyz"].reshape(-1, 3)
            where = np.array([by_rc[tuple(rc//BLOCK)] for rc in f["cells"].reshape(-1, 2)])
        errors = np.full((len(points), table.shape[1]), np.nan)
        for i in np.unique(where):
            take = where == i
            queries = points[take]
            z = np.empty(len(queries))
            for level, (start, count, _) in enumerate(table[i]):
                if not count:
                    continue
                ids = faces[int(start):int(start+count)]
                miss = lib.probe(vertices, ids, len(ids), queries, len(z), z)
                require(miss == 0, f"Missing point {miss} in {kind} block {i} level {level}")
                errors[take, level] = z-queries[:, 2]
        max_ref = float(abs(errors[:, 0]).max())
        require(max_ref < 1e-8, max_ref)
        errors[:, 0] = 0.  # numerical noise below 1e-8 m, verified above
        block = where.reshape(-1, 2)
        errors = errors.reshape(len(block), 2, -1)
        if kind == "build":
            cross = block[:, 0] != block[:, 1]
            require(np.nanmax(abs(errors[cross])) < 1e-8, "Cross-block locks broken")
            # A locked pair is independent of the two neighboring level choices.
            errors[cross] = 0
            e = np.zeros(table.shape[:2])
            np.maximum.at(e, block[:, 0], np.nan_to_num(abs(errors[:,0]-errors[:,1])))
            np.save(folder/"pair_max.npy", e)
        stats[kind] = dict(n=len(block), ref_roundoff_m=max_ref)
        np.savez(folder/f"{kind}_error.npz", blocks=block, error=errors)
    (folder/"probes.json").write_text(json.dumps(stats, indent=2)+"\n")
    print(stats)


if __name__ == "__main__":
    main()
