import copy,hashlib,unittest
import auth_gate as a
import failure_card_v2 as v2
import phased_sharing as s
def sha(b):return hashlib.sha256(b).hexdigest()
def fixture():
 m={"run_id":"phase","workers":["A","B","C"],"verifiers":["V"],"criteria":["q"],"candidate_worker":"B"}
 keys={x:hashlib.sha256(x.encode()).digest() for x in ["A","B","C","V"]}
 hs=[a.sign_envelope(m,{"id":"h"+x,"actor":x,"run_id":"phase","kind":"hypothesis","text":"independent "+x},1,"0"*64,keys[x]) for x in "ABC"]
 d={"version":1,"manifest":m,"hypotheses":hs,"policy":{"early_rounds":3,"positive_min_score":5,"max_ordinary":2},"round":1,"recipient":"B","scope_sha256":"1"*64,"items":[],"receipts":[],"blobs":{}}
 def add(id,kind,score=0,targets=None,mandatory=False,scope="1"*64,verified=True):
  raw=id.encode();ev=sha(raw);d["blobs"][ev]=raw.hex()
  p={"run_id":m["run_id"],"item_id":id,"sender":"A","recipients":sorted(targets or ["B"]),"kind":kind,"mandatory":mandatory,"scope_sha256":scope,"evidence_sha256":ev,"score":score,"available_round":0,"receipt_deadline_round":2,"verifier":"V","passed":True}
  proof=v2.canonical(p);ph=sha(proof);d["blobs"][ph]=proof.hex()
  d["items"].append({"id":id,"sender":"A","recipients":targets or ["B"],"kind":kind,"mandatory":mandatory,"scope_sha256":scope,"evidence_sha256":ev,"verifier":"V" if verified else None,"verification_sha256":ph if verified else None,"score":score,"available_round":0,"receipt_deadline_round":2})
 add("positive","POSITIVE",7);add("failure","FAILURE");add("warning","WARNING",mandatory=True,verified=False);add("other","FAILURE",targets=["C"]);add("low","POSITIVE",2);add("wrong","FAILURE",scope="2"*64)
 return d,keys
class Tests(unittest.TestCase):
 def test_early_and_late_selection(self):
  x,k=fixture();before=copy.deepcopy(x);r=s.select(x,k);self.assertEqual(x,before);self.assertEqual(r["selected_ids"],["warning","failure"])
  x["round"]=3;self.assertEqual(s.select(x,k)["selected_ids"],["warning","failure","positive"])
 def test_prebarrier_warning_only(self):
  x,k=fixture();x["hypotheses"].pop();r=s.select(x,k);self.assertEqual(r["selected_ids"],["warning"]);self.assertTrue(r["prebarrier_warning_exception"]);self.assertFalse(r["automatic_stop_allowed"])
 def test_tampered_barrier_reject(self):
  x,k=fixture();x["hypotheses"][0]["event"]["text"]="changed"
  with self.assertRaises(ValueError):s.select(x,k)
 def test_late_receipt_not_proof(self):
  x,k=fixture();x["round"]=3
  receipt={"item_id":"failure","recipient":"B","received_round":3};raw=v2.canonical(dict(receipt,run_id="phase",item_evidence_sha256=sha(b"failure")));dig=sha(raw);x["blobs"][dig]=raw.hex();x["receipts"]=[dict(receipt,evidence_sha256=dig)]
  r=s.select(x,k);self.assertIn("failure",r["selected_ids"])
  receipt["received_round"]=2;raw=v2.canonical(dict(receipt,run_id="phase",item_evidence_sha256=sha(b"failure")));dig=sha(raw);x["blobs"][dig]=raw.hex();x["receipts"]=[dict(receipt,evidence_sha256=dig)]
  self.assertNotIn("failure",s.select(x,k)["selected_ids"])
 def test_unknown_proof_no_ordinary(self):
  x,k=fixture();item=next(i for i in x["items"] if i["id"]=="failure");x["blobs"].pop(item["verification_sha256"])
  self.assertEqual(s.select(x,k)["selected_ids"],["warning"])
 def test_wrong_route_and_artifact_tamper(self):
  x,k=fixture();x["items"][0]["recipients"]=["A"]
  with self.assertRaises(ValueError):s.select(x,k)
  x,k=fixture();x["blobs"][next(iter(x["blobs"]))]="00"
  with self.assertRaises(ValueError):s.select(x,k)
 def test_mandatory_warning_cannot_be_suppressed_by_declared_receipt(self):
  x,k=fixture();r={"item_id":"warning","recipient":"B","received_round":1};raw=v2.canonical(dict(r,run_id="phase",item_evidence_sha256=sha(b"warning")));dig=sha(raw);x["blobs"][dig]=raw.hex();x["receipts"]=[dict(r,evidence_sha256=dig)]
  self.assertEqual(s.select(x,k)["selected_ids"][0],"warning")
 def test_claim_bound_to_class_scope_score_and_route(self):
  for field,value in (("kind","FAILURE"),("score",999),("scope_sha256","2"*64),("recipients",["C"])):
   x,k=fixture();x["items"][0][field]=value
   with self.assertRaises(ValueError):s.select(x,k)
if __name__=="__main__":unittest.main()
