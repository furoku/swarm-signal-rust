import copy
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from durable_signal import DurableLedger
from signal_demo import event
from replica_sync import Replica, export_page

def resign(page):
    data={k:v for k,v in page.items() if k!="sha256"}
    page["sha256"]=hashlib.sha256(json.dumps(data,sort_keys=True,separators=(",",":"),ensure_ascii=True,allow_nan=False).encode()).hexdigest()
    return page

class ReplicaTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=Path(self.tmp.name)
        self.ledger=DurableLedger(self.path/"ledger.db")
        for i in range(1,7):
            self.ledger.append(event("lane","progress",i))
        self.replica=Replica(self.path/"replica.db",["source","other"],stale_after=10)

    def tearDown(self):
        self.replica.close()
        self.ledger.close()
        self.tmp.cleanup()

    def test_gap_repair_and_heartbeat(self):
        r=self.replica
        self.assertEqual(r.status(now=0)["sources"]["source"]["status"],"unknown")
        p=export_page(self.ledger,"source",4,2)
        self.assertEqual(r.ingest(p,received_at=1),dict(accepted=False,ack=0,reason="gap"))
        self.assertEqual(r.status(now=1)["sources"]["source"]["status"],"gap")
        p1=export_page(self.ledger,"source",0,4)
        self.assertEqual(r.ingest(p1,received_at=2)["ack"],4)
        self.assertEqual(r.status(now=2)["sources"]["source"]["status"],"behind")
        self.assertEqual(r.ingest(p,received_at=3)["ack"],6)
        self.assertEqual(r.status(now=3)["sources"]["source"]["status"],"current")
        self.assertEqual(r.ingest(p1,received_at=20)["reason"],"duplicate")
        self.assertEqual(r.status(now=20)["sources"]["source"]["freshness"],"stale")
        hb=export_page(self.ledger,"source",6)
        self.assertEqual(r.ingest(hb,received_at=21)["ack"],6)
        self.assertEqual(r.status(now=21)["sources"]["source"]["freshness"],"fresh")
        self.assertEqual(len(r.read("source")["events"]),6)
        self.assertEqual(len(r.observe()["events"]),6)
        self.assertEqual(r.status(now=21)["sources"]["other"]["freshness"],"unknown")

    def test_tampered_invalid_overlap_atomic(self):
        r=self.replica
        p=export_page(self.ledger,"source",0,3)
        r.ingest(p,received_at=1)
        base=r.status(now=1)
        bad=copy.deepcopy(p); bad["events"][0]["event"]["worker"]="fake"
        malformed=copy.deepcopy(p); malformed["version"]=True; resign(malformed)
        overlap=export_page(self.ledger,"source",2,3)
        for page in [bad,malformed,overlap,export_page(self.ledger,"untrusted")]:
            with self.assertRaises(ValueError):r.ingest(page)
            self.assertEqual(r.status(now=1),base)
        with self.assertRaises(ValueError):export_page(self.ledger,"source",7)
        r.close(); self.replica=Replica(self.path/"replica.db")
        self.assertEqual(self.replica.status(now=1),base)
        with self.assertRaises(ValueError):Replica(self.path/"replica.db",["x"])
        with self.assertRaises(ValueError):Replica(self.path/"replica.db",stale_after=999)

    def test_two_process_duplicate(self):
        p=export_page(self.ledger,"source")
        wire=json.dumps(p)
        script="""import sys,json
from replica_sync import Replica
with Replica(sys.argv[1]) as r:
 print(json.dumps(r.ingest(json.loads(sys.argv[2]))))
"""
        ps=[subprocess.Popen([sys.executable,"-B","-c",script,str(self.path/"replica.db"),wire],cwd=Path(__file__).parent,stdout=subprocess.PIPE) for _ in range(2)]
        rows=[json.loads(p.communicate(timeout=10)[0]) for p in ps]
        self.assertEqual(sorted(x["reason"] for x in rows),["committed","duplicate"])
        self.assertEqual(len(self.replica.observe()["events"]),6)
        self.assertTrue(all(p.returncode==0 for p in ps))

    def test_global_order_and_detachment(self):
        a=export_page(self.ledger,"source",0,2)
        b=export_page(self.ledger,"other",0,2)
        self.replica.ingest(a)
        self.replica.ingest(b)
        rows=self.replica.observe(1,2)
        self.assertEqual([x["source_id"] for x in rows["events"]],["source","other"])
        rows["events"][0]["event"].clear()
        self.assertTrue(self.replica.observe(1,2)["events"][0]["event"])

    def test_failed_sql_commit_and_conflicting_future_identity(self):
        r=self.replica
        p=export_page(self.ledger,"source",0,3)
        with sqlite3.connect(self.path/"replica.db") as raw:
            raw.execute("CREATE TRIGGER reject_source BEFORE INSERT ON replica_receipts BEGIN SELECT RAISE(ABORT,'fixture'); END")
        with self.assertRaises(sqlite3.DatabaseError):
            r.ingest(p)
        self.assertEqual(r.status(now=0)["sources"]["source"]["ack"],0)
        self.assertFalse(r.observe()["events"])
        with sqlite3.connect(self.path/"replica.db") as raw:
            raw.execute("DROP TRIGGER reject_source")
        r.ingest(p,received_at=1)
        bad=export_page(self.ledger,"source",4,2)
        bad["events"][0]["event"]=p["events"][0]["event"]
        resign(bad)
        base=r.status(now=1)
        with self.assertRaises(ValueError):r.ingest(bad)
        self.assertEqual(base,r.status(now=1))

    def test_competition_source_and_large_page(self):
        from competition_run import CompetitionRun
        with CompetitionRun(self.path/"competition.db",dict(goal="test",lanes=["a"],verifiers=["v"],criteria=["ok"],budget=None)) as c:
            c.dispatch("a",1)
            p=export_page(c,"source")
            self.assertEqual(p["high_watermark"],1)
            self.assertEqual(p["events"][0]["event"]["worker"],"a")
        self.ledger.append(event("lane","progress",7,info="x"*3000000))
        self.ledger.append(event("lane","progress",8,info="y"*3000000))
        p=export_page(self.ledger,"source",6)
        self.assertEqual(p["high_watermark"],8)
        self.assertEqual(p["next_cursor"],7)
