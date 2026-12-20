"""Small geometric checks for CPU-only experiment diagnostics."""
import unittest
import numpy as np
from scripts.audit_section import block_ids, stations, STATIONS
from scripts.audit_selection import count_terms
from src.e3.prepare import ORIGIN


class SectionAuditTests(unittest.TestCase):
    def test_transects(self):
        planes=np.array([[.6,.8,0,-51.],[.6,.8,0,20.]])
        xy=stations(planes,np.array([31.,40.,1.]))
        np.testing.assert_allclose((xy*planes[:,None,:2]).sum(2)+planes[:,3:4],0,atol=1e-10)
        np.testing.assert_allclose(np.linalg.norm(np.diff(xy,axis=1),axis=2),125)
        self.assertEqual(len(STATIONS),512)

    def test_holes_are_not_observations(self):
        import io
        f=io.BytesIO()
        np.savez(f,index=np.array([[0,1,2],[3,4,-1]]),blocks=[[0,0,0,2]],
                 transform=[ORIGIN[0]-.5,1,0,ORIGIN[1]+.5,0,-1])
        f.seek(0)
        valid,ids,n=block_ids(f,np.array([[.5,-.5],[1.5,-.5],[2.,0.],[-1.,0.]]))
        self.assertEqual((list(valid),list(ids),n),([0],[0],1))

    def test_pair_must_strictly_exceed_surface_error(self):
        table=np.array([[[0,99,0,1],[0,9,1,1],[0,3,2,3],[0,0,0,2]]])
        self.assertEqual(count_terms(table),dict(valid=2,pair_dominant=1))
