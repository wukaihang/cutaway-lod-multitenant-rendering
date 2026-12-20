"""Build a trajectory-independent section index from one packed QEM scene."""
import argparse
import json
from pathlib import Path
import tempfile

import numpy as np

from src.e3.build_lod import native
from src.e3.prepare import BLOCK, require
from src.e3.section import SectionIndex


def tiles(lib, vertices, faces, levels, bounds, cells):
    """Rasterize each level on the same half-cell grid, preserving REF holes."""
    origin = bounds[:2]
    size = np.rint((bounds[3:5] - origin)/250).astype(int)
    require(np.all((size > 0) & (size <= BLOCK)), "Unexpected block dimensions")
    width, height = 2*size + 1
    # Compact local indices also keep the native rasterizer inside this block.
    start, count = map(int, levels[0, :2])
    ids = np.unique(faces[start:start+count])
    require(len(ids) and ids[0] >= 0 and ids[-1] < len(vertices), "Bad REF indices")
    pos = vertices[ids].astype("f8")
    grid = np.rint((pos[:, :2]-origin)/250)
    require(np.isfinite(pos).all() and np.all(abs(pos[:, :2]-origin-grid*250) < .5)
            and np.all((grid >= 0) & (grid <= size)), "Unexpected packed grid")
    pos[:, :2] = 2*grid
    residual = np.full((len(levels), height, width), np.inf)
    for k, (start, count, *_) in enumerate(levels):
        if not count:
            continue
        chunk = faces[int(start):int(start+count)]
        local = np.searchsorted(ids, chunk).astype("i4")
        require(len(chunk) == count and local.max() < len(ids)
                and np.array_equal(ids[local], chunk), "Bad QEM triangle range")
        z = np.full((height, width), np.nan)
        require(lib.heights(pos, len(chunk), local, width, height, z) == 0, "Invalid QEM faces")
        if k == 0:
            ref = z
            valid = np.isfinite(ref)
        require(np.array_equal(np.isfinite(z), valid), "QEM coverage differs from REF")
        residual[k] = np.where(valid, abs(z-ref), -np.inf)

    # Tile edges are closed on both sides. A REF cell center implies valid area.
    step = 2*cells
    for y in range(0, height-1, step):
        for x in range(0, width-1, step):
            u, v = min(width-1, x+step), min(height-1, y+step)
            if not valid[y+1:v:2, x+1:u:2].any():
                continue
            box = np.tile(origin, 2) + 125*np.array([x, y, u, v])
            yield box, residual[:, y:v+1, x:u+1].max(axis=(1, 2))


def build(scene, output, cells):
    if not 1 <= cells <= BLOCK:
        raise ValueError(f"Expected 1..{BLOCK} cells per tile side")
    names = json.loads((scene/"scene.json").read_text())["names"]
    tables, bounds, owners, boxes, errors = [], [], [], [], []
    with tempfile.TemporaryDirectory() as tmp:
        lib = native(workdir=Path(tmp))
        for name in names:
            folder = scene/name
            vertices = np.load(folder/"vertices.npy", mmap_mode="r")
            faces = np.load(folder/"qem-faces.npy", mmap_mode="r")
            table = np.load(folder/"qem-levels.npy")
            meta = np.load(folder/"meta.npy")[:, :6]
            for i, (row, box) in enumerate(zip(table, meta, strict=True)):
                for rect, peak in tiles(lib, vertices, faces, row, box, cells):
                    owners.append(len(bounds)+i)
                    boxes.append(rect)
                    errors.append(peak)
            tables.append(table)
            bounds.extend(meta)
    table = np.vstack(tables)
    index = SectionIndex(table[:, :, 1].astype(int), table[:, :, 2], np.array(bounds),
                         np.array(owners), np.array(boxes), np.array(errors))
    with output.open("xb") as file:
        np.savez_compressed(file, scene=scene.name, names=names, layer_blocks=list(map(len, tables)),
                            cells=cells, **vars(index))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scene", type=Path, help="Archive packed/D1, D2 or D3 directory")
    parser.add_argument("output", type=Path)
    parser.add_argument("--cells", type=int, default=16)
    args = parser.parse_args()
    build(args.scene, args.output, args.cells)


if __name__ == "__main__":
    main()
