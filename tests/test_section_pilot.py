"""Portable pilot checks with tiny hand-computable meshes."""
import unittest
import numpy as np

from scripts.section_pilot import analyze, min_cost


class SectionPilotTests(unittest.TestCase):
    def test_missing_levels_are_not_free(self):
        cost, level = min_cost(np.array([[100, 0, 40, 50]]), True)
        self.assertEqual((cost.item(), level.item()), (40, 2))
        with self.assertRaises(ValueError):
            min_cost(np.array([[100, 0]]), np.array([[False, True]]))

    def test_background_and_worst_station(self):
        # The second block is unsampled and must still cost 20 triangles.
        data = dict(scene="tiny", seeds=np.array([3101]), frames=np.array([600]),
                    planes=np.array([[[1., 0, 0, 0], [1., 0, 0, -1.5]]]),
                    bounds=np.array([[0, 0, 0, 1, 1, 1], [2, 0, 0, 3, 1, 1]]),
                    levels=np.array([[[1, 1], [1, 1]]]), count=np.array([[100, 40], [80, 20]]),
                    surface=np.array([[0., .4], [0., .1]]), frame=np.array([0, 0]),
                    block=np.array([0, 0]), height=np.array([[0., .05], [0., .2]]))
        result = analyze(data, 1, 1., [.1, .2])
        self.assertEqual(result["cut_ref_over_budget"][2], 1)
        strict, loose = result["diagnostics"]
        self.assertEqual(strict["oracle_triangles"], 120)
        self.assertEqual(loose["whole_triangles"], 120)
        self.assertEqual(loose["oracle_triangles"], 60)
        self.assertEqual(loose["median_gap_pct"], 50)
        data["surface"][0, 1] = .09
        self.assertEqual(analyze(data, 1, 1., [.1])["diagnostics"][0]["whole_failed_blocks"], 1)
