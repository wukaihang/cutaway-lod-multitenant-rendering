from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import hashlib
import json
import numpy as np
from scripts import campaign, handoff
from src import e4
from src.e3.batch import matrix
from src.workload import cost_key


class JointTests(unittest.TestCase):
    def test_coverage_by_single_card_jobs(self):
        trials = set(matrix(["core","budgets","D2","D3","full","joint"]))
        for group in campaign.GROUPS:
            args = SimpleNamespace(group=group,mode="FLAT",seed=3301,rate=120,seconds=10,
                                   devices=["0","1","2","3"],published=True,phase="isolated")
            for cmd in campaign.commands(args):
                opts = e4.parse(cmd[3:])
                for r in e4.trace(opts):
                    self.assertIn((r["scene"],r["seed"],r["mode"],r["divisor"]),trials)

    def test_decision_proof(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            trial = root/"formal/D1/3301/B32-4"
            trial.mkdir(parents=True)
            data = dict(scene="D1",seed=3301,mode="B32",divisor=4,frames=900,sha256="camera")
            (trial/"run.json").write_text(json.dumps(data))
            levels = np.zeros((900,2),dtype=np.int8)
            np.save(trial/"levels.npy",levels)
            row = e4.trace(e4.parse(["plan","--mode","B32"]))[0]
            ready = {"calibration":{cost_key(row):{"test_trajectory":"camera"}}}
            with patch.object(handoff,"BASE",root),patch.object(e4,"BASE",root):
                with self.assertRaises(ValueError):
                    e4.load_proofs([row],ready,True)
                handoff.publish_proofs(root,["D1"],{})
                proof = e4.load_proofs([row],ready,True)
                row.update(gpu_done_ns=1,lod_sha256=hashlib.sha256(levels[0]).hexdigest())
                self.assertEqual(e4.check_decisions([row],proof),1)
                row["lod_sha256"]="wrong"
                with self.assertRaises(ValueError):
                    e4.check_decisions([row],proof)

    def test_calibration(self):
        args=e4.parse(["calibrate","--scene","six"])
        self.assertEqual(args.seed,3001)
        self.assertEqual(set(e4.scenarios(args)),{"D1","D2","D3","full"})
        self.assertEqual(set(handoff.links(dict(external=["D2","D3"],profiles=["FLAT"],proofs=["x"]))),
                         {*handoff.LINKS,"packed/D2","packed/D3","quality","calibration"})
