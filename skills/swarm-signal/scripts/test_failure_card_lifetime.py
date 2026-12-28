import copy,hashlib,json,pathlib,subprocess,sys,tempfile,unittest
import failure_card_v2 as old
import failure_card_lifetime as l
def h(i):return f"{i:064x}"
def fixture():
 c=old.public_card("python-structural-equality","nested-bool-number");cid=old.digest(c)
 r={"card_id":cid,"source_run_sha256":h(1),"source_task_sha256":c["scope"]["task_sha256"],"clock_id":"test-clock","clock_evidence_sha256":h(2),
    "observed_ms":100,"expires_ms":200,"evidence_access":"AVAILABLE","reason":None}
 return {"version":1,"cards":[c],"records":[r],"target":c["scope"],"clock":{"clock_id":"test-clock","now_ms":150,"evidence_sha256":h(3),"reason":None},"blobs":{c["evidence_sha256"]:c["reproduction"]["evidence_hex"]}}
class Tests(unittest.TestCase):
 def test_fresh_actual_replay(self):
  x=fixture();before=copy.deepcopy(x);r=l.audit(x);self.assertEqual(x,before);self.assertEqual(r["advice"],"AVOID_EXACT_REPEAT_ADVISORY");self.assertFalse(r["automatic_stop_allowed"])
 def test_expiry_and_clock_boundary(self):
  for now in (99,200,201):
   x=fixture();x["clock"]["now_ms"]=now;r=l.audit(x);self.assertEqual(r["advice"],"RETEST");self.assertEqual(len(r["history"]),1)
  x=fixture();x["clock"]["clock_id"]="different";self.assertEqual(l.audit(x)["advice"],"RETEST")
 def test_missing_unavailable_unknown(self):
  x=fixture();x["blobs"].clear();self.assertEqual(l.audit(x)["advice"],"RETEST")
  x=fixture();x["records"][0].update(evidence_access="UNAVAILABLE",reason="source lost");self.assertEqual(l.audit(x)["advice"],"RETEST")
  x=fixture();x["records"][0].update(observed_ms=None,expires_ms=None,clock_id=None,clock_evidence_sha256=None,evidence_access="UNKNOWN",reason="missing provenance");self.assertEqual(l.audit(x)["advice"],"RETEST")
  x=fixture();x["records"]=[];self.assertEqual(l.audit(x)["advice"],"RETEST")
 def test_exact_scope_and_version(self):
  x=fixture();x["target"]=copy.deepcopy(x["target"]);x["target"]["environment_sha256"]=h(9);self.assertEqual(l.audit(x)["advice"],"EXPLORE")
  x=fixture();x["cards"][0]["version"]=True
  with self.assertRaises(ValueError):l.audit(x)
 def test_foreign_and_forged(self):
  x=fixture();x["records"][0]["source_task_sha256"]=h(9)
  with self.assertRaises(ValueError):l.audit(x)
  x=fixture();key=next(iter(x["blobs"]));x["blobs"][key]="00"
  with self.assertRaises(ValueError):l.audit(x)
 def test_duplicate_and_renewal(self):
  x=fixture();oldrecord=x["records"][0];fresh=copy.deepcopy(oldrecord);oldrecord["expires_ms"]=150;fresh.update(source_run_sha256=h(8),observed_ms=150,expires_ms=300)
  x["records"]+=[fresh,copy.deepcopy(fresh)];r=l.audit(x);self.assertEqual(r["advice"],"AVOID_EXACT_REPEAT_ADVISORY");self.assertEqual(r["counts"]["duplicate_records"],1);self.assertEqual(len(r["history"]),2)
  fresh["source_run_sha256"]=oldrecord["source_run_sha256"]
  with self.assertRaises(ValueError):l.audit(x)
 def test_unknown_current_clock_and_conflict(self):
  x=fixture();x["clock"]={"clock_id":None,"now_ms":None,"evidence_sha256":None,"reason":"clock unknown"}
  self.assertEqual(l.audit(x)["advice"],"RETEST")
  x=fixture();c=copy.deepcopy(x["cards"][0]);c["classification"]="PASS";c["reproduction"]={"kind":"DECLARED","method":None,"fixture":None,"criterion":None,"evidence_hex":None,"steps_sha256":h(99)}
  x["cards"].append(c)
  self.assertEqual(l.audit(x)["advice"],"CONFLICT_RETEST")
 def test_cli_and_raw_fail_closed(self):
  x=fixture()
  with tempfile.TemporaryDirectory() as d:
   p=pathlib.Path(d)/"input.json";p.write_text(json.dumps(x));cmd=[sys.executable,"-B",l.__file__,str(p)]
   r=subprocess.run(cmd,capture_output=True,text=True);self.assertEqual(r.returncode,0);self.assertEqual(json.loads(r.stdout)["advice"],"AVOID_EXACT_REPEAT_ADVISORY")
   p.write_text('{"version":1,"version":1}')
   r=subprocess.run(cmd,capture_output=True,text=True);self.assertEqual((r.returncode,r.stdout),(2,""))
  x=fixture();x["clock"]["now_ms"]=True
  with self.assertRaises(ValueError):l.audit(x)
if __name__=="__main__":unittest.main()
