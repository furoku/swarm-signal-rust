import tempfile
import unittest
from pathlib import Path
from experiment_harness import ExperimentHarness, available_fixtures

PLAN=dict(fixtures=["linear","empty","fail","stall"],seeds=[0],lanes=3,total_ops=64,
          timeout_seconds=2,max_parallel=3,output_cap=128)

class HarnessTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=Path(self.tmp.name)/"harness.db"
        self.h=ExperimentHarness(self.path,PLAN)
    def tearDown(self):
        self.h.close()
        self.tmp.cleanup()
    def test_matrix_and_reopen(self):
        self.assertEqual(self.h.status()["planned_trials"],12)
        for mode in ("single","independent","shared"):
            r=self.h.run(mode,"linear",0)
            self.assertTrue(r["success"])
            self.assertEqual(r["fixture_sha256"],available_fixtures()["linear"]["sha256"])
            self.assertLessEqual(r["ops_allocated"],64)
            self.assertTrue(all(x["reaped"] and x["returncode"]==0 for x in r["processes"]))
            self.assertEqual(r,self.h.run(mode,"linear",0))
            if mode=="shared":
                self.assertGreaterEqual(len(r["messages"]),1)
                self.assertTrue(all(x["passed_digest"]==x["received_digest"] for x in r["messages"]))
            else:self.assertEqual(r["messages"],[])
        self.h.close()
        self.h=ExperimentHarness(self.path)
        self.assertEqual(self.h.status()["completed_trials"],3)
        self.assertEqual(self.h.result("single","linear",0)["outcome"],"solved")
        self.assertEqual(self.h.export_report()["scope"],"local_subprocess_only")
    def test_empty_failure_timeout(self):
        empty=self.h.run("single","empty",0)
        self.assertEqual(empty["outcome"],"no-solution")
        fail=self.h.run("independent","fail",0)
        self.assertEqual(fail["outcome"],"worker-failure")
        self.assertTrue(any(x["stderr_truncated"] for x in fail["processes"]))
        self.assertTrue(all(x["reaped"] for x in fail["processes"]))
        stall=self.h.run("independent","stall",0)
        self.assertEqual(stall["outcome"],"timeout")
        self.assertTrue(all(x["reaped"] and x["stop_requested"] for x in stall["processes"]))
    def test_invalid_and_detach(self):
        for args in [("single","unknown",0),("single","linear",1),("unknown","linear",0)]:
            with self.assertRaises(ValueError):self.h.run(*args)
        with self.assertRaises(ValueError):ExperimentHarness(self.path,dict(PLAN,total_ops=65))
        p=self.h.status();p["plan"]["seeds"].clear()
        self.assertEqual(self.h.status()["plan"]["seeds"],[0])

    def test_paired_censored_and_budget(self):
        for mode in ("single","independent"):
            self.h.run(mode,"empty",0)
        self.assertEqual(self.h.compare()["paired"],[])
        self.h.run("shared","empty",0)
        paired=self.h.compare()["paired"]
        self.assertEqual(len(paired),1)
        self.assertIsNone(paired[0]["speedup"])
        self.assertEqual(self.h.compare()["modes"]["shared"]["censored"],1)
        with ExperimentHarness(Path(self.tmp.name)/"small.db",dict(PLAN,total_ops=4,fixtures=["empty"],seeds=[0,1])) as small:
            for seed in [0,1]:
                for mode in ("single","independent","shared"):
                    r=small.run(mode,"empty",seed)
                    self.assertEqual(r["outcome"],"budget-exhausted")
                    self.assertLessEqual(r["ops_allocated"],4)
                    self.assertEqual(r["ops_used"],4)
            self.assertEqual(len(small.compare()["paired"]),2)

    def test_repeated_trial_integrity(self):
        from concurrent.futures import ThreadPoolExecutor
        def execute():
            with ExperimentHarness(self.path) as h:
                return h.run("independent","linear",0)
        with ThreadPoolExecutor(max_workers=2) as pool:
            a,b=list(pool.map(lambda _:execute(),[0,1]))
        self.assertEqual(a,b)
        self.assertEqual(self.h.status()["completed_trials"],1)
        self.assertEqual(len(self.h.export_report()["audit"]),1)
