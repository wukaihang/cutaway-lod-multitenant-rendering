"""Offline rental checks. No NVIDIA driver, production locks or server required."""
import argparse
import json
import multiprocessing as mp
import os
from pathlib import Path
import tempfile
from threading import Thread
import time
import unittest
from unittest.mock import patch

from scripts import rental
from src import e4
from src.e3 import device


def cards():
    return [dict(index=str(i), uuid=f"GPU-{i}", name="RTX 4090", driver_version="1",
                 **{"pci.bus_id":f"00000000:0{i}:00.0","memory.total":"24564"})
            for i in [3,0,2,1]]


class RentalTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(patch.object(device, "RUN", "test"))
        self.enterContext(patch.object(device, "BASE", self.root))
        self.enterContext(patch.object(device, "INVENTORY", self.root/"devices.json"))
        self.enterContext(patch.dict(os.environ, {"CUTAWAY_GPU":"GPU-2"}))
        device.INVENTORY.write_text(json.dumps({"devices":cards()}))

    def test_inventory_and_binding(self):
        self.assertEqual(device.selected(), cards()[2])
        with self.assertRaises(RuntimeError):
            device.verified()
        (self.root/"probe.json").write_text(json.dumps({"devices":cards()}))
        self.assertEqual(device.verified()["index"], "2")
        with patch.object(device, "query", return_value=[dict(cards()[2],uuid="GPU-x")]):
            with self.assertRaises(RuntimeError):
                device.snapshot()
        with patch.dict(os.environ, {"CUTAWAY_GPU":"99"}):
            with self.assertRaises(ValueError):
                device.selected()
        with self.assertRaises(ValueError):
            device.validate(cards()+[cards()[0]])
        with patch.object(device,"RUN",None):
            with self.assertRaises(RuntimeError):
                device.roster()

    def test_occupancy_and_pid_column(self):
        with patch.object(device,"command",return_value="2 12 G 4 0 Xorg\n2 812 G 11 0 python"):
            self.assertEqual(device.workloads(), {812})
        text = "| 2 N/A N/A 812 G python 12MiB |"
        self.assertTrue(device.has_pid(text,812))
        self.assertFalse(device.has_pid(text,12))
        self.assertFalse(device.has_pid(text,812,"3"))
        with patch.object(device,"command",return_value=""):
            with self.assertRaises(RuntimeError):
                device.workloads()

    def test_device_subsets(self):
        self.assertEqual(rental.parse_indices("3,1,0"),["3","1","0"])
        for bad in ["","1,1","0,-1","a","01","1,"]:
            with self.assertRaises(argparse.ArgumentTypeError):
                rental.parse_indices(bad)

    def test_real_pipe_replay(self):
        def answer(pipe):
            with pipe:
                while (task := pipe.recv()) is not None:
                    now = time.monotonic_ns()
                    pipe.send(dict(id=task[0], begin_ns=now, gpu_done_ns=now))

        for n in range(1,5):
            for policy in ["round_robin","mct","least_work","shortest_queue","cache_mct"]:
                args=argparse.Namespace(rate=1500,seconds=.02,seed=3301,sessions=4,scene="mixed",
                                        devices=[c["index"] for c in cards()[:n]],
                                        policy=policy,deadline_ms=1000)
                rows=e4.trace(args)
                info={d:dict(resident=["D1","full"],load_ns={"D1":10,"full":100},calibration={k:dict(median_ms=1.) for k in ("D1","full")})
                      for d in args.devices}
                pairs={d:mp.Pipe() for d in args.devices}
                threads=[Thread(target=answer,args=(b,),daemon=True) for a,b in pairs.values()]
                for thread in threads:
                    thread.start()
                try:
                    e4.replay(rows,{d:p[0] for d,p in pairs.items()},info,args)
                finally:
                    for a,b in pairs.values():
                        a.send(None)
                        a.close()
                    for thread in threads:
                        thread.join(1)
                self.assertEqual(len(rows),30)
                self.assertTrue(all(r["status"]=="on_time" for r in rows))
                self.assertEqual({r["scene"] for r in rows},{"D1","full"})
                if policy=="round_robin":
                    self.assertEqual({r["device"] for r in rows},set(args.devices))

    def test_batch_resume(self):
        from src.e3 import batch
        folder = self.root/"trial"
        folder.mkdir()
        (folder/"batch").write_text("first")
        hashes = {"source":"abc"}
        (self.root/"first.json").write_text(json.dumps({"sources":hashes}))
        card = device.selected()
        (folder/"run.json").write_text(json.dumps(dict(gpu=card,frames=900,scene="D1",mode="FLAT")))
        with patch.object(batch,"RESULTS",self.root):
            self.assertFalse(batch.completed(folder,card,hashes))
            for f in ("frames.csv","gpu.txt","levels.npy","visible.npy"):
                (folder/f).touch()
            self.assertTrue(batch.completed(folder,card,hashes))
            with self.assertRaises(RuntimeError):
                batch.completed(folder, cards()[0], hashes)
            with self.assertRaises(RuntimeError):
                batch.completed(folder, card, {})

    def test_scaling_plan_and_resume(self):
        from scripts import scale
        options = e4.parse(["run","--scene","mixed","--devices","3,2,1,0"])
        plans = [e4.plan(args,e4.trace(args)) for args in scale.jobs(options)]
        self.assertEqual(len(plans),8)
        self.assertEqual(len({p["trace_sha256"] for p in plans}),1)
        options.seed += 1
        self.assertNotEqual(e4.plan(options,e4.trace(options))["trace_sha256"],plans[0]["trace_sha256"])
        plan = plans[-1]
        inventory = {c["index"]:c for c in cards()}
        with patch.object(e4, "sources", return_value={"test":"x"}):
            self.assertFalse(scale.completed(self.root,plan,inventory))
            saved = dict(plan, devices=[inventory[d] for d in options.devices], sources=e4.sources())
            (self.root/"plan.json").write_text(json.dumps(saved))
            requests = self.root/"requests.jsonl"
            requests.write_text("test")
            (self.root/"summary.json").write_text(json.dumps(dict(
                counts={"late":plan["count"]},requests_sha256=e4.digest(requests))))
            self.assertTrue(scale.completed(self.root,plan,inventory))
            requests.write_text("modified")
            with self.assertRaises(RuntimeError):
                scale.completed(self.root,plan,inventory)
