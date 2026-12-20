"""CPU checks for moving vertical sections."""
import unittest

import numpy as np

from scripts.section_replay import cost


class SectionTests(unittest.TestCase):
    def test_cost(self):
        count = np.array([[8, 2], [12, 4], [100, 0]])
        self.assertEqual(cost(count, np.array([1, 0, -1])), (14, 20))
        with self.assertRaises(ValueError):
            cost(count, np.array([1, 0, 1]))

    def example(self):
        from src.e3.section import SectionIndex
        return SectionIndex(
            count=np.array([[100, 30, 10], [50, 20, 0]]),
            surface=np.array([[0, .4, 1.5], [0, .2, np.inf]]),
            bounds=np.array([[0, 0, 0, 2, 1, 1], [1, 1, 0, 2, 2, 1]]),
            owner=np.array([0, 0, 1]),
            boxes=np.array([[0, 0, 1, 1], [1, 0, 2, 1], [1, 1, 2, 2]]),
            error=np.array([[0, .05, 0], [0, .4, 1.5], [0, .2, np.inf]]))

    def test_subregions_and_background(self):
        index = self.example()
        active = np.array([True, True])
        local = index.selector(1., .1)
        whole = index.whole().selector(1., .1)
        plane = [1, 0, 0, -.5]
        np.testing.assert_array_equal(local.full(plane, active), [1, 1])
        np.testing.assert_array_equal(whole.full(plane, active), [0, 1])
        np.testing.assert_array_equal(local.full([1, 0, 0, -1], active), [0, 0])
        np.testing.assert_array_equal(local.full([1, 0, 0, -3], [True, False]), [1, -1])
        with self.assertRaises(ValueError):
            local.full([1, 0, .001, 0], active)
        with self.assertRaises(ValueError):
            index.selector(np.nan, .1)

    def test_sweep_forward_backward_jump_rotate_and_mask(self):
        selector = self.example().selector(2., .1)
        sweep = selector.sweep()
        offsets = [-1, 0, 1, 1.5, 2, 2.01, 2, 1.5, 1, 0, -1, 3]
        for normal in ((1, 0), (0, 1), (-1, 1), (.6, -.8)):
            for i, t in enumerate(offsets):
                plane = [*normal, 0, -t]
                for active in ([i % 2, False], [True, True]):
                    np.testing.assert_array_equal(sweep.step(plane, active), selector.full(plane, active))
        self.assertEqual(sweep.rebuilds, 4)

    def test_overlapping_constraints_and_no_bad_tiles(self):
        for tolerance in (0., .1, 2.):
            selector = self.example().selector(2., tolerance)
            sweep = selector.sweep()
            for t in (0., 1., 1.2, 1., .7, 1., 4.):
                p = [1., 0., 0., -t]
                levels = sweep.step(p, [True, True])
                np.testing.assert_array_equal(levels, selector.full(p, [True, True]))
                levels[:] = -1  # callers may reuse the output buffer

    def test_replay_does_not_read_station_answers_to_choose_levels(self):
        from scripts.section_replay import replay
        index = self.example()
        data = dict(scene="example", seeds=np.array([3101]), frames=np.array([600, 602]),
                    planes=np.array([[[1.,0,0,-.5], [1.,0,0,-1.2], [1.,0,0,-.5]]]),
                    levels=np.array([[[1,1], [1,1], [1,1]]]), frame=np.array([0,1]),
                    block=np.array([0,0]), height=np.array([[0,.01,1],[0,.3,1]]),
                    count=index.count, surface=index.surface, bounds=index.bounds)
        for expected in [1, 0]:
            report = replay(data, index, 1., .1, budgets=True)
            row = report["traces"][0]
            reverse = row["fixed_budget"]["subregions"]
            self.assertEqual(reverse["4"]["infeasible_frames"], [600, 602])
            self.assertIsNone(reverse["4"]["p95_m"])
            self.assertEqual(reverse["2"]["stations"], 2)
            self.assertEqual(reverse["2"]["over_stations"], expected)
            self.assertEqual(row["incremental"]["triangles"], 250)
            self.assertEqual(row["incremental"]["over_stations"], expected)
            self.assertEqual(row["whole"]["triangles"], 390)
            self.assertEqual(row["incremental"]["switches"], 4)
            self.assertEqual(row["incremental"]["over_budget"]["4"], 3)
            self.assertEqual(row["verified_frames"], 3)
            data["height"][:,1] = 0
        data["seeds"][0] = 3301
        with self.assertRaises(ValueError):
            replay(data, index, 1., .1)

    def test_reverse_budget_and_infeasible_background(self):
        index = self.example()
        active = np.ones(2, bool)
        p = [1,0,0,-.5]
        self.assertIsNone(index.budgeted(p, active, 1., 4))
        eps, levels, total = index.budgeted(p, active, 1., 2)
        self.assertEqual((eps, total), (.05, 50))
        np.testing.assert_array_equal(levels, [1, 1])
        eps, levels, total = index.budgeted(p, active, 2., 4)
        self.assertEqual((eps, total), (0., 30))
        np.testing.assert_array_equal(levels, [2, 1])
        eps, levels, total = index.budgeted([1,0,0,-1.5], active, 2., 4)
        self.assertEqual((eps, total), (1.5, 30))
        np.testing.assert_array_equal(levels, [2, 1])
