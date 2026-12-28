import copy,json,unittest,subprocess,sys,tempfile,pathlib
from real_trial_plan import normalize, plan_digest, trial_matrix, load_json, V10_SHA, validate_matrix, capacity_status, cohort_status

def h(n):return f'{n:064x}'
def demo():
    return {
       "version":3,"plan_id":"trial-001","kind":"real",
       "task":{"id":"task-1","artifact_sha256":h(1),"initial_info_sha256":h(2),"isolated_copy_sha256":h(3),"holdout_sha256":h(22),"difficulty":"hard"},
       "evaluation":{"artifact_sha256":h(4),"acceptance_sha256":h(5),"verifier_id":"judge","blind":True},
       "trust":{"host_id":"local-host","operator_id":"operator","approval_sha256":h(6),"boundary_sha256":h(7),"isolation_sha256":h(8)},
       "common":{"model_sha256":h(9),"tools_sha256":h(10),"environment_sha256":h(11),"selection_sha256":h(12),"stop_sha256":h(13),"hypotheses_sha256":h(17)},
       "modes":{"single":{"artifact_sha256":h(14),"policy_sha256":h(18)},"independent":{"artifact_sha256":h(15),"policy_sha256":h(19)},"v10":{"artifact_sha256":V10_SHA,"policy_sha256":h(20)},"shared":{"artifact_sha256":h(16),"policy_sha256":h(21)}},
       "capacity":{"planned_max":8,"verified_real_max":8,"evidence_sha256":h(23)},"lane_counts":[4,8], "seeds":[3,1,2],"lane_ids":["worker-"+str(i) for i in range(8)],
       "budgets":{"fixed_total":{"resource":"tokens","limit":10000},"fixed_time":{"resource":"wall_ms","limit":60000},"per_lane":{"resource":"tokens","limit":1000,"coordination_limit":500}},
       "cost":{"status":"unknown","currency":None,"max_minor_units":None,"reason":"host price not measured"},
       "metrics":{"primary":"success_rate","noninferiority_bp":100,"meaningful_improvement_bp":500,"failure_policy":"include_all"},
       "execution_order_seed":2
    }
