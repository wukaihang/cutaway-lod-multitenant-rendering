"""Exercise the actual packed mesh reader and C++ rasterizer without USGS data."""
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

from scripts.section_index import build
from src.e3.section import load_index


class PackedTests(unittest.TestCase):
    def test_packed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scene = root/"D1"
            layer = scene/"mesh"
            layer.mkdir(parents=True)
            (scene/"scene.json").write_text(json.dumps(dict(names=["mesh"])))
            # The west tile has a unit peak. Its coarse level removes that peak.
            xyz = np.array([[0,0,0],[500,0,0],[500,500,0],[0,500,0],[250,250,1],
                            [1000,0,0],[1000,500,0]], dtype="f4")
            faces = np.array([[0,1,4],[1,2,4],[2,3,4],[3,0,4],[1,5,6],[1,6,2],
                              [0,1,2],[0,2,3],[1,5,6],[1,6,2]], dtype="i4")
            table = np.array([[[0,6,0,0],[6,4,1,0],[0,0,np.inf,0]]])
            bounds = np.array([[0,0,0,1000,500,1]])
            for stem, data in [("vertices", xyz), ("qem-faces", faces),
                               ("qem-levels", table), ("meta", bounds)]:
                np.save(layer/(stem+".npy"), data)
            output = root/"index.npz"
            build(scene, output, 2)
            pilot = dict(scene="D1", count=table[:,:,1], surface=table[:,:,2], bounds=bounds)
            index = load_index(output, pilot)
            np.testing.assert_array_equal(index.error[:,1], [1., 0.])
            local = index.selector(1., .1)
            np.testing.assert_array_equal(local.full([1,0,0,-750], [True]), [1])
            np.testing.assert_array_equal(local.full([1,0,0,-500], [True]), [0])
            np.testing.assert_array_equal(index.whole().selector(1., .1).full(
                [1,0,0,-750], [True]), [0])
            with self.assertRaises(ValueError):
                load_index(output, dict(pilot, scene="D2"))
            with self.assertRaises(ValueError):
                load_index(output, dict(pilot, bounds=bounds + 1))
            table[0,1,1] = 2  # uncovered REF points
            np.save(layer/"qem-levels.npy", table)
            with self.assertRaisesRegex(ValueError, "coverage"):
                build(scene, root/"broken.npz", 2)

    def test_qem_hole_and_independent_transects(self):
        import ctypes as ct
        from src.e3.build_lod import native, simplify_block
        from src.e3.prepare import grid_mesh, ORIGIN
        from scripts.section_replay import replay
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            lib = native(workdir=root)
            f64 = np.ctypeslib.ndpointer(np.float64, flags="C_CONTIGUOUS")
            i32 = np.ctypeslib.ndpointer(np.int32, flags="C_CONTIGUOUS")
            lib.probe.argtypes = [f64, i32, ct.c_int, f64, ct.c_int, f64]
            y, x = np.indices((33, 33))
            z = np.where(x < 12, np.sin(.8*x)*np.cos(.9*y), 0.)
            z[13:19, 13:19] = np.nan
            tr = [ORIGIN[0]-125,250,0,ORIGIN[1]+8125,0,-250]
            xyz, ref, _, _ = grid_mesh(z, tr)
            xyz = xyz.astype("f4").astype("f8")
            levels, _, _ = simplify_block(lib, xyz, ref, [], np.empty((0,3)), False)
            meshes = [ref]+[mesh for mesh, _ in levels]
            counts = np.array([len(mesh) for mesh in meshes])
            peaks = np.array([0.] + [error for _, error in levels])
            table = np.column_stack((counts.cumsum()-counts, counts, peaks, np.zeros(len(peaks))))
            bounds = np.r_[xyz.min(axis=0), xyz.max(axis=0)][None, :]
            scene = root/"synthetic"
            layer = scene/"mesh"
            layer.mkdir(parents=True)
            (scene/"scene.json").write_text(json.dumps(dict(names=["mesh"])))
            for stem, data in [("vertices", xyz.astype("f4")), ("qem-faces", np.vstack(meshes)),
                               ("qem-levels", table[None]), ("meta", bounds)]:
                np.save(layer/(stem+".npy"), data)
            output = root/"index.npz"
            build(scene, output, 4)
            # Irrational offsets relative to the 125 m index lattice. The
            # transects avoid the hole, but construction must preserve it.
            xs = np.array([137.3, 755.9, 1812.7, 2650.2, 6301.7, 7111.1])
            ys = np.arange(31.3, 8000, 157.)
            points = np.column_stack((np.repeat(xs, len(ys)), np.tile(ys, len(xs)),
                                      np.zeros(len(xs)*len(ys))))
            heights = []
            for mesh in meshes:
                values = np.empty(len(points))
                self.assertEqual(lib.probe(xyz, mesh, len(mesh), points, len(points), values), 0)
                heights.append(values)
            planes = np.array([[1.,0,0,-x] for x in xs])
            pilot = dict(scene="synthetic", seeds=np.array([3101]), bounds=bounds,
                         surface=peaks[None], count=counts[None], frames=600+np.arange(len(xs)),
                         planes=planes[None], levels=np.zeros((1,len(xs),1), dtype="i1"),
                         height=np.array(heights).T, block=np.zeros(len(points), int),
                         frame=np.repeat(np.arange(len(xs)), len(ys)))
            index = load_index(output, pilot)
            report = replay(pilot, index, 2., .1)
            row = report["traces"][0]
            self.assertEqual(row["verified_frames"], len(xs))
            self.assertGreater(row["saved_pct"], 0)
            self.assertEqual(row["incremental"]["over_stations"], 0)
