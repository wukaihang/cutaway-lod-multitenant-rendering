"""Static GPU buffers, selector inputs and separate offline vertical residuals."""
import json
import numpy as np
from .gdb import OUT
from .prepare import EXPECTED, BLOCK, require
from .build_lod import native

BASE = OUT.parent
CACHE = BASE/"packed"


def pack_layer(root, name, directory, kinds, lib):
    trenton = name=="Mi_10Trenton"
    with np.load(root/"ref"/(name+".npz")) as f:
        xyz, grid, blocks, original = [f[k] for k in ("xyz","index","blocks","faces")]
    directory.mkdir(exist_ok=True, parents=True)
    np.save(directory/"vertices",xyz.astype("f4"))
    data = []
    samples = []
    for r,c,lo,hi in blocks:
        ids = np.unique(original[lo:hi])
        points = xyz[ids]
        pick = grid[r:r+BLOCK+1:8,c:c+BLOCK+1:8].ravel()
        samples.append(xyz[pick[np.isin(pick,ids)]])
        data.append([*points.min(0),*points.max(0),len(samples[-1]),len(ids)])
    np.save(directory/"meta",np.array(data))
    np.save(directory/"samples",np.vstack(samples))
    for kind in kinds:
        if kind=="fch" and "qem" in kinds and not trenton:
            continue
        with np.load(root/kind/(name+".npz")) as f:
            table, faces = f["table"],f["faces"]
        require(np.array_equal(original,faces[:len(original)]), name)
        np.save(directory/(kind+"-faces"),faces)
        pair = np.load(OUT/kind/"pair_max.npy") if trenton else np.zeros(table.shape[:2])
        np.save(directory/(kind+"-levels"),np.dstack((table,pair)))
        if root.name=="full":
            continue
        # Offline, sorted absolute errors for each block x level. Shared boundary
        # vertices count once per adjacent submitted block, with zero error.
        groups = []
        for i,(_,_,lo,hi) in enumerate(blocks):
            ids = np.unique(original[lo:hi])
            pos = xyz[ids].copy()
            pos -= pos.min(axis=0)
            pos[:,:2] = np.rint(pos[:,:2]/250)
            x,y = pos[:,:2].astype(int).T
            for start,count,ez in table[i]:
                if not count:
                    groups.append(np.empty(0))
                    continue
                mesh = np.searchsorted(ids,faces[int(start):int(start+count)]).astype("i4")
                h = np.full((129,129),np.nan)
                require(lib.heights(pos,len(mesh),mesh,129,129,h)==0,"Invalid coverage")
                errors = abs(h[y,x]-pos[:,2])
                require(abs(errors.max()-ez)<1e-8, (ez,errors.max()))
                groups.append(np.sort(errors))
        np.save(directory/(kind+"-errors"),np.concatenate(groups))
        np.save(directory/(kind+"-lengths"),np.array(list(map(len,groups))))
    print(directory,flush=True)


def main():
    import sys
    lib = native()
    for scene in sys.argv[1:] or ["D1"]:
        root = OUT if scene=="D1" else BASE/"expanded"/scene
        stats = json.loads((root/("ref/summary.json" if scene=="D1" else "summary.json")).read_text())
        names = list(stats["layers"])
        kinds = {"D1":["qem","fch","b33"],"full":["fch","b33"]}.get(scene, ["qem","b33"])
        folder = CACHE/scene
        for name in names:
            d = folder/name
            if scene=="full" and name in EXPECTED:
                d.parent.mkdir(exist_ok=True,parents=True)
                if not d.exists():
                    d.symlink_to(CACHE/"D1"/name)
                continue
            pack_layer(root,name,d,kinds,lib)
        (folder/"scene.json").write_text(json.dumps(dict(names=names, inputs=stats["inputs"]), indent=2))


if __name__=="__main__":
    main()
