import tempfile
import subprocess
import sys
import time
import unittest
from pathlib import Path
from evidence_bus import EvidenceBus
from durable_signal import DurableLedger
from signal_demo import event

class EvidenceBusTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "signal.sqlite"
        self.bus = EvidenceBus(self.path, budget=100)
    def tearDown(self):
        self.bus.close()
        self.tmp.cleanup()
    def test_hypothesis_independence(self):
        self.bus.publish("a",1,"topic","alpha beta","proof")
        with self.assertRaises(ValueError):
            self.bus.search("b","topic")
        self.assertTrue(self.bus.hypothesis("b",1,"first idea"))
        self.assertFalse(self.bus.hypothesis("b",1,"first idea"))
        with self.assertRaises(ValueError):
            self.bus.hypothesis("b",2,"changed idea")
        self.bus.publish("b",2,"topic","alpha beta","own proof")
        self.assertEqual([x["event"]["worker"] for x in self.bus.search("b","topic")],["a"])
    def test_rank_and_topic(self):
        self.bus.hypothesis("r",1,"independent")
        self.bus.publish("a",1,"t","STRASSE alpha","proof")
        self.bus.publish("b",1,"t","alpha","proof")
        self.bus.publish("c",1,"t","Straße alpha","proof")
        self.bus.publish("d",1,"other","Straße alpha","proof")
        self.bus.publish("e",1,"t","unmatched","proof")
        self.assertEqual([x["event"]["worker"] for x in self.bus.search("r","t","straße alpha ALPHA")],["c","a","b"])
        self.assertEqual(len(self.bus.search("r","t",limit=1)),1)
    def test_pages_restart_and_legacy(self):
        self.bus.publish("a",1,"t","one","proof",parents=["root:1"],units=5)
        with DurableLedger(self.path) as old:
            old.append(event("w","progress",1))
        self.bus.publish("a",2,"else","two","proof")
        self.bus.publish("a",3,"t","three","proof")
        page=self.bus.poll("t",limit=1)
        self.assertEqual(page["events"][0]["event"]["parents"],["root:1"])
        self.bus.close()
        self.bus=EvidenceBus(self.path)
        self.assertEqual(self.bus.poll("t",page["next_cursor"])["events"][0]["event"]["sequence"],3)
        self.assertEqual([x["event"]["kind"] for x in self.bus.observe()["events"]].count("progress"),1)
        self.assertEqual(self.bus.status()["units"],5)
    def test_independent_process_writes_and_scale(self):
        start=time.monotonic()
        code="""from evidence_bus import EvidenceBus
import sys
with EvidenceBus(sys.argv[1]) as b:
    w=sys.argv[2]
    b.hypothesis(w,1,"independent")
    for n in range(2,252):
        b.publish(w,n,"t" if n%2==0 else "other","alpha proof","evidence")
"""
        workers=[subprocess.Popen([sys.executable,"-B","-c",code,str(self.path),f"w{i}"]) for i in range(4)]
        for worker in workers:
            self.assertEqual(worker.wait(timeout=15),0)
        self.assertEqual(len(self.bus.observe(limit=2000)["events"]),1004)
        self.assertEqual(len(self.bus.search("w0","t","alpha",limit=50)),50)
        cursor=0
        rows=[]
        while True:
            page=self.bus.poll("t",cursor,limit=23)
            cursor=page["next_cursor"]
            if not page["events"]:
                break
            rows.extend(page["events"])
        self.assertEqual(len(rows),500)
        self.assertEqual([x["cursor"] for x in rows],sorted(set(x["cursor"] for x in rows)))
        self.assertLess(time.monotonic()-start,10)

    def test_atomic_invalid(self):
        before=self.bus.snapshot()
        for args in [("", "s","e"),("a"*101,"s","e"),("t"," ","e"),("t","s",""),("t","s",[])]:
            with self.assertRaises(ValueError):
                self.bus.publish("a",1,*args)
        for kwargs in [{"units":-1},{"parents":[""]},{"parents":"x"},{"parents":["a"]*17}]:
            with self.assertRaises(ValueError):
                self.bus.publish("a",1,"t","s","e",**kwargs)
        with self.assertRaises(ValueError):
            self.bus.poll("t",limit=0)
        self.assertEqual(self.bus.snapshot(),before)
        self.assertTrue(self.bus.publish("a",1,"t","s","e"))
        self.assertFalse(self.bus.publish("a",1,"t","s","e"))
        with self.assertRaises(ValueError):
            self.bus.publish("a",1,"t","changed","e")
        self.assertEqual(len(self.bus.observe()["events"]),1)

if __name__=="__main__": unittest.main()
