import copy,json,pathlib,subprocess,sys,tempfile,unittest
from test_sharing_comparison import demo as sharing_demo,observation,h
import sharing_comparison as share
from unseen_registry import audit,context_sha,parse_json
def case(n):
 d=sharing_demo();p=d["plan"];p["seeds"]=[1,2];p["plan_id"]=f"unseen-{n}"
 c=d["catalog"]["cases"][0];c["id"]=f"u{n}";c["split"]="holdout";c["holdout"]={"isolation":"UNVERIFIED","reason":"supplied synthetic unseen claim"}
 c["task_sha256"]=h(10000+n*10+1);c["input_sha256"]=h(10000+n*10+2);c["artifact_sha256"]=h(10000+n*10+3)
 d["catalog"]["groups"][0]["expected_case_ids"]=[c["id"]];d["catalog"]["disclosed_input_sha256"]=[]
 d["case_id"]=c["id"];p["task"].update(artifact_sha256=c["task_sha256"],initial_info_sha256=c["input_sha256"],isolated_copy_sha256=h(10000+n*10+4),holdout_sha256=h(10000+n*10+5))
 return d
def fixture():
 a,b=case(1),case(2)
 return {"version":1,"schedules":[a,b],"contrast_claims":[]}
def cells(d):
 return share.audit(d)["cells"]
def claim(d,cell,outcome,i):
 r=share.audit(d);o=observation(r,cell,outcome=outcome);o["evidence_sha256"]=h(30000+i);return o
