import copy,hashlib,json,pathlib,subprocess,sys,tempfile,unittest
from evidence_scope_gate import authorize,scope_digest
from reproduce_scope import main as reproduce
def sha(b):return hashlib.sha256(b).hexdigest()
def fixture(kind="RECIPIENT_LIMITED"):
 m={"run_id":"synthetic","workers":["A","B","C"],"verifiers":["V"],"criteria":["q"],"candidate_worker":"B"}
 from auth_gate import _canonical
 payload=b"synthetic only"
 s={"version":1,"manifest_sha256":sha(_canonical(m)),"evidence_sha256":sha(payload),"owner":"A","classification":kind,"recipients":["B"] if kind=="RECIPIENT_LIMITED" else []}
 return {"version":1,"manifest":m,"scope":s,"expected_scope_sha256":scope_digest(m,s),"requester":"A","operation":"READ","requested_recipients":[],"warning":False,"payload_hex":payload.hex()}
class T(unittest.TestCase):
 def test_public_registered_only(self):
  d=fixture("PUBLIC")
  for a in ("A","B","C","V"):d["requester"]=a;self.assertTrue(authorize(d)["allowed"])
  d["requester"]="outside";self.assertFalse(authorize(d)["allowed"])
 def test_recipient_limited(self):
  d=fixture()
  for a in ("A","B","V"):d["requester"]=a;self.assertTrue(authorize(d)["allowed"])
  d["requester"]="C";self.assertFalse(authorize(d)["allowed"])
  self.assertNotIn("evidence_sha256",authorize(d))
 def test_audit_only(self):
  d=fixture("AUDIT_ONLY")
  for a in ("A","B","C"):d["requester"]=a;self.assertFalse(authorize(d)["allowed"])
  d["requester"]="V";self.assertTrue(authorize(d)["allowed"])
 def test_warning_no_expansion(self):
  d=fixture();d.update(operation="DELIVER",warning=True,requested_recipients=["B","C"])
  r=authorize(d);self.assertFalse(r["allowed"]);self.assertTrue(r["warning_scope_conflict"])
  d["requested_recipients"]=["B"];self.assertTrue(authorize(d)["allowed"])
  d=fixture("AUDIT_ONLY");d.update(operation="DELIVER",warning=True,requested_recipients=["B"])
  self.assertFalse(authorize(d)["allowed"]);d["requested_recipients"]=["V"];self.assertTrue(authorize(d)["allowed"])
 def test_missing_mismatch_payload(self):
  for key,val in (("scope",None),("expected_scope_sha256",None),("payload_hex",None),("payload_hex","00")):
   d=fixture();d.update(warning=True,**{key:val});r=authorize(d);self.assertFalse(r["allowed"]);self.assertTrue(r["warning_scope_conflict"])
  d=fixture();d["scope"]["classification"]="PUBLIC";d["scope"]["recipients"]=[]
  self.assertFalse(authorize(d)["allowed"])
 def test_actual_existing_scope_probe(self):
  r=reproduce();self.assertTrue(r["transport"]["unrelated_full_events_visible"]);self.assertFalse(r["transport"]["raw_evidence_bytes_in_full_events"])
  self.assertTrue(r["failure_advisor"]["nonmatching_recipient_C_received_synthetic_evidence_bytes"])
  self.assertTrue(r["failure_advisor"]["real_mode_restricted_signed_offer_warning_expansion_rejected"])
 def test_strict_cli(self):
  d=fixture();raw=json.dumps(d);bad=raw.replace('"version": 1','"version": 2,"version": 1',1)
  with tempfile.TemporaryDirectory() as td:
   f=pathlib.Path(td)/"input.json";f.write_text(raw);cmd=[sys.executable,"-B",str(pathlib.Path(__file__).with_name("evidence_scope_gate.py")),str(f)]
   z=subprocess.run(cmd,capture_output=True,text=True);self.assertEqual(z.returncode,0);self.assertEqual(json.loads(z.stdout),authorize(d))
   f.write_text(bad);z=subprocess.run(cmd,capture_output=True,text=True);self.assertEqual(z.returncode,2);self.assertEqual(z.stdout,"")
if __name__=="__main__":unittest.main()
