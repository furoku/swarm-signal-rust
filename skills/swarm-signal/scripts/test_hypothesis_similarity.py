import copy,json,pathlib,subprocess,sys,tempfile,unittest
from hypothesis_similarity import audit,parse_json
def h(n):return f'{n:064x}'
def item(i,text="alpha beta",method="scan",version=5,conditions=None):
 return dict(id=f"h{i}",actor=f"lane-{i}",surface_text=text,task_sha256=h(1),input_sha256=h(2),criterion_sha256=h(3),environment_sha256=h(4),method_id=method,method_sha256=h(version),preconditions=[{"name":"shape","value":"dense"}] if conditions is None else conditions,evidence_sha256=[h(8)],unknown_reason=None)
def doc(items):return {"version":1,"hypotheses":items}
def pair(r,a,b):return next(x for x in r["pairs"] if x["left_id"]==a and x["right_id"]==b)
class T(unittest.TestCase):
 def test_same_text_different_method(self):
  a,b=item(1),item(2,method="new",version=6);p=pair(audit(doc([a,b])),"h1","h2")
  self.assertTrue(p["surface_text_equal"]);self.assertEqual(p["typed_relation"],"DISTINCT_DECLARED_SIGNATURE");self.assertEqual(p["evidence_overlap"]["intersection"],1)
 def test_same_text_different_condition(self):
  a,b=item(1),item(2,conditions=[{"name":"shape","value":"sparse"}]);p=pair(audit(doc([a,b])),"h1","h2")
  self.assertEqual(p["precondition_status"],"DISTINCT");self.assertEqual(p["typed_relation"],"DISTINCT_DECLARED_SIGNATURE")
 def test_equivalent_expression_missed(self):
  a,b=item(1),item(2,text="gamma delta");p=pair(audit(doc([a,b])),"h1","h2")
  self.assertFalse(p["surface_text_equal"]);self.assertEqual(p["typed_relation"],"EXACT_DECLARED_SIGNATURE")
  self.assertFalse(p["automatic_grouping_allowed"]);self.assertFalse(p["automatic_pruning_allowed"])
 def test_condition_order_and_scope(self):
  conditions=[{"name":"shape","value":"dense"},{"name":"version","value":"1"}]
  a,b=item(1,conditions=conditions),item(2,conditions=list(reversed(conditions)))
  d=doc([a,b]);before=copy.deepcopy(d);r=audit(d);self.assertEqual(before,d);self.assertEqual(pair(r,"h1","h2")["typed_relation"],"EXACT_DECLARED_SIGNATURE")
  d["hypotheses"].reverse();self.assertEqual(audit(d),r)
  for key in ("task_sha256","input_sha256","criterion_sha256","environment_sha256","method_sha256"):
   b2=copy.deepcopy(b);b2[key]=h(99);p=pair(audit(doc([a,b2])),"h1","h2")
   self.assertEqual(p["typed_relation"],"DISTINCT_DECLARED_SIGNATURE")
 def test_unknown_and_empty_evidence(self):
  a,b=item(1),item(2);b["method_sha256"]=None;b["evidence_sha256"]=None;b["unknown_reason"]="not recorded"
  p=pair(audit(doc([a,b])),"h1","h2");self.assertEqual(p["typed_relation"],"UNKNOWN");self.assertEqual(p["evidence_overlap"]["status"],"UNKNOWN")
  b["task_sha256"]=h(999);self.assertEqual(pair(audit(doc([a,b])),"h1","h2")["typed_relation"],"DISTINCT_DECLARED_SIGNATURE")
  a,b=item(1),item(2);a["evidence_sha256"]=[];b["evidence_sha256"]=[]
  p=pair(audit(doc([a,b])),"h1","h2");self.assertEqual(p["evidence_overlap"]["status"],"NO_EVIDENCE");self.assertIsNone(p["evidence_overlap"]["jaccard"])
 def test_compact_exact_overlap_digest(self):
  from hypothesis_similarity import digest
  a,b=item(1),item(2)
  a["evidence_sha256"]=[h(7),h(9),h(8)]
  b["evidence_sha256"]=[h(8),h(9),h(10)]
  r=audit(doc([a,b]));p=pair(r,"h1","h2")["evidence_overlap"]
  self.assertEqual(p["intersection"],2);self.assertEqual(p["union"],4)
  self.assertEqual(p["intersection_sha256"],digest([h(8),h(9)]))
  self.assertNotIn("overlap_sha256",p)
  self.assertEqual(r["hypotheses"][0]["evidence_sha256"],[h(7),h(8),h(9)])
  b["evidence_sha256"]=[];p=pair(audit(doc([a,b])),"h1","h2")["evidence_overlap"]
  self.assertEqual(p["intersection_sha256"],digest([]))
  b["evidence_sha256"]=None;b["unknown_reason"]="missing";p=pair(audit(doc([a,b])),"h1","h2")["evidence_overlap"]
  self.assertIsNone(p["intersection_sha256"])
 def test_strict_schema_and_cli(self):
  a=item(1);a["method_sha256"]=None
  with self.assertRaises(ValueError):audit(doc([a]))
  d=doc([item(1),item(2)]);d["hypotheses"][1]["preconditions"]*=2
  with self.assertRaises(ValueError):audit(d)
  d=doc([item(1),item(2)]);raw=json.dumps(d);bad=raw.replace('"version": 1','"version": 2,"version": 1',1)
  with self.assertRaises(ValueError):parse_json(bad)
  with tempfile.TemporaryDirectory() as td:
   f=pathlib.Path(td)/"input.json";f.write_text(raw);cmd=[sys.executable,"-B",str(pathlib.Path(__file__).with_name("hypothesis_similarity.py")),str(f)]
   z=subprocess.run(cmd,capture_output=True,text=True);self.assertEqual(z.returncode,0);self.assertEqual(json.loads(z.stdout),audit(d))
   f.write_text(bad);z=subprocess.run(cmd,capture_output=True,text=True);self.assertEqual(z.returncode,2);self.assertEqual(z.stdout,"")
if __name__=="__main__":unittest.main()
