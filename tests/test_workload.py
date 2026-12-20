import unittest
from types import SimpleNamespace
from src.workload import QUALITY, cost_key, coverage, render_task, trace
from scripts.campaign import GROUPS, cases, commands


class RequestTests(unittest.TestCase):
    def test_six(self):
        args = SimpleNamespace(scene="six", sessions=6, rate=120, seconds=10, seed=3101, mode="FLAT")
        rows = trace(args)
        self.assertEqual(len(coverage(rows)),6)
        self.assertEqual(set(coverage(rows).values()),{200})
        self.assertEqual([r["divisor"] for r in rows[:6]],[4,2,2,4,2,8])
        self.assertEqual(len({cost_key(r) for r in rows}),6)
        self.assertEqual({r["scene"] for r in rows},{"D1","full","D2","D3"})
        for r in rows:
            self.assertEqual(r["divisor"],QUALITY[r["quality"]])
            self.assertEqual(r["frame"]//300, [0,2,1,0,2,0][r["sid"]])
        args.policy = "mct"
        args.devices = [3]
        self.assertEqual(trace(args),rows)
        with self.assertRaises(ValueError):
            render_task("D1",3101,900,"B32",2)

    def test_campaign(self):
        counts = [{1},{2,4},{2,4},{1,2,3,4},{2,4},{4},{4},{2,4}]
        for group, expected in zip(GROUPS,counts,strict=True):
            self.assertEqual({c[0] for c in cases(group,"FLAT")},expected)
            args = SimpleNamespace(group=group,mode="FLAT",seed=3301,rate=120,seconds=10,
                                   devices=["3","2","1","0"],published=True,phase="isolated")
            jobs = list(commands(args))
            self.assertEqual(len(jobs),len({tuple(j) for j in jobs}))
            self.assertTrue(all("--require-quality" in j for j in jobs))

    def test_hotspot_and_rates(self):
        opts = SimpleNamespace(scene="hotspot",sessions=12,rate=120,seconds=10,seed=3101)
        rows = trace(opts)
        self.assertEqual([sum(r["scene"]=="full" for r in rows[i:i+400])
                          for i in range(0,1200,400)], [100,300,100])
        opts.group, opts.mode, opts.devices = "E4-4","FLAT",["0","1","2","3"]
        opts.published, opts.rates = False,[100,190,275,350]
        self.assertEqual([int(cmd[cmd.index("--rate")+1]) for cmd in commands(opts)],
                         [100,100,190,190,275,275,350,350])
