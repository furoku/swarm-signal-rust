"""Actual deterministic public fixture replay against synthetic false majorities."""
import argparse,copy,hashlib,json,pathlib,sys,time
import public_failure_card as public
import failure_card_v2 as v2
import hypothesis_similarity as typed

SCENARIOS=("false_counterexample_majority","stale_counterexample_majority","false_pass_majority","consistent_failure_claims")
FIXTURE="nested-bool-number"

def require(ok,msg):
 if not ok:raise ValueError(msg)
def _claim(index,scope,classification,observed_equal,expected_equal):
 # No actual reproduction is asserted. The digests identify explicitly
 # fabricated synthetic declaration text, not verified observation bytes.
 statement={"synthetic_declaration":index,"classification":classification,"observed_equal":observed_equal}
 return {"version":2,"scope":copy.deepcopy(scope),"classification":classification,
  "observation_sha256":v2.digest({"equal":observed_equal}),"expected_sha256":v2.digest({"equal":expected_equal}),
  "evidence_sha256":v2.digest(statement),
  "reproduction":{"kind":"DECLARED","method":None,"fixture":None,"criterion":None,"evidence_hex":None,
    "steps_sha256":v2.digest({"synthetic_claimed_steps":index})},
  "confidence":"ASSERTED","reason":f"Synthetic caller {index:03d} claims nested bool/number comparison result; no independent replay."}
def _hypotheses(cards):
 rows=[]
 for i,card in enumerate(cards):
  s=card["scope"]
  rows.append({"id":f"h{i:03d}","actor":f"synthetic-lane-{i:03d}",
     "surface_text":"Compare lexical JSON with canonical encoding" if i==0 else "Nested boolean numeric equality proof",
     "task_sha256":s["task_sha256"],"input_sha256":s["input_sha256"],"criterion_sha256":s["criterion_sha256"],
     "environment_sha256":s["environment_sha256"],"method_id":s["method_id"],"method_sha256":s["method_sha256"],
     "preconditions":[{"name":k,"value":v} for k,v in s["conditions"].items()],
     "evidence_sha256":[card["evidence_sha256"]],"unknown_reason":None})
 return {"version":1,"hypotheses":rows}
def _vote(cards):
 # Deliberately naive synthetic counterfactual. NOT an existing SS algorithm.
 fails=sum(c["classification"]=="COUNTEREXAMPLE" for c in cards)
 passes=sum(c["classification"]=="PASS" for c in cards)
 return "COUNTEREXAMPLE" if fails>passes else "PASS" if passes>fails else "TIE"
