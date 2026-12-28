import hashlib
from pathlib import Path
import tempfile
import unittest
import subprocess
import sys
import json
from correction_ledger import CorrectionLedger

SPEC=dict(workers=["a","b","c","d"],verifiers=["v"])
def sha(s):return hashlib.sha256(s.encode()).hexdigest()
OLD,NEW,PROOF=sha("old"),sha("new"),sha("proof")
class CorrectionTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/"c.db"
        self.r=CorrectionLedger(self.path,SPEC)
        self.r.publish("a",1,"f1","app","version","local","old",PROOF,"evidence")
        self.r.publish("a",2,"f2","app","version","local","new",PROOF,"evidence2")
        self.r.publish("d",1,"independent","app","version","local","other",PROOF,"independent")
    def tearDown(self):
        self.r.close();self.tmp.cleanup()
    def depend(self,w,seq,f,art):
        rec=self.r.receive(w,seq,f)
        return rec,self.r.depend(w,seq+1,rec["receipt_id"],art,"actual artifact")
    def correct(self):
        return self.r.correct("a",3,"f1",PROOF,"supersede","f2","correction evidence",PROOF)["correction_id"]
    def test_target_and_revised(self):
        rec,dep=self.depend("b",1,"f1",OLD)
        self.depend("c",1,"independent",OLD)
        cid=self.correct()
        a=self.r.affected(cid)
        self.assertEqual(a["workers"],["b"])
        self.assertEqual(a["receipt_ids"],[rec["receipt_id"]])
        self.assertEqual(a["dependency_ids"],[dep["dependency_id"]])
        self.assertEqual(self.r.artifact_status("b",OLD)["state"],"stale")
        self.assertEqual(self.r.artifact_status("c",OLD)["state"],"current")
        self.assertEqual(self.r.pull_corrections("c",3)["corrections"],[])
        p=self.r.pull_corrections("b",3)
        cr=p["corrections"][0]["correction_receipt_id"]
        self.assertEqual(p,self.r.pull_corrections("b",3))
        self.r.ack_correction("b",4,cr)
        self.assertEqual(self.r.artifact_status("b",OLD)["state"],"stale")
        repair=self.r.repair("b",5,cr,OLD,NEW,"actual revised output","revised")
        self.assertEqual(self.r.artifact_status("b",NEW)["state"],"unknown")
        self.r.verify("v",1,repair["repair_id"],NEW,True,"independent check")
        self.assertEqual(self.r.artifact_status("b",NEW)["state"],"current")
        self.assertEqual(self.r.artifact_status("b",OLD)["state"],"stale")
    def test_late_and_authority(self):
        before=self.r.report()
        with self.assertRaises(ValueError):self.r.correct("c",1,"f1",PROOF,"retract",None,"bad",PROOF)
        with self.assertRaises(ValueError):self.r.correct("a",3,"f1",sha("wrong"),"retract",None,"bad",PROOF)
        with self.assertRaises(ValueError):self.r.correct("a",3,"f1",PROOF,"supersede","independent","wrong source",PROOF)
        self.assertEqual(self.r.report(),before)
        cid=self.correct()
        late=self.r.receive("b",1,"f1")
        self.assertEqual(late["state"],"stale")
        self.assertEqual(late["correction_ids"],[cid])
        with self.assertRaises(ValueError):self.r.depend("b",2,late["receipt_id"],OLD,"invalid")
        self.assertEqual(self.r.pull_corrections("b",2)["corrections"][0]["correction_id"],cid)
        self.assertEqual(self.r.artifact_status("b",OLD)["state"],"unknown")
    def test_multi_dependency_no_impact(self):
        self.r.publish("a",3,"f3","app","feature","local","one",PROOF,"feature")
        self.depend("b",1,"f1",OLD)
        self.depend("b",3,"f3",OLD)
        c1=self.r.correct("a",4,"f1",PROOF,"retract",None,"first",PROOF)["correction_id"]
        c2=self.r.correct("a",5,"f3",PROOF,"retract",None,"second",PROOF)["correction_id"]
        p=self.r.pull_corrections("b",5)
        self.assertEqual(len(p["corrections"]),2)
        cr=p["corrections"][0]["correction_receipt_id"]
        self.r.ack_correction("b",6,cr)
        a=self.r.repair("b",7,cr,OLD,OLD,"no impact","no_impact")
        self.r.verify("v",1,a["repair_id"],OLD,True,"independent")
        self.assertEqual(self.r.artifact_status("b",OLD)["pending_correction_ids"],[c2])
    def test_reopen_and_concurrent_same_receipt(self):
        self.depend("b",1,"f1",OLD);self.correct()
        code="""from correction_ledger import CorrectionLedger
import sys,json
with CorrectionLedger(sys.argv[1]) as r:print(json.dumps(r.pull_corrections('b',3)))
"""
        ps=[subprocess.Popen([sys.executable,"-B","-c",code,str(self.path)],cwd=Path(__file__).parent,stdout=subprocess.PIPE) for _ in range(2)]
        rows=[json.loads(p.communicate(timeout=10)[0]) for p in ps]
        self.assertEqual(rows[0],rows[1])
        self.r.close();self.r=CorrectionLedger(self.path)
        self.assertEqual(rows[0],self.r.pull_corrections("b",3))
        self.assertEqual(self.r.report()["correction_receipts"],1)

    def test_peer_exact_repair_digest_does_not_clear_other_corrections(self):
        third=sha("third")
        self.r.publish("a",3,"f3","app","feature","local","one",PROOF,"feature")
        self.depend("b",1,"f1",OLD);self.depend("b",3,"f3",OLD)
        c1=self.r.correct("a",4,"f1",PROOF,"retract",None,"first",PROOF)["correction_id"]
        c2=self.r.correct("a",5,"f3",PROOF,"retract",None,"second",PROOF)["correction_id"]
        pulled=self.r.pull_corrections("b",5)["corrections"]
        first,second=[p["correction_receipt_id"] for p in pulled]
        self.r.ack_correction("b",6,first);self.r.ack_correction("b",7,second)
        r1=self.r.repair("b",8,first,OLD,NEW,"updated first","revised")
        self.r.verify("v",1,r1["repair_id"],NEW,True,"checked first")
        self.assertEqual(self.r.artifact_status("b",NEW)["pending_correction_ids"],[c2])
        r2=self.r.repair("b",9,second,NEW,third,"updated second","revised")
        self.r.verify("v",2,r2["repair_id"],third,True,"checked second")
        self.assertEqual(self.r.artifact_status("b",third)["pending_correction_ids"],[c1])
        r3=self.r.repair("b",10,first,third,third,"first repair preserved","no_impact")
        self.r.verify("v",3,r3["repair_id"],third,True,"checked first on exact final digest")
        self.assertEqual(self.r.artifact_status("b",third)["state"],"current")
        self.assertEqual(self.r.artifact_status("b",OLD)["state"],"stale")

    def test_blocked_failed_and_wrong_digest(self):
        self.depend("b",1,"f1",OLD);self.correct()
        cr=self.r.pull_corrections("b",3)["corrections"][0]["correction_receipt_id"]
        with self.assertRaises(ValueError):self.r.repair("b",4,cr,OLD,NEW,"not acked","revised")
        self.r.ack_correction("b",4,cr)
        b=self.r.repair("b",5,cr,OLD,None,"blocked","blocked")
        with self.assertRaises(ValueError):self.r.verify("v",1,b["repair_id"],NEW,True,"not repaired")
        self.r.verify("v",1,b["repair_id"],None,False,"blocked verified")
        r=self.r.repair("b",6,cr,OLD,NEW,"attempt","revised")
        with self.assertRaises(ValueError):self.r.verify("v",2,r["repair_id"],sha("wrong"),True,"bad digest")
        self.r.verify("v",2,r["repair_id"],NEW,False,"failed check")
        self.assertEqual(self.r.artifact_status("b",NEW)["state"],"unknown")
        self.assertEqual(self.r.report()["verified_repairs"],0)

    def test_exact_wire_and_historical_immutable(self):
        self.depend("b",1,"f1",OLD)
        old=self.r.lookup("f1");self.correct()
        after=self.r.lookup("f1")
        self.assertEqual({k:v for k,v in old.items() if k not in ("state","correction_ids")},
                         {k:v for k,v in after.items() if k not in ("state","correction_ids")})
        first=self.r.pull_corrections("b",3)
        self.assertEqual(first,self.r.pull_corrections("b",3))
        rep=self.r.report()
        self.assertEqual(rep["event_wire_bytes"],sum(len(x["wire"].encode("utf-8")) for x in self.r.observe()["events"]))
        self.assertEqual(rep["wire_bytes"],rep["event_wire_bytes"]+len(json.dumps(SPEC,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()))
        self.assertEqual(rep["response_bytes"],2*len(json.dumps(first,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()))
