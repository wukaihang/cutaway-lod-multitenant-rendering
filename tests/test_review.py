"""Small CPU-only checks for chapter 3's spatial and post-hoc experiments."""
import unittest
import numpy as np
from src.e3 import relief, review, review_detail, spatial
from src.e3.review_data import PLAN


class ReviewTests(unittest.TestCase):
    def test_sampling_plan(self):
        self.assertFalse(set(relief.SEEDS) & set(PLAN["seeds"]))
        frames = np.arange(PLAN["frame_start"],900,PLAN["frame_stride"])
        np.testing.assert_array_equal(np.bincount(frames//300),[30,30,30])
        online = np.arange(0,129,8)
        evaluation = np.arange(PLAN["surface_phase"],128,PLAN["surface_stride"])
        self.assertFalse(set(online) & set(evaluation))
        self.assertEqual(relief.chosen(list(range(10))),[0,4,9])

    def test_in_window_on_boundary(self):
        offsets = np.array([[32000,-32000],[0,32000.001],[-32000.1,0],[0,0]])
        np.testing.assert_array_equal(spatial.in_window(offsets),[True,False,False,True])

    def test_layer_masks(self):
        shape = (review.H,review.W,4)
        buf = np.zeros(shape,dtype=np.float32)
        buf[review.H//2,review.W//2] = [3,.5,0,0]
        pts = np.array([[0,0,0,3],[0,0,0,1],[0,0,.5,3],[0,0,-.1,3],[2,0,0,3]])
        ok = review.visible_cpu(buf,pts,np.eye(4),np.array([0.,0.,1.,0.]))
        np.testing.assert_array_equal(ok,[True,False,False,False,False])
        self.assertIn("frag.x!=layer",review.SHADER)
        self.assertIn("flags[i]=probe(points[i])",review.SHADER)

    def test_layer_counts_and_empty_groups(self):
        rows = review_detail.layer_stats(np.array([1,1,3]),np.array([0,2,2,1]),
                                        np.array([3.,2.,1.,2.]))
        self.assertEqual([r["n"] for r in rows],[2,0,2,0])
        self.assertEqual([r["unique"] for r in rows],[2,0,1,0])
        self.assertIsNone(rows[1]["p95_m"])
        self.assertAlmostEqual(rows[0]["p95_m"],2.95)

    def test_floor_preserves_pair_weight_and_original_table(self):
        meta = np.zeros((3,10))
        meta[:,6:] = [[0,0,0,0],[0,2,0,2],[2,3,2,2]]
        pts = np.array([[0.,0.,0.],[2.,0.,0.],[-2.,0.,0.]])
        pairs = pts[[[0,0],[0,1]]]
        table = np.ones((3,5,4))
        args = meta,table,pts,pairs
        _,scaled,_,_ = review.floored(args,np.eye(4),np.array([0.,0.,0.,1.]),4)
        np.testing.assert_array_equal(table,1)
        np.testing.assert_array_equal(scaled[:,:,:2],1)
        np.testing.assert_array_equal(scaled[:,0,2],[.25,.5,.25])
        np.testing.assert_array_equal(scaled[:,0,3],[0,.5,0])

    def test_paired_error_uses_signed_endpoints_and_correct_lod(self):
        block = np.array([[0,1],[1,1]])
        error = np.array([[[0.,1.],[0.,-2.]],[[0.,4.],[0.,3.]]])
        picks = np.array([[1,1],[0,1]],dtype=np.int8)
        values = spatial.paired_error(block,error,picks,np.array([0,1,0]),np.array([0,0,1]))
        np.testing.assert_array_equal(values,[3,2,1])
        with self.assertRaises(ValueError):
            spatial.paired_error(block,error,np.array([[-1,1]]),0,np.array([0]))

    def test_display_stretch_does_not_change_map_scale(self):
        p = relief.projection(24,26,32000,1.)
        q = relief.projection(24,26,32000,relief.VE)
        np.testing.assert_allclose(q[:,:2],p[:,:2])
        np.testing.assert_allclose(q[:,2],p[:,2]*relief.VE)


if __name__=="__main__":
    unittest.main()