class Tests(unittest.TestCase):
    def test_roundtrip(self):
        p=demo();before=copy.deepcopy(p);n=normalize(p)
        self.assertEqual(p,before);self.assertEqual(n,normalize(n))
        self.assertEqual(plan_digest(p),plan_digest(json.loads(json.dumps(p,sort_keys=True))))
        p["seeds"].reverse();p["lane_counts"].reverse()
        self.assertEqual(plan_digest(p),plan_digest(before))
        n["seeds"].append(9);self.assertNotEqual(n,p)
    def test_complete_matrix(self):
        p=demo();m=trial_matrix(p)
        self.assertEqual(len(m),3*3*(1+3*2))
        self.assertEqual(len({x["trial_id"] for x in m}),len(m))
        self.assertEqual(m,trial_matrix(p));self.assertEqual(validate_matrix(p,m),m)
        for axis in ("fixed_total","fixed_time","per_lane"):
            for seed in p["seeds"]:
                g=[x for x in m if x["axis"]==axis and x["seed"]==seed]
                self.assertEqual(sorted((x["mode"],x["lanes"]) for x in g),sorted([("single",1),*((mode,l) for mode in ("independent","v10","shared") for l in p["lane_counts"])]))
        self.assertEqual({x["resource_limit"] for x in m if x["axis"]=="fixed_total"},{10000})
        self.assertEqual({x["resource_limit"] for x in m if x["axis"]=="fixed_time"},{60000})
        self.assertEqual({x["resource_limit"] for x in m if x["axis"]=="per_lane" and x["lanes"]==8},{8500})
    def test_fail_closed(self):
        for key,val in [("extra",0),("version",True),("lane_counts",[1,4]),("lane_counts",[4,4]),("seeds",[True]),("seeds",[1,1]),("kind","maybe"),("execution_order_seed",-1)]:
            p=demo();p[key]=val
            with self.subTest(key=key,val=val),self.assertRaises(ValueError):normalize(p)
    def test_malformed_identity_budget(self):
        for path,val in [(("task","artifact_sha256"),"ABC"),(("evaluation","verifier_id"),"worker-0"),(("modes","v10","artifact_sha256"),h(5)),(("budgets","fixed_total","limit"),0),(("budgets","fixed_time","resource"),"tokens"),(("budgets","per_lane","coordination_limit"),-1),(("cost","max_minor_units"),0),(("metrics","failure_policy"),"drop")]:
            p=demo();d=p
            for key in path[:-1]:d=d[key]
            d[path[-1]]=val
            with self.subTest(path=path),self.assertRaises(ValueError):normalize(p)
    def test_synthetic_separate(self):
        p=demo();p["kind"]="synthetic"
        with self.assertRaises(ValueError):normalize(p)
        p["capacity"].update(verified_real_max=None,evidence_sha256=None)
        for axis in ("fixed_total","per_lane"):p["budgets"][axis]["resource"]="evaluations"
        self.assertNotEqual(plan_digest(p),plan_digest(demo()))
    def test_cost_explicit(self):
        p=demo();p["cost"]={"status":"known","currency":"JPY","max_minor_units":1200,"reason":None}
        normalize(p);p["cost"]["currency"]="jpy"
        with self.assertRaises(ValueError):normalize(p)
    def test_comparison_tamper(self):
        p=demo();m=trial_matrix(p)
        for change in (lambda x:x.pop(),lambda x:x[0].update(resource_limit=1),lambda x:x[0].update(mode="unknown"),lambda x:x.append(copy.deepcopy(x[0])),lambda x:x.reverse(),lambda x:x[0].update(workers=tuple(x[0]["workers"])),lambda x:x[0].update(seed=float(x[0]["seed"]))):
            v=copy.deepcopy(m);change(v)
            with self.assertRaises(ValueError):validate_matrix(p,v)
    def test_valid_plan_duplicate_root_nested_cli(self):
        good=json.dumps(demo())
        bad_root=good.replace('"seeds": [3, 1, 2]', '"seeds": [1], "seeds": [3, 1, 2]')
        bad_nested=good.replace('"limit": 10000','"limit": 1, "limit": 10000')
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d)/"plan.json"
            for raw in (bad_root,bad_nested):
                with self.assertRaisesRegex(ValueError,"duplicate member"):load_json(raw)
                p.write_text(raw)
                r=subprocess.run([sys.executable,"-B",str(pathlib.Path(__file__).with_name("real_trial_plan.py")),str(p)],capture_output=True,text=True)
                self.assertEqual(r.returncode,2);self.assertIn("duplicate member",r.stderr);self.assertEqual(r.stdout,"")
            p.write_text(good)
            r=subprocess.run([sys.executable,"-B",str(pathlib.Path(__file__).with_name("real_trial_plan.py")),str(p),"--matrix"],capture_output=True,text=True)
            self.assertEqual(r.returncode,0);self.assertEqual(json.loads(r.stdout)["status"],"PLAN_VALIDATED_NOT_EXECUTED")
    def test_real_capacity_conditional(self):
        p=demo()
        self.assertEqual(capacity_status(p),"DECLARED_CAPACITY_NOT_CERTIFIED")
        p["capacity"].update(verified_real_max=None,evidence_sha256=None)
        self.assertEqual(capacity_status(p),"CONDITIONAL_CAPACITY")
        p["lane_counts"]=[100];p["lane_ids"]=[f"lane-{i}" for i in range(100)]
        p["capacity"].update(planned_max=100,verified_real_max=100,evidence_sha256=h(23))
        self.assertEqual(capacity_status(p),"CONDITIONAL_CAPACITY")
        self.assertTrue(all(r["capacity_status"]=="CONDITIONAL_CAPACITY" for r in trial_matrix(p) if r["lanes"]==100))
        with tempfile.TemporaryDirectory() as d:
            path=pathlib.Path(d)/"plan.json";path.write_text(json.dumps(p))
            r=subprocess.run([sys.executable,"-B",str(pathlib.Path(__file__).with_name("real_trial_plan.py")),str(path)],capture_output=True,text=True)
            self.assertEqual(r.returncode,0)
            self.assertEqual(json.loads(r.stdout)["status"],"PLAN_CONDITIONAL_NOT_EXECUTED")
        p["capacity"]["planned_max"]=20
        with self.assertRaises(ValueError):normalize(p)
    def test_holdout_and_capacity_evidence(self):
        for blind in (True,False):
            for key in ("initial_info_sha256","artifact_sha256","isolated_copy_sha256"):
                p=demo();p["evaluation"]["blind"]=blind;p["task"]["holdout_sha256"]=p["task"][key]
                with self.subTest(key=key,blind=blind),self.assertRaises(ValueError):normalize(p)
        p=demo();p["capacity"]["evidence_sha256"]=None
        with self.assertRaises(ValueError):normalize(p)
    def test_partial_cohort_not_comparable(self):
        p=demo();m=trial_matrix(p)
        rows=[{"trial_id":r["trial_id"],"plan_sha256":r["plan_sha256"],"outcome":("failed" if i%3==0 else "timeout" if i%3==1 else "success"),"evidence_sha256":h(24+i)} for i,r in enumerate(m)]
        for n in (0,2,len(rows)-1):
            out=cohort_status(p,rows[:n]);self.assertEqual(out["status"],"INCOMPLETE");self.assertEqual(out["recorded"],n);self.assertEqual(out["missing"],len(rows)-n);self.assertNotIn("success_rate",out)
        out=cohort_status(p,rows);self.assertEqual(out["status"],"COMPLETE_UNVERIFIED_EVIDENCE");self.assertEqual(out["missing"],0);self.assertNotIn("success_rate",out)
        pending=dict(rows[0],outcome="pending",evidence_sha256=None)
        out=cohort_status(p,[pending]+rows[1:])
        self.assertEqual(out["status"],"INCOMPLETE");self.assertEqual(out["missing"],0);self.assertEqual(out["pending"],1);self.assertEqual(out["terminal"],len(rows)-1);self.assertNotIn("success_rate",out)
        self.assertEqual(out["pending_trial_ids"],[pending["trial_id"]])
        out=cohort_status(p,[pending]);self.assertEqual(out["pending"],1);self.assertEqual(out["missing"],len(rows)-1)
        for bad in (rows+[rows[0]], [dict(rows[0], trial_id=h(99))], [dict(rows[0],plan_sha256=h(99))], [dict(rows[0], outcome="pending")], [dict(rows[0],evidence_sha256=None)], [pending,rows[0]]):
            with self.assertRaises(ValueError):cohort_status(p,bad)
    def test_duplicate_json(self):
        with self.assertRaises(ValueError):load_json('{"x":1,"x":2}')
        with self.assertRaises(ValueError):load_json('{"x":NaN}')
        self.assertEqual(load_json(json.dumps(demo())),normalize(demo()))
if __name__=="__main__":unittest.main()
