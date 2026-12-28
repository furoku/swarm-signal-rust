import copy,unittest
from performance_gate import screen
def h(n):return f'{n:064x}'
def path(name,actual=None,status="ACTIVE"):
 return {"requested_backend":name,"actual_backend":name if actual is None and status=="ACTIVE" else actual,"activation":status,"implementation_sha256":h(1 if name=="Python" else 2),"reason":None if status=="ACTIVE" else "not available"}
def values(cpu=100,rss=100,comm=100,wall=100):
 return {"cpu_ns":cpu,"rss_bytes":rss,"communication_bytes":comm,"wall_ns":wall,"unknown_reasons":{}}
def fixture():
 d={"version":1,"workload_id":"route-fixture","contract_sha256":h(5),"scope":"LOCAL_SYNTHETIC_LOGICAL","baseline":path("Python"),"candidate":path("Rust"),
 "metric_scopes":{"cpu_ns":"process CPU","rss_bytes":"child process lifetime peak RSS","communication_bytes":"canonical application boundary","wall_ns":"case monotonic elapsed"},"cases":[]}
 for n in (4,20,50,100):
  c={"logical_lanes":n,"baseline_fixture_sha256":h(n+100),"candidate_fixture_sha256":h(n+100),"baseline_host_sha256":h(6),"candidate_host_sha256":h(6),
   "baseline_output_sha256":h(n+200),"candidate_output_sha256":h(n+200),"negative_contract_sha256":h(7),
   "baseline_negative_passed":True,"candidate_negative_passed":True,"evidence_sha256":h(n+300),"samples":[]}
  for i in range(3):
   c["samples"].append({"pair_id":i+1,"order":"baseline_first" if i%2==0 else "candidate_first","baseline":values(),"candidate":values(cpu=80 if n==100 else 105)})
  d["cases"].append(c)
 return d
class T(unittest.TestCase):
 def test_exact_threshold(self):
  d=fixture();before=copy.deepcopy(d);r=screen(d);self.assertEqual(d,before)
  self.assertEqual(r["status"],"NUMERIC_TARGET_MET_DECLARED_UNVERIFIED");self.assertEqual(r["qualified_targets"],["cpu_ns"]);self.assertFalse(r["automatic_release_allowed"])
 def test_small_p95_regression(self):
  d=fixture();d["cases"][0]["samples"][-1]["candidate"]["cpu_ns"]=106
  r=screen(d);self.assertEqual(r["status"],"NUMERIC_TARGET_NOT_MET");self.assertFalse(r["small_width_guard_pass"])
 def test_unavailable_and_fallback(self):
  d=fixture();d["candidate"]=path("Rust",actual="Python",status="FALLBACK")
  self.assertEqual(screen(d)["status"],"UNMEASURED")
  d=fixture();d["candidate"]=path("Blood",status="UNAVAILABLE");d["cases"]=[]
  self.assertEqual(screen(d)["status"],"UNMEASURED")
 def test_contract_mismatch(self):
  for k,v in (("candidate_output_sha256",h(88)),("candidate_fixture_sha256",h(89)),("candidate_host_sha256",h(90)),("candidate_negative_passed",False)):
   d=fixture();d["cases"][2][k]=v
   with self.subTest(k=k):self.assertEqual(screen(d)["status"],"CONTRACT_NOT_MATCHED")
 def test_unknown_zero_no_target(self):
  d=fixture();d["cases"][-1]["samples"][0]["candidate"]["cpu_ns"]=None;d["cases"][-1]["samples"][0]["candidate"]["unknown_reasons"]={"cpu_ns":"not observed"}
  self.assertEqual(screen(d)["status"],"INCOMPLETE")
  d=fixture()
  for s in d["cases"][-1]["samples"]:s["baseline"]["communication_bytes"]=0;s["candidate"]["communication_bytes"]=0
  self.assertEqual(screen(d)["qualified_targets"],["cpu_ns"])
 def test_unavailable_cannot_claim_numeric_samples(self):
  d=fixture();d["candidate"]=path("Blood",status="UNAVAILABLE")
  with self.assertRaises(ValueError):screen(d)
  d=fixture();d["candidate"]=path("Rust",actual="Python",status="FALLBACK")
  self.assertEqual(screen(d)["primary_targets_met_declared"],[])
 def test_strict(self):
  d=fixture();d["cases"][0]["samples"][0]["candidate"]["cpu_ns"]=True
  with self.assertRaises(ValueError):screen(d)
  d=fixture();d["cases"][0]["samples"][0]["order"]="candidate_first"
  with self.assertRaises(ValueError):screen(d)
 def test_cross_width_host_and_evidence(self):
  d=fixture();d["cases"][1]["baseline_host_sha256"]=d["cases"][1]["candidate_host_sha256"]=h(2000);self.assertEqual(screen(d)["status"],"CONTRACT_NOT_MATCHED")
  d=fixture();d["cases"][1]["evidence_sha256"]=d["cases"][0]["evidence_sha256"]
  with self.assertRaises(ValueError):screen(d)
if __name__=="__main__":unittest.main()
