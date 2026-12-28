import copy,json,pathlib,subprocess,sys,tempfile,unittest
from test_real_trial_plan import demo as p_demo,h
from test_evaluation_catalog import fixture as c_demo
from sharing_comparison import audit,parse_json,ARMS
def demo():
 p=p_demo();p["kind"]="synthetic";p["capacity"].update(verified_real_max=None,evidence_sha256=None)
 p["seeds"]=list(range(10));p["lane_counts"]=[4];p["lane_ids"]=p["lane_ids"][:4];p["capacity"]["planned_max"]=4
 for a in ("fixed_total","per_lane"):p["budgets"][a]["resource"]="evaluations"
 c=c_demo();case=c["cases"][0];c["cases"]=[case];c["groups"][0]["expected_case_ids"]=[case["id"]]
 p["task"]["artifact_sha256"]=case["task_sha256"];p["task"]["initial_info_sha256"]=case["input_sha256"];p["evaluation"]["artifact_sha256"]=case["evaluator_sha256"]
 c["groups"][0]["conditions"]["tools"]["permission_sha256"]=p["common"]["tools_sha256"]
 return {"version":1,"plan":p,"catalog":c,"case_id":case["id"],"group_id":"g1","arms":{a:h(900+i) for i,a in enumerate(ARMS)},"observations":[]}
def observation(r,cell,status="MEASURED",outcome="timeout"):
 p=cell["constraints"]
 return dict(trial_id=cell["trial_id"],schedule_sha256=r["schedule_sha256"],status=status,outcome=outcome if status=="MEASURED" else None,evidence_sha256=h(998) if status=="MEASURED" else None,reason=None if status=="MEASURED" else "not run",model_sha256=p["model_sha256"],tools_sha256=p["tools_sha256"],environment_sha256=p["environment_sha256"],wall_limit_ms=p["wall_limit_ms"],budget_sha256=cell["budget_sha256"],usage_sha256=None)
class T(unittest.TestCase):
 def test_balanced_complete(self):
  d=demo();before=copy.deepcopy(d);r=audit(d);self.assertEqual(d,before)
  self.assertEqual(len(r["blocks"]),30);self.assertEqual(len(r["cells"]),150)
  self.assertFalse(r["comparison_certified"]);self.assertEqual(r["overall"]["missing"],150)
  for b in r["blocks"]:
   self.assertEqual(set(b["arm_order"]),set(ARMS));self.assertEqual(len(b["arm_order"]),5)
  for row in r["balance"]:
   for counts in row["positions"].values():self.assertEqual(counts,[2]*5)
  d["plan"]["seeds"].reverse();self.assertEqual(audit(d),r)
 def test_budget_axes(self):
  r=audit(demo())
  for c in r["cells"]:
   b=c["budget"]
   if c["axis"]=="fixed_total":self.assertEqual(b["total_limit"],10000);self.assertIsNone(b["per_lane_limit"])
   elif c["axis"]=="per_lane":self.assertEqual(b["total_limit"],4500);self.assertEqual(b["per_lane_limit"],1000)
   else:self.assertEqual(b["wall_limit_ms"],60000);self.assertIsNone(b["total_limit"])
  self.assertEqual(len({c["budget_sha256"] for c in r["cells"]}),3)
 def test_observations_and_omissions(self):
  d=demo();r=audit(d);cells=r["cells"]
  d["observations"]=[observation(r,cells[0]),observation(r,cells[1],"NOT_RUN")]
  o=audit(d);self.assertEqual(o["overall"]["measured_claimed"],1);self.assertEqual(o["overall"]["timeouts"],1);self.assertEqual(o["overall"]["not_run"],1);self.assertEqual(o["overall"]["missing"],148)
  self.assertEqual(o["schedule_sha256"],r["schedule_sha256"]);self.assertFalse(o["comparison_certified"])
 def test_counterfactual_mismatch(self):
  for field,value in (("schedule_sha256",h(23)),("model_sha256",h(500)),("tools_sha256",h(501)),("environment_sha256",h(502)),("budget_sha256",h(503)),("wall_limit_ms",123)):
   d=demo();r=audit(d);o=observation(r,r["cells"][0]);o[field]=value;d["observations"]=[o]
   with self.subTest(field=field),self.assertRaises(ValueError):audit(d)
 def test_catalog_and_policy_binding(self):
  for mutate in (lambda d:d["catalog"]["cases"][0].update(input_sha256=h(1)),lambda d:d["arms"].update(none=d["arms"]["positive_only"]),lambda d:d["catalog"]["groups"][0]["conditions"]["tools"].update(permission_sha256=h(99)),lambda d:d["plan"]["common"].update(tools_sha256=h(199))):
   d=demo();mutate(d)
   with self.assertRaises(ValueError):audit(d)
 def test_unknown_status_not_measured(self):
  d=demo();r=audit(d);o=observation(r,r["cells"][0],"UNKNOWN");o["outcome"]="success";d["observations"]=[o]
  with self.assertRaises(ValueError):audit(d)
 def test_residual_balance_cancel_and_duplicate(self):
  d=demo();d["plan"]["seeds"]=list(range(7));r=audit(d)
  for b in r["balance"]:self.assertLessEqual(b["max_position_imbalance"],1)
  o=observation(r,r["cells"][0],outcome="cancelled");d["observations"]=[o]
  self.assertEqual(audit(d)["overall"]["outcome_counts"]["cancelled"],1)
  d["observations"].append(copy.deepcopy(o))
  with self.assertRaises(ValueError):audit(d)
 def test_cross_trial_evidence_replay(self):
  d=demo();r=audit(d)
  d["observations"]=[observation(r,c,outcome="success") for c in r["cells"][:5]]
  with self.assertRaises(ValueError):audit(d)
  for i,o in enumerate(d["observations"]):o["evidence_sha256"]=h(4000+i);o["usage_sha256"]=h(9999)
  q=audit(d);self.assertEqual(q["overall"]["measured_claimed"],5);self.assertFalse(q["comparison_certified"])
 def test_catalog_budget_separate_unverified(self):
  d=demo();d["catalog"]["groups"][0]["conditions"]["budget"]={"status":"KNOWN","contract_sha256":h(812)}
  r=audit(d)
  for c in r["cells"]:
   self.assertEqual(c["constraints"]["catalog_budget_status"],"KNOWN")
   self.assertEqual(c["constraints"]["catalog_budget_plan_binding"],"UNVERIFIED")
   self.assertIn("catalog_budget_plan_binding",c["constraint_gaps"])
 def test_cli_and_duplicates(self):
  d=demo();raw=json.dumps(d);bad=raw.replace('"version": 1','"version": 2,"version": 1',1)
  with self.assertRaises(ValueError):parse_json(bad)
  with tempfile.TemporaryDirectory() as td:
   f=pathlib.Path(td)/"input.json";f.write_text(raw);cmd=[sys.executable,"-B",str(pathlib.Path(__file__).with_name("sharing_comparison.py")),str(f)]
   z=subprocess.run(cmd,capture_output=True,text=True);self.assertEqual(z.returncode,0);self.assertEqual(json.loads(z.stdout),audit(d))
   f.write_text(bad);z=subprocess.run(cmd,capture_output=True,text=True);self.assertEqual(z.returncode,2);self.assertEqual(z.stdout,"")
if __name__=="__main__":unittest.main()
