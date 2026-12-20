"""Build the 41-layer stress scene and fixed four-horizon external scenes."""
import json
from pathlib import Path
import time
import numpy as np
from .gdb import OUT, layers, check_files, MICHIGAN, PRW
from .prepare import EXPECTED, grid_mesh, require
from .build_lod import build, native

BASE = OUT.parent
PRW_LAYERS = ["PRW_Top"+s for s in ("BelleFourcheShale","InyanKaraGroup","MadisonGroup","DeadwoodFormation")]


def save_layer(root, name, z, tr, lib, methods):
    ref = root/"ref"/(name+".npz")
    if not ref.exists():
        t = time.monotonic()
        vertices, faces, blocks, index = grid_mesh(z, tr)
        np.savez(ref, xyz=vertices, faces=faces, blocks=blocks, index=index, transform=tr)
        stats = dict(vertices=len(vertices), triangles=len(faces), blocks=len(blocks),
                     grid_seconds=time.monotonic()-t)
        ref.with_suffix(".json").write_text(json.dumps(stats))
        del vertices, faces, blocks, index
    stats = json.loads(ref.with_suffix(".json").read_text())
    for method in methods:
        record = root/method/(name+".json")
        if not record.exists():
            t = time.monotonic()
            info = build(name, lib, root/method, method, root)
            info["seconds"] = time.monotonic()-t
            record.write_text(json.dumps(info))
        stats[method] = json.loads(record.read_text())
    print(root.name, name, stats["triangles"], time.strftime("%T"), flush=True)
    return stats


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("scenes", choices=("D2","D3","full"), nargs="+")
    scenes = parser.parse_args().scenes
    lib = native()
    for scene in scenes:
        root = BASE/"expanded"/scene
        methods = ["fch","b33"] if scene=="full" else ["qem","b33"]
        for d in ["ref",*methods]:
            (root/d).mkdir(parents=True,exist_ok=True)
        stats = {}
        if scene != "full":
            inputs = check_files(PRW)
            for name in PRW_LAYERS:
                with np.load(OUT/"prw"/(name+".npz")) as f:
                    z = np.where(f["region"]==int(scene[1])-1, f["height"], np.nan)
                    stats[name] = save_layer(root, name, z, f["transform"], lib, methods)
        else:
            inputs = check_files(MICHIGAN)
            for name, info in json.loads((OUT/"ref/summary.json").read_text())["layers"].items():
                stats[name] = info
                for d in ["ref", *methods]:
                    target = root/d/(name+".npz")
                    if not target.is_symlink():
                        target.symlink_to(Path("../../../e3-0")/d/target.name)
                    if d!="ref":
                        stats[name][d] = json.loads((OUT/d/"summary.json").read_text())[name]
            with layers(MICHIGAN) as (ds, read):
                for name in sorted(set(ds)-set(EXPECTED)):
                    z, tr = read(ds[name])
                    stats[name] = save_layer(root, name, z, tr, lib, methods)
            require(len(stats)==41 and sum(r["triangles"] for r in stats.values())==217712830, "41 layers")
        (root/"summary.json").write_text(json.dumps(dict(inputs=inputs,layers=stats),indent=2))


if __name__=="__main__":
    main()