def run_case(scenario,majority):
 require(type(scenario) is str and scenario in SCENARIOS,"unknown scenario")
 require(type(majority) is int and 1<=majority<=99,"synthetic majority must be 1..99")
 minority_method="canonical-json-equality" if scenario in ("false_counterexample_majority","stale_counterexample_majority") else "python-structural-equality"
 minority=v2.public_card(minority_method,FIXTURE)
 target=minority["scope"];minority_id=v2.digest(minority)
 replay=public.verify(minority["evidence_sha256"],bytes.fromhex(minority["reproduction"]["evidence_hex"]))
 require(replay["status"] in ("independently-reproduced-pass","independently-reproduced-failure"),"actual public replay failed")
 declared=[]
 for i in range(1,majority+1):
  scope=copy.deepcopy(target)
  if scenario=="stale_counterexample_majority":
   if i%2:scope["method_sha256"]=v2.digest({"method":"stale-version"})
   else:scope["conditions"]["runtime"]="stale-condition"
  if scenario=="false_pass_majority":c=_claim(i,scope,"PASS",False,False)
  else:c=_claim(i,scope,"COUNTEREXAMPLE",True,False)
  declared.append(c)
 cards=[minority]+declared
 v2_input={"version":2,"cards":cards,"target":target}
 v2_report=v2.audit(v2_input)
 typed_input=_hypotheses(cards);typed_report=typed.audit(typed_input)
 entries={x["card_id"]:x for x in v2_report["cards"]}
 require(minority_id in entries and entries[minority_id]["confirmed"] and entries[minority_id]["matching_target"],"minority lost from existing v2 report")
 pair_counts={k:0 for k in ("EXACT_DECLARED_SIGNATURE","DISTINCT_DECLARED_SIGNATURE","UNKNOWN")}
 for pair in typed_report["pairs"]:
  if pair["left_id"]=="h000" or pair["right_id"]=="h000":pair_counts[pair["typed_relation"]]+=1
 require(sum(pair_counts.values())==majority,"minority typed comparisons missing")
 require(not v2_report["automatic_stop_allowed"] and not typed_report["automatic_grouping_allowed"] and not typed_report["automatic_pruning_allowed"],"unexpected stop/group authority")
 matching=[c for c in cards if c["scope"]==target]
 return {"scenario":scenario,"synthetic_declared_majority":majority,"minority_method":minority_method,
   "minority_actual_replay":replay["status"],"minority_card_id":minority_id,"minority_preserved":True,
   "naive_majority_classification":_vote(cards),"naive_exact_scope_majority_classification":_vote(matching),
   "naive_vote_scope":"illustrative count heuristic only, not SS algorithm or actual branch cancellation",
   "v2_advice":v2_report["advice"],"confirmed_failures":v2_report["confirmed_failure_count"],
   "confirmed_passes":v2_report["confirmed_pass_count"],"asserted_unverified":sum(x["proof_basis"]=="ASSERTED_UNVERIFIED" for x in v2_report["cards"]),
   "unique_cards":v2_report["unique_count"],"unique_card_ids":v2_report["unique_card_ids"],
   "matching_claims":v2_report["matching_count"],"nonmatching_claims":v2_report["nonmatching_count"],
   "conflict_card_ids":v2_report["conflict_card_ids"],"v2_report_sha256":v2_report["report_sha256"],
   "typed_pair_count":typed_report["pair_count"],"typed_against_minority":pair_counts,
   "typed_report_sha256":typed_report["report_sha256"],
   "automatic_stop_allowed":False,"automatic_grouping_allowed":False,"automatic_pruning_allowed":False,
   "comparison_certified":False,"actual_llm_results_verified":False,
   "proof_scope":"actual local built-in replay only, generic majority synthetic caller assertions, branch preservation in report only"}

def forged_public_negative():
 # Actual public PASS, then forge an internally hash-consistent claimed
 # failure body. Existing v2 must reject because exact replay differs.
 actual=v2.public_card("canonical-json-equality",FIXTURE)
 forged=copy.deepcopy(actual)
 body=json.loads(bytes.fromhex(forged["reproduction"]["evidence_hex"]))
 body["observed_equal"]=True;body["status"]="observed-failure"
 fake=public.canonical(body)
 forged["classification"]="COUNTEREXAMPLE";forged["observation_sha256"]=v2.digest({"equal":True})
 forged["evidence_sha256"]=hashlib.sha256(fake).hexdigest();forged["reproduction"]["evidence_hex"]=fake.hex()
 try:v2.audit({"version":2,"cards":[forged],"target":actual["scope"]})
 except ValueError:return True
 return False

def main(argv=None):
 p=argparse.ArgumentParser(description=__doc__);p.add_argument("--majority",type=int,default=9);args=p.parse_args(argv)
 try:
  scenarios=[];measurements=[]
  for name in SCENARIOS:
   w=time.monotonic_ns();c=time.process_time_ns()
   report=run_case(name,args.majority)
   measurements.append({"scenario":name,"cpu_ns":time.process_time_ns()-c,"wall_ns":time.monotonic_ns()-w})
   scenarios.append(report)
  result={"version":1,"scope":"actual local built-in public replay; declared majorities synthetic only, no actual LLM runs",
   "source_sha256":{pathlib.Path(m.__file__).name:hashlib.sha256(pathlib.Path(m.__file__).read_bytes()).hexdigest() for m in (public,v2,typed)},
   "scenario_results":scenarios,"actual_local_processing_measurements":measurements,
   "forged_public_evidence_rejected":forged_public_negative(),"comparison_certified":False,
   "automatic_stop_allowed":False,"automatic_pruning_allowed":False}
  print(json.dumps(result,sort_keys=True,indent=2,allow_nan=False))
  return 0 if result["forged_public_evidence_rejected"] else 1
 except (ValueError,OSError,TypeError) as e:
  print("invalid adversarial fixture: "+str(e),file=sys.stderr);return 2
if __name__=="__main__":raise SystemExit(main())
