"""No GPU, cloud access or saved runs are needed to verify the chapter boundary."""
import json
from pathlib import Path
import tempfile
import unittest
import numpy as np
from src.e3 import pilot
from unittest.mock import patch

from scripts import handoff
from src.e3 import environment, statistics, trajectories, review_data, batch


class ChapterTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_flat_calibration_uses_both_unweighted_errors(self):
        surface=object.__new__(pilot.Surface)
        surface.table=np.zeros((1,3,3))
        surface.table[0,:,2]=[0.,2.,3.]
        surface.e_pair=np.array([[0.,1.,5.]])
        self.assertEqual(pilot.METHODS["FLAT"],"fch")
        np.testing.assert_array_equal(surface.scores(None,None,"FLAT"),[[0.,2.,5.]])

    def test_isolation(self):
        for unsafe in ("..", "", "foo/bar", "/absolute"):
            with self.assertRaises(ValueError):
                environment.identifier(unsafe)
        with patch.multiple(environment, BASE=self.root, RUN="r1"), \
                patch.object(environment.subprocess,"check_output",return_value=b""), \
                patch.object(environment,"revision",return_value="first") as commit:
            environment.bind(3)
            environment.bind(3)
            with self.assertRaises(RuntimeError):
                environment.bind(4)
            commit.return_value="different"
            with self.assertRaises(RuntimeError):
                environment.bind(3)

    def test_new_seeds_and_paired_metrics(self):
        seeds = set(trajectories.SEEDS)
        self.assertTrue(seeds.isdisjoint([3001,*range(3101,3111),*range(3201,3211),*review_data.PLAN["seeds"]]))
        self.assertEqual(len(seeds),10)
        def read(scene,seed,method):
            self.assertIn(method,("B32","FLAT"))
            return dict(sha256=str(seed),observations=10,budget=24,infeasible=0,
                        p95_m=1 if method=="FLAT" else 2,low_m=1,high_m=1,
                        rms_m=.5,p95_ms=2,select_p95_ms=.1)
        with patch.multiple(statistics,read=read,TAB=self.root):
            result=statistics.primary()
        self.assertEqual(result["median_relative_reduction"],.5)
        self.assertEqual(result["delta_m"]["negative"],10)
        self.assertEqual(result["delta_ms"]["effective"],0)
        self.assertEqual(len(batch.matrix(["core"])),60)

    def test_handoff_round_trip_and_tampering(self):
        first=self.root/"source"
        second=self.root/"new"
        public=self.root/"interfaces"
        first.mkdir()
        second.mkdir()
        names=["Mi_10Trenton",*[f"layer_{i}" for i in range(40)]]
        for scene,n in (("D1",4),("full",41)):
            folder=first/"packed"/scene
            folder.mkdir(parents=True)
            (folder/"scene.json").write_text(json.dumps(dict(names=names[:n])))
            for layer in names[:4]:
                (folder/layer).mkdir()
                (folder/layer/"qem-levels.npy").write_bytes(b"test")
        for rel in handoff.inputs(first):
            path=first/rel
            path.parent.mkdir(parents=True,exist_ok=True)
            if not path.exists():
                path.write_bytes(b"test data")
        for filename in ("formal/session.log","packed/select.so","chapter3/tables/core_evidence.json"):
            (first/filename).parent.mkdir(parents=True,exist_ok=True)
            (first/filename).write_bytes(b"not input")
        with patch.multiple(handoff,BASE=first,REPORT=first/"chapter3",RUN="c3",INTERFACES=public), \
                patch.object(handoff,"bind"),patch.object(handoff,"revision",return_value="revision"):
            handoff.export()
            self.assertFalse((public/"c3/formal").exists())
            self.assertFalse((public/"c3/packed/select.so").exists())
            with patch.object(handoff,"BASE",second):
                handoff.attach("c3")
                handoff.attach("c3")
                self.assertEqual(handoff.check()["commit"],"revision")
                path=second/"packed/D1/Mi_10Trenton/vertices.npy"
                path.write_bytes(b"changed")
                with self.assertRaises(ValueError):
                    handoff.attach("c3")
                self.assertEqual((first/path.relative_to(second)).read_bytes(),b"test data")
