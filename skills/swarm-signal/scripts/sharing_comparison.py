"""Pre-registered five-arm matched sharing schedule; no runner or causal result."""
import argparse,hashlib,json,re,sys
from collections import defaultdict
import real_trial_plan as plans
import evaluation_catalog as catalog
import usage_receipts as receipts

ARMS=("none","positive_only","failure_only","broad_both","selective_current")
POLICIES={
 "none":{"positive":False,"failure":False,"delivery":"none"},
 "positive_only":{"positive":True,"failure":False,"delivery":"positive_only"},
 "failure_only":{"positive":False,"failure":True,"delivery":"failure_only"},
 "broad_both":{"positive":True,"failure":True,"delivery":"broad"},
 "selective_current":{"positive":True,"failure":True,"delivery":"selective"},
}
MAX_BYTES=16*1024*1024
MAX_CELLS=100000
OUTCOMES=catalog.OUTCOMES+("failed","budget-exhausted","cancelled")
OBS_FIELDS="trial_id schedule_sha256 status outcome evidence_sha256 reason model_sha256 tools_sha256 environment_sha256 wall_limit_ms budget_sha256 usage_sha256"
HEX=re.compile("[0-9a-f]{64}")

def require(ok,msg):
 if not ok:raise ValueError(msg)
def exact(v,fields):
 require(type(v) is dict and set(v)==set(fields.split()),"invalid exact schema")
def sha(v):
 require(type(v) is str and HEX.fullmatch(v) is not None and v!="0"*64,"invalid digest")
 return v
def identity(v):
 catalog.identity(v);return v
def why(v):
 require(type(v) is str and 1<=len(v)<=512 and v.strip() and v.isprintable(),"bounded reason required")
 try:v.encode("utf-8")
 except UnicodeError as e:raise ValueError("invalid reason") from e
 return v
