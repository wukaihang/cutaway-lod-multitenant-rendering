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
