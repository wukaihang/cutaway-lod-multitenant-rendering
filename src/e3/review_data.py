"""Off-phase grid for supplementary REF-visible surface tests, disjoint from online weights."""
from pathlib import Path
import json
import numpy as np
from .build_lod import native
from .pack import CACHE
from .environment import REPORT
from .gdb import OUT
from .prepare import require
from .replay import kind_for, digest
from .trajectories import generate

ROOT = Path(__file__).resolve().parents[2]
STORE = OUT.parent / "review"
CONFIG = ROOT / "configs/e3/review.json"
PLAN = json.loads(CONFIG.read_text())
TABLES = REPORT / "tables"


def freeze_inputs(scene, names, dest):
    if scene == "D1":
        with np.load(OUT/"ref/build.npz") as f:
            build = f["xyz"]
    else:
        samples = np.load(CACHE/scene/names[0]/"samples.npy")
        build = np.repeat(samples[:, None], 2, axis=1)
    manifest = {}
    for seed in PLAN["seeds"]:
        path = dest/f"{seed}.npz"
        trace = generate(seed, build)
        if path.exists():
            with np.load(path) as old:
                require(all(np.array_equal(old[k], v) for k,v in trace.items()), "Review input drift")
        else:
            np.savez(path, **trace)
        manifest[seed] = digest(path)
    (dest/"manifest.json").write_text(json.dumps(manifest,indent=2)+"\n")


def prepare(scene, lib):
    d = STORE/scene
    d.mkdir(exist_ok=True, parents=True)
    names = json.loads((CACHE/scene/"scene.json").read_text())["names"]
    freeze_inputs(scene, names, d)
    root = OUT if scene=="D1" else OUT.parent/"expanded"/scene
    step, phase = PLAN["surface_stride"], PLAN["surface_phase"]
    surfaces, blocks, labels = [], [], []
    kinds = ("qem","b33","fch") if scene=="D1" else ("qem","b33")
    errors = {kind:[] for kind in kinds}
    for layer,name in enumerate(names,1):
        packed = CACHE/scene/name
        with np.load(root/"ref"/(name+".npz")) as f:
            xyz,grid,tiles,original = (f[k] for k in ("xyz","index","blocks","faces"))
        level_errors = {}
        for kind in kinds:
            prefix = kind_for(packed,kind)
            if prefix in level_errors:
                errors[kind].extend(level_errors[prefix])
                continue
            faces = np.load(packed/(prefix+"-faces.npy"), mmap_mode="r")
            lod = np.load(packed/(prefix+"-levels.npy"))
            groups = []
            for i,(r,c,lo,hi) in enumerate(tiles):
                ids = np.unique(original[lo:hi])
                query = grid[r+phase:r+128:step,c+phase:c+128:step].ravel()
                query = query[np.isin(query,ids)]
                if kind=="qem":
                    surfaces.append(xyz[query])
                    blocks.append(np.full(len(query),len(blocks)))
                    labels.append(np.full(len(query),layer))
                pos = xyz[ids].copy()
                pos -= pos.min(axis=0)
                pos[:,:2] = np.rint(pos[:,:2]/250.)
                sub = pos[np.searchsorted(ids,query)]
                x,y = sub[:,:2].astype(int).T
                err = np.full((len(query),5),np.nan)
                for j,(start,count,ez,_) in enumerate(lod[i]):
                    if count==0:
                        continue
                    mesh = np.searchsorted(ids, faces[int(start):int(start+count)]).astype("i4")
                    h = np.full((129,129),np.nan)
                    require(lib.heights(pos,len(mesh),mesh,129,129,h)==0,"Invalid level")
                    err[:,j] = abs(h[y,x]-sub[:,2])
                    require((err[:,j]<=ez+1e-8).all(),"Sample exceeds full maximum")
                require((err[:,0]<1e-8).all(),"Nonzero REF")
                groups.append(err)
            level_errors[prefix] = groups
            errors[kind].extend(groups)
        print(scene,name,len(blocks),flush=True)
    points = np.vstack(surfaces)
    np.savez(d/"probes.npz", xyz=points, block=np.concatenate(blocks), layer=np.concatenate(labels),
             **{k:np.vstack(v) for k,v in errors.items()})
    print(scene,len(points),flush=True)


if __name__ == "__main__":
    lib = native()
    for scene in PLAN["scenes"]:
        prepare(scene,lib)
