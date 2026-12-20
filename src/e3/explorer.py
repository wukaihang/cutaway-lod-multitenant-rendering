"""Compile a self-contained, CPU-only section viewer for the three D1 windows."""
import base64
import csv
import json
from pathlib import Path
import numpy as np
from .gdb import OUT, sample
from .prepare import ORIGIN, require
from .relief import LAYERS, centers, chosen, names, raster
from .review_data import TABLES
from .spatial import FRAME, METHODS, in_window, observations, paired_error, tables


def encode(z):
    """Decimetres above -2000 m for display only. Keep the missing-value sentinel separate."""
    dm = np.rint((z+2000)*10)
    valid = np.isfinite(dm)
    require(np.max(abs(dm[valid]))<=32767,"Height range")
    return base64.b64encode(np.where(valid,dm,-32768).astype("<i2").tobytes()).decode("ascii")


def build():
    rows = chosen(centers())
    grid = np.arange(-32000,32001,250)
    xy = np.stack(np.meshgrid(grid,grid[::-1]),axis=-1).reshape(-1,2)
    with np.load(OUT/"ref/eval.npz") as f:
        points = f["xyz"][:,:,:2].mean(1)
    errors = dict(tables())
    panels = []
    with (TABLES/"sections.csv").open() as f:
        sections = list(csv.DictReader(f))
    for row in rows:
        seed = row["seed"]
        target,mask,picks = observations(seed,len(points))
        idx = np.flatnonzero(in_window(points-target)&mask[FRAME].astype(bool))
        coords = (points[idx]-target)/1000
        err = [paired_error(*errors[m],picks[m],FRAME,idx) for m in METHODS]
        dots = np.column_stack((coords,*err)).round(7)
        heights = []
        check = [r for r in sections if int(r["seed"])==seed][::2]
        for layer,label in zip(names("D1"),LAYERS,strict=True):
            z,tr = raster("D1",layer)
            h = sample(z,tr,xy+target+ORIGIN).reshape(257,257)
            ref = np.array([float(r[label]) if r[label] else np.nan for r in check])
            np.testing.assert_allclose(h[128],ref,atol=1e-8,rtol=0,equal_nan=True)
            heights.append(encode(h))
        panels.append(dict(seed=seed,relief=round(row["relief_m"]),z=heights,dots=dots.tolist(),
                           p95=[round(float(np.percentile(v,95)),4) if len(v) else None for v in err]))
    template = Path(__file__).with_name("explorer.html").read_text()
    dest = TABLES.parent/"剖面浏览.html"
    dest.write_text(template.replace("/*DATA*/null",json.dumps(panels,separators=(",",":"))))
    print(dest,dest.stat().st_size,"bytes")


if __name__=="__main__":
    build()