class T(unittest.TestCase):
 def test_missing_axes_separate(self):
  d=fixture();r=audit(d);self.assertEqual(len(r["cohorts"]),3);self.assertEqual(len(r["cells"]),60)
  self.assertFalse(r["comparison_certified"])
  for c in r["cohorts"]:
   self.assertEqual(c["matched_blocks"],4)
   for a in c["arms"].values():self.assertEqual(a["declared_success_count_bounds"],[0,4]);self.assertEqual(a["actual_success_count_bounds"],[0,4])
 def test_paired_unknown_bounds(self):
  d=fixture();a=d["schedules"][0];cs=share.audit(a)["cells"];b=next(x for x in cs if x["axis"]=="fixed_total" and x["arm"]=="none")
  sel=next(x for x in cs if x["block_id"]==b["block_id"] and x["arm"]=="selective_current")
  a["observations"]=[claim(a,b,"failed",1),claim(a,sel,"success",2)]
  r=audit(d);co=next(c for c in r["cohorts"] if c["axis"]=="fixed_total")
  self.assertEqual(co["arms"]["none"]["declared_success_count_bounds"],[0,3])
  self.assertEqual(co["arms"]["selective_current"]["declared_success_count_bounds"],[1,4])
  self.assertEqual(co["paired_vs_none"]["selective_current"]["declared_success_count_difference_bounds"],[-2,4])
  self.assertEqual(co["paired_vs_none"]["selective_current"]["actual_difference_bounds"],[-4,4])
  self.assertEqual(co["paired_vs_none"]["selective_current"]["both_claimed_blocks"],1)
 def test_cross_case_evidence_replay(self):
  d=fixture()
  for s in d["schedules"]:s["observations"]=[claim(s,cells(s)[0],"success",1)]
  with self.assertRaises(ValueError):audit(d)
 def test_holdout_reuse_and_disclosed(self):
  d=fixture();d["schedules"][1]["plan"]["task"]["holdout_sha256"]=d["schedules"][0]["plan"]["task"]["holdout_sha256"]
  with self.assertRaises(ValueError):audit(d)
  d=fixture();d["schedules"][1]["catalog"]["disclosed_input_sha256"]=[d["schedules"][0]["plan"]["task"]["initial_info_sha256"]]
  with self.assertRaises(ValueError):audit(d)
  d=fixture();d["schedules"][0]["catalog"]["cases"][0].update(split="development",holdout=None)
  with self.assertRaises(ValueError):audit(d)
 def test_different_budgets_not_pooled(self):
  d=fixture();d["schedules"][1]["plan"]["budgets"]["fixed_total"]["limit"]+=1
  r=audit(d);self.assertEqual(len([x for x in r["cohorts"] if x["axis"]=="fixed_total"]),2)
 def test_contrast_claim_exact_single_factor(self):
  d=fixture();s=d["schedules"][0];r=share.audit(s);b=r["blocks"][0]
  ctx=context_sha(r["schedule_sha256"],b)
  a=dict(engine="HYBRID",model_sha256=s["plan"]["common"]["model_sha256"],hypothesis_sha256=s["plan"]["common"]["hypotheses_sha256"],algorithm_sha256=s["arms"]["none"],context_sha256=ctx,artifact_sha256=h(501))
  c=dict(a,algorithm_sha256=s["arms"]["selective_current"],artifact_sha256=h(502))
  d["contrast_claims"]=[dict(schedule_sha256=r["schedule_sha256"],block_id=b["block_id"],left_arm="none",right_arm="selective_current",left=a,right=c)]
  q=audit(d);self.assertEqual(q["factor_contrasts"][0]["result"]["axis"],"ALGORITHM");self.assertFalse(q["factor_contrasts"][0]["result"]["comparison_certified"])
  d["contrast_claims"][0]["right"]["context_sha256"]=h(99)
  with self.assertRaises(ValueError):audit(d)
 def test_registry_digest_stable_and_old_catalog_replay(self):
  from evaluation_catalog import canonical_hash
  d=fixture();before=audit(d)["registry_sha256"];s=d["schedules"][0];c=cells(s)[0]
  s["observations"]=[claim(s,c,"success",44)]
  self.assertEqual(audit(d)["registry_sha256"],before)
  cat=s["catalog"];cat["observations"]=[dict(group_id=s["group_id"],case_id=s["case_id"],status="MEASURED",outcome="success",evidence_sha256=s["observations"][0]["evidence_sha256"],reason=None,catalog_sha256=canonical_hash({k:v for k,v in cat.items() if k!="observations"}))]
  with self.assertRaises(ValueError):audit(d)
 def test_trust_verifier_and_blinding_separate(self):
  changes=[("trust","host_id","different-host"),("trust","operator_id","different-op"),
   ("trust","approval_sha256",h(800)),("trust","boundary_sha256",h(801)),("trust","isolation_sha256",h(802)),
   ("evaluation","verifier_id","different-judge"),("evaluation","blind",False)]
  for group,key,value in changes:
   d=fixture();d["schedules"][1]["plan"][group][key]=value
   with self.subTest(group=group,key=key):
    r=audit(d);self.assertEqual(len(r["cohorts"]),6)
    self.assertTrue(all(x["matched_blocks"]==2 for x in r["cohorts"]))
 def test_cross_plan_isolated_copy_disclosure(self):
  d=fixture();d["schedules"][1]["plan"]["task"]["isolated_copy_sha256"]=d["schedules"][0]["plan"]["task"]["holdout_sha256"]
  with self.assertRaises(ValueError):audit(d)
  d["schedules"].reverse()
  with self.assertRaises(ValueError):audit(d)
  d=fixture();s=d["schedules"][0];s["plan"]["task"]["isolated_copy_sha256"]=s["plan"]["task"]["artifact_sha256"]
  self.assertEqual(len(audit(d)["cells"]),60)
 def test_strict_cli_and_order(self):
  d=fixture();before=copy.deepcopy(d);r=audit(d);self.assertEqual(d,before);d["schedules"].reverse();self.assertEqual(audit(d),r)
  raw=json.dumps(d);bad=raw.replace('"version": 1','"version": 2,"version": 1',1)
  with self.assertRaises(ValueError):parse_json(bad)
  with tempfile.TemporaryDirectory() as td:
   f=pathlib.Path(td)/"input.json";f.write_text(raw);cmd=[sys.executable,"-B",str(pathlib.Path(__file__).with_name("unseen_registry.py")),str(f)]
   z=subprocess.run(cmd,capture_output=True,text=True);self.assertEqual(z.returncode,0);self.assertEqual(json.loads(z.stdout),r)
   f.write_text(bad);z=subprocess.run(cmd,capture_output=True,text=True);self.assertEqual(z.returncode,2);self.assertEqual(z.stdout,"")
if __name__=="__main__":unittest.main()