def wire(v):
 return json.dumps(v,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode("utf-8")
def digest(v):return hashlib.sha256(wire(v)).hexdigest()
def parse_json(raw):return receipts.load_json(raw)

def _bind(plan,cat,case_id,group_id):
 p=plans.normalize(plan);report=catalog.evaluate(cat)
 cases={x["id"]:x for x in report["catalog"]["cases"]}
 groups={x["id"]:x for x in report["catalog"]["groups"]}
 require(identity(case_id) in cases and identity(group_id) in groups,"unknown fixed catalog case or group")
 case=cases[case_id];group=groups[group_id]
 require(case_id in group["expected_case_ids"],"case outside fixed group")
 require(case["task_sha256"]==p["task"]["artifact_sha256"] and case["input_sha256"]==p["task"]["initial_info_sha256"] and case["evaluator_sha256"]==p["evaluation"]["artifact_sha256"],"catalog task/input/evaluator mismatch with plan")
 require((p["kind"]=="real")==(case["classification"]=="real_task"),"catalog/plan real-synthetic mismatch")
 cond=group["conditions"]
 model=cond["model"]["sha256"] if cond["model"]["status"]=="KNOWN" else None
 tools=cond["tools"]["permission_sha256"] if cond["tools"]["status"]=="KNOWN" else None
 require(model is None or model==p["common"]["model_sha256"],"catalog model differs from plan")
 require(tools is None or tools==p["common"]["tools_sha256"],"catalog tools differ from plan")
 return p,case,group,report["catalog_sha256"]

def _schedule(data):
 p,case,g,catalog_sha=_bind(data["plan"],data["catalog"],data["case_id"],data["group_id"])
 arms=data["arms"];exact(arms," ".join(ARMS))
 policies={a:{"policy_sha256":sha(arms[a]),**POLICIES[a]} for a in ARMS}
 require(len({x["policy_sha256"] for x in policies.values()})==len(ARMS),"sharing policy hashes must be distinct")
 plan_sha=plans.plan_digest(p)
 # Existing source cells remain intact; all new arms are distinct additional
 # preregistered identities, not retrospective relabelings of prior runs.
 source=plans.trial_matrix(p)
 source_map={(r["axis"],r["seed"],r["lanes"],r["mode"]):r for r in source}
 require(len(p["seeds"])*len(p["lane_counts"])*len(plans.AXES)*5<=MAX_CELLS,"comparison matrix exceeds bound")
 schedule_identity={"version":1,"plan_sha256":plan_sha,"catalog_sha256":catalog_sha,"case_id":case["id"],"group_id":g["id"],
   "policies":policies,"order_algorithm":"sha256-seed-stratified-cyclic-rotation-v1"}
 schedule_sha=digest(schedule_identity)
 blocks=[];cells=[];balance=[]
 cond=g["conditions"]
 for axis in plans.AXES:
  for width in p["lane_counts"]:
   # Within each stratum every arm occupies every position once in five
   # consecutive blocks; residual blocks differ by at most one per position.
   base=sorted(ARMS,key=lambda a:digest([p["execution_order_seed"],axis,width,a]))
   seed_order=sorted(p["seeds"],key=lambda seed:digest([p["execution_order_seed"],axis,width,seed]))
   positions={a:[0]*5 for a in ARMS}
   for i,seed in enumerate(seed_order):
    known_source={m:source_map[(axis,seed,1 if m=="single" else width,m)]["trial_id"] for m in plans.MODES}
    old=source_map[(axis,seed,width,"shared")]
    block_id=digest({"schedule_sha256":schedule_sha,"axis":axis,"lanes":width,"seed":seed})
    rot=i%5;order=base[rot:]+base[:rot]
    budget={"axis":axis,"resource":old["resource"],
      "total_limit":old["resource_limit"] if axis!="fixed_time" else None,
      "per_lane_limit":old["per_lane_limit"],"coordination_limit":old["coordination_limit"],
      "wall_limit_ms":old["resource_limit"] if axis=="fixed_time" else None}
    budget_sha=digest(budget)
    constraints={"model_sha256":p["common"]["model_sha256"],"tools_sha256":p["common"]["tools_sha256"],
      "environment_sha256":p["common"]["environment_sha256"],
      "catalog_model_status":cond["model"]["status"],"catalog_tools_status":cond["tools"]["status"],
      "catalog_budget_status":cond["budget"]["status"],"catalog_budget_contract_sha256":cond["budget"]["contract_sha256"],
      "catalog_budget_plan_binding":"UNVERIFIED",
      "catalog_budget_binding_reason":"catalog budget is a separate declared contract digest; no semantic link to source plan axis budget proven",
      "wall_limit_ms":budget["wall_limit_ms"],
      "wall_constraint_status":"DECLARED" if budget["wall_limit_ms"] is not None else "UNKNOWN",
      "wall_constraint_unknown_reason":None if budget["wall_limit_ms"] is not None else "source plan declares wall limit only for fixed_time axis"}
    blocks.append({"block_id":block_id,"axis":axis,"lanes":width,"seed":seed,"source_trial_ids":known_source,
      "arm_order":order,"budget_sha256":budget_sha,"budget":budget,"constraints":constraints})
    for position,a in enumerate(order):
     positions[a][position]+=1
     cells.append({"trial_id":digest({"block_id":block_id,"arm":a,"policy_sha256":policies[a]["policy_sha256"]}),
       "block_id":block_id,"axis":axis,"lanes":width,"seed":seed,"arm":a,"order_position":position+1,
       "policy":policies[a],"budget":budget,"budget_sha256":budget_sha,"constraints":constraints,
       "workers":old["workers"],"capacity_status":old["capacity_status"]})
   balance.append({"axis":axis,"lanes":width,"positions":positions,"blocks":len(seed_order),
       "max_position_imbalance":max(max(v)-min(v) for v in positions.values())})
 return p,case,g,schedule_identity,schedule_sha,blocks,cells,balance

def _observe(o,cell,schedule_sha,case):
 exact(o,OBS_FIELDS)
 require(sha(o["trial_id"])==cell["trial_id"] and sha(o["schedule_sha256"])==schedule_sha,"foreign schedule/cell observation")
 status=o["status"];require(type(status) is str and status in ("MEASURED","UNKNOWN","NOT_RUN"),"invalid observation status")
 if status=="MEASURED":
  require(case["classification"]!="abstract_semantic" and case["evaluator"]["status"]=="AVAILABLE","unexecutable or evaluator-unavailable case cannot claim measured outcome")
  require(type(o["outcome"]) is str and o["outcome"] in OUTCOMES,"invalid claimed outcome")
  sha(o["evidence_sha256"]);require(o["reason"] is None,"measured outcome cannot have unknown reason")
 else:
  require(o["outcome"] is None and o["evidence_sha256"] is None and o["usage_sha256"] is None,"unmeasured observation cannot assert outcome/usage")
  why(o["reason"])
 for k in ("model_sha256","tools_sha256","environment_sha256"):
  if o[k] is not None:require(sha(o[k])==cell["constraints"][k],"claimed model/tool/environment differs from matched block")
 if o["wall_limit_ms"] is not None:
  require(type(o["wall_limit_ms"]) is int and o["wall_limit_ms"]>0 and o["wall_limit_ms"]==cell["constraints"]["wall_limit_ms"],"claimed wall constraint differs from block")
 if o["budget_sha256"] is not None:require(sha(o["budget_sha256"])==cell["budget_sha256"],"claimed resource budget differs from block")
 if o["usage_sha256"] is not None:sha(o["usage_sha256"])
 return dict(o)

def _summary(rows):
 counts={"expected":len(rows),"missing":0,"not_run":0,"unknown":0,"measured_claimed":0,"successes":0,"failures":0,"timeouts":0,"outcome_counts":{k:0 for k in OUTCOMES},"constraint_measurement_unknown":0}
 for r in rows:
  o=r["observation"]
  if o is None:counts["missing"]+=1
  elif o["status"]=="MEASURED":
   counts["measured_claimed"]+=1;counts["outcome_counts"][o["outcome"]]+=1
   if o["outcome"]=="success":counts["successes"]+=1
   elif o["outcome"]=="timeout":counts["timeouts"]+=1
   else:counts["failures"]+=1
  else:counts[o["status"].lower()]+=1
  if r["constraint_gaps"]:counts["constraint_measurement_unknown"]+=1
 return counts

def audit(data):
 exact(data,"version plan catalog case_id group_id arms observations")
 require(type(data["version"]) is int and data["version"]==1,"invalid version")
 p,case,g,identity_doc,schedule_sha,blocks,cells,balance=_schedule(data)
 by_id={c["trial_id"]:c for c in cells};seen={};outcome_evidence={}
 incoming=data["observations"];require(type(incoming) is list and len(incoming)<=len(cells),"invalid observations")
 for o in incoming:
  exact(o,OBS_FIELDS);tid=sha(o["trial_id"])
  require(tid in by_id and tid not in seen,"unknown or duplicate scheduled trial")
  observed=_observe(o,by_id[tid],schedule_sha,case)
  if observed["status"]=="MEASURED":
   evidence=observed["evidence_sha256"]
   # No signed bundle/leaf schema exists in v1. A single claimed outcome
   # evidence digest cannot be attributed to multiple distinct cells.
   require(evidence not in outcome_evidence,"outcome evidence replay across scheduled trials")
   outcome_evidence[evidence]=tid
  seen[tid]=observed
 rows=[];groups=defaultdict(list)
 for cell in cells:
  o=seen.get(cell["trial_id"]);gaps=[]
  if cell["constraints"]["catalog_model_status"]=="UNKNOWN":gaps.append("catalog_model")
  if cell["constraints"]["catalog_tools_status"]=="UNKNOWN":gaps.append("catalog_tools")
  if cell["constraints"]["catalog_budget_status"]=="UNKNOWN":gaps.append("catalog_budget")
  gaps.append("catalog_budget_plan_binding")
  if cell["constraints"]["wall_constraint_status"]=="UNKNOWN":gaps.append("wall_constraint")
  for key in ("model_sha256","tools_sha256","environment_sha256","wall_limit_ms","budget_sha256","usage_sha256"):
   if o is None or o[key] is None:gaps.append(key)
  if o is None or o["status"]!="MEASURED":gaps.append("outcome")
  row={**cell,"observation":o,"status":"MISSING" if o is None else o["status"],"constraint_gaps":gaps,
       "actual_execution_verified":False}
  rows.append(row);groups[(cell["axis"],cell["lanes"],cell["arm"])].append(row)
 overall=_summary(rows)
 result={"version":1,"schedule_sha256":schedule_sha,"schedule_identity":identity_doc,
   "kind":p["kind"],"catalog_classification":case["classification"],"case_id":case["id"],"group_id":g["id"],
   "blocks":blocks,"balance":balance,"cells":rows,"overall":overall,
   "by_axis_lanes_arm":[{"axis":k[0],"lanes":k[1],"arm":k[2],**_summary(v)} for k,v in sorted(groups.items())],
   "status":"INCOMPLETE" if overall["measured_claimed"]!=overall["expected"] or overall["constraint_measurement_unknown"] else "COMPLETE_DECLARED_UNVERIFIED",
   "comparison_certified":False,"actual_llm_results_verified":False,"causal_superiority_inferred":False,
   "ranking":None,"measurement_basis":"caller-declared outcome and constraints only; no actual usage or wall-clock enforcement independently verified"}
 result["report_sha256"]=digest(result);return result

def main(argv=None):
 p=argparse.ArgumentParser(description=__doc__);p.add_argument("input");args=p.parse_args(argv)
 try:
  with open(args.input,"rb") as f:raw=f.read(MAX_BYTES+1)
  print(wire(audit(parse_json(raw))).decode())
 except (ValueError,OSError,TypeError,RecursionError,OverflowError) as e:
  print("invalid sharing comparison: "+str(e),file=sys.stderr);return 2
 return 0
if __name__=="__main__":raise SystemExit(main())
