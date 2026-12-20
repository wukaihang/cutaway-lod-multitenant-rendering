"""CPU checks for native and reference objectives and the replay design."""
import tempfile
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

import numpy as np
from src.e3 import metrics, replay
from src.e3.batch import plan, matrix
from src.e3.statistics import stats, STEPS
from src.e3.validate import exhaustive


class FormalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.folder=Path(cls.tmp.name)
        for stem in ("select","quality"):
            subprocess.run(["g++","-std=c++17","-O3","-ffp-contract=off","-fPIC","-shared",
                str(Path(replay.__file__).with_name(stem+".cpp")),"-o",str(cls.folder/(stem+".so"))],check=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_native_selection(self):
        with patch.object(replay,"CACHE",self.folder):
            self.assertEqual(exhaustive(),129720)

    def test_weighted_surface_quantile(self):
        selected=np.array([[0,1],[0,1],[1,-1]],dtype=np.int8)
        ends=np.array([0,2,4,4,4,4,4,7,7,7,7])
        z=np.array([0.,0.,1.,3.,1.,2.,8.])
        sq=np.array([0.,10,0,0,0,0,69,0,0,0])
        repeated=np.array([0.,0.,1.,2.,8.]*2+[1.,3.])
        with patch.object(metrics,"CACHE",self.folder):
            out=metrics.surface(selected,ends,z,sq)
        self.assertAlmostEqual(out["surface_p95_m"],np.percentile(repeated,95))
        self.assertAlmostEqual(out["rms_m"],np.sqrt(np.mean(repeated**2)))
        self.assertEqual(out["vertex_observations"],len(repeated))

    def test_pairing(self):
        jobs=[]
        for g in ("core","budgets","ablation"):
            jobs.extend(plan("D1",g))
        for scene in ("D2","D3","full",*STEPS):
            jobs.extend(plan(scene,scene))
        self.assertEqual(len(jobs),770)
        self.assertEqual(set(jobs),set(matrix()))
        self.assertEqual(len(matrix(["core"])),60)
        for divisor in (2,4,8):
            for method in ("B32","B33","FLAT","FCH_CAFE","FCH_SSE"):
                self.assertIn(("D1",3301,method,divisor),jobs)
        self.assertEqual(len(set(jobs)),770)
        self.assertEqual(sum(m=="REF" for _,_,m,_ in jobs),100)

    def test_sign_test(self):
        self.assertEqual(stats([0]*10)["sign_p"],None)
        self.assertAlmostEqual(stats([-1]*10)["sign_p"],2/1024)
        self.assertEqual(stats([-1]*6+[0]*4)["effective"],6)
        with self.assertRaises(ValueError):
            stats([1,np.nan])
