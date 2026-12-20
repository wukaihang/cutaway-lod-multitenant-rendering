"""Small CPU checks independent of the USGS files and GPU."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from src.e3 import build_lod
from src.e3.gdb import sample
from src.e3.prepare import grid_mesh, synthetic
from src.e3.solver import choose, exhaustive
from src.e3.trajectories import generate


class Validation(unittest.TestCase):
    def test_solver(self):
        self.assertEqual(exhaustive(), 129720)
        self.assertEqual(choose([], 0), (0., [], 0))
        self.assertIsNone(choose([[(1, 2)]], 1))
        self.assertEqual(choose([[(2, 1), (0, 1), (0, 1)], [(2, 3)]], 4), (2, [1, 0], 4))

    def test_holes(self):
        z = np.array([[0, 1, np.nan], [0, 0, 1.]])
        tr = [0, 250, 0, 0, 0, -250]
        xyz, faces, _, index = grid_mesh(z, tr)
        self.assertEqual((len(xyz), len(faces), index[1,2]), (4, 2, -1))
        values = sample(z, tr, np.array([[312.5, -187.5], [500., -250.]]))
        np.testing.assert_allclose(values, [.5, np.nan])

    def test_simplifier(self):
        z = np.arange(121).reshape(11,11).astype(float)
        z[5, 5] = np.nan
        xyz, faces, _, _ = grid_mesh(z, [0,250,0,0,0,-250])
        with tempfile.TemporaryDirectory() as tmp, patch.object(build_lod, "OUT", Path(tmp)):
            lib = build_lod.native()
            for b33 in (False, True):
                levels, locked, _ = build_lod.simplify_block(
                    lib, xyz, faces, [12], np.array([xyz[[13,26]]]), b33)
                self.assertGreater(locked, 40)
                self.assertGreater(len(levels), 0)
                for reduced, error in levels:
                    self.assertIn(12, reduced)
                    self.assertLess(error, 1e-10)

    def test_seams(self):
        with tempfile.TemporaryDirectory() as tmp:
            cases = synthetic(Path(tmp), np.zeros((257,257)))["cases"]
            self.assertEqual(len(cases), 9)
            self.assertTrue(all(c["max_error_m"] == 0 for c in cases))

    def test_trajectory(self):
        samples = np.zeros((10,2,3))
        trace = generate(3001, samples)
        self.assertEqual(trace["matrices"].shape, (900,4,4))
        np.testing.assert_array_equal(trace["matrices"], generate(3001, samples)["matrices"])
        self.assertAlmostEqual(trace["distance"][600], 48000)
