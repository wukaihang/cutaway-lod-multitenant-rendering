"""Audit D2/D3 from GDB. Exclude both basins' shared footprint before triangulation."""
import json
from collections import Counter

import numpy as np
import pyogrio
from pyogrio.raw import read
from rasterio.features import rasterize
from affine import Affine
import shapely as sh

from .gdb import PRW, OUT, check_files, layers
from .prepare import require, valid_cells


def main():
    report = {"inputs": check_files(PRW)}
    folder = OUT / "prw"
    folder.mkdir(exist_ok=True, parents=True)
    with layers(PRW) as (ds, read_grid):
        require(len(ds) == 40, "Unexpected number of PRW horizons")
        path = next(iter(ds.values())).decode().split('"')[1]
        info = pyogrio.read_info(path, layer="Fault_Points")
        names, = read(path, layer="Fault_Points", columns=["InformalFaultModelName"],
                      read_geometry=False)[-1]
        report["faults"] = {"fields": info["fields"].tolist(), "point_count": info["features"],
                            "geometry": info["geometry_type"], "by_name": dict(Counter(names))}
        meta, _, wkb, (labels,) = read(path, layer="FaultBlockFootprints", columns=["Label"])
        require("5070" in meta["crs"], "PRW CRS mismatch")
        shapes = sh.from_wkb(wkb)
        regions = {}
        for region, n in [("PowderRiver", 20), ("Williston", 2)]:
            parts = shapes[[label.startswith(region) for label in labels]]
            require(len(parts) == n and sh.is_valid(parts).all(), region)
            regions[region] = sh.union_all(parts)
        report["overlap_m2"] = sh.intersection(*regions.values()).area
        report["layers"] = {}
        totals = {key: Counter() for key in regions}
        for name, uri in sorted(ds.items()):
            z, tr = read_grid(uri)
            require(tr[1] > 0 and np.allclose([tr[2], tr[4], tr[5]], [0, 0, -tr[1]]), tr)
            # Cell centers inside both footprints have code 3 and are not used.
            code = sum(rasterize([(s, k)], out_shape=z.shape, transform=Affine.from_gdal(*tr),
                                 dtype="uint8") for k, s in enumerate(regions.values(), 1))
            valid = np.isfinite(z)
            record = {"transform": tr, "shape": z.shape, "shared_valid": int((valid & (code==3)).sum())}
            for k, region in enumerate(regions, 1):
                mask = valid & (code == k)
                nt = 2*int(valid_cells(mask).sum())
                record[region] = nt
                totals[region].update(layers=int(nt>0), triangles=nt)
            report["layers"][name] = record
            np.savez(folder/f"{name}.npz", height=z, region=code, transform=tr)
        report["totals"] = totals
        print(totals, report["overlap_m2"], len(report["faults"]["by_name"]))
        (folder/"summary.json").write_text(json.dumps(report, indent=2)+"\n")


if __name__ == "__main__":
    main()
