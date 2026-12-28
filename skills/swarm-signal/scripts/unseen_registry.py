"""Read-only registry for matched unseen-case sharing schedules; no empirical claim."""
import argparse,hashlib,json,re,sys
from collections import defaultdict
import sharing_comparison as share
import evaluation_catalog as catalog
import real_trial_plan as plans
import factor_contrast as contrast

MAX_BYTES=16*1024*1024
MAX_SCHEDULES=128
MAX_CELLS=100000
SHA=re.compile(r"[0-9a-f]{64}")
def require(ok,msg):
 if not ok:raise ValueError(msg)
def exact(v,fields):
 require(type(v) is dict and set(v)==set(fields.split()),"invalid exact registry schema")
def sha(v):
 require(type(v) is str and SHA.fullmatch(v) is not None and v!="0"*64,"invalid nonzero digest")
 return v
def wire(v):return share.wire(v)
def digest(v):return hashlib.sha256(wire(v)).hexdigest()
def parse_json(raw):return share.parse_json(raw)

def context_sha(schedule_sha,block):
 """Declared exact block context identity for optional v33 factor claims."""
 return digest({"schedule_sha256":schedule_sha,"block_id":block["block_id"],"axis":block["axis"],
                "lanes":block["lanes"],"seed":block["seed"],"budget_sha256":block["budget_sha256"],
                "constraints":block["constraints"],"source_trial_ids":block["source_trial_ids"]})

def _catalog_disclosed(cat):
 # Existing catalog validator verifies internal split constraints. Reuse its
 # exact digest inventory for the cross-catalog boundary too.
 disclosed=set(cat["disclosed_input_sha256"])
 for case in cat["cases"]:
  if case["split"]=="development":disclosed.update(catalog._content_digests(case))
 for g in cat["groups"]:disclosed.update(catalog._content_digests(g["conditions"]))
 cases={c["id"]:c for c in cat["cases"]}
 for obs in cat["observations"]:
  if cases[obs["case_id"]]["split"]=="development" and obs["evidence_sha256"] is not None:disclosed.add(obs["evidence_sha256"])
 return disclosed

def _context(plan,case,group,block,report):
 # Across cases, task/hypothesis bytes appropriately differ. Aggregate only
 # the same declared policy, budget axis/caps, evaluator/metric contract,
 # common model/tools/environment/selection/stop and catalog conditions.
 return {"axis":block["axis"],"lanes":block["lanes"],"kind":plan["kind"],
    "classification":case["classification"],"difficulty":case["difficulty"]["level"],
    "budget":block["budget"],"budget_sha256":block["budget_sha256"],
    "constraints":block["constraints"],"policy_hashes":{a:x["policy_sha256"] for a,x in report["schedule_identity"]["policies"].items()},
    "common":{k:v for k,v in plan["common"].items() if k!="hypotheses_sha256"},
    "trust":dict(plan["trust"]),"evaluation":dict(plan["evaluation"]),
    "metric":plan["metrics"],"catalog_metric":group["conditions"]["metric"],
    "catalog_conditions_sha256":group["conditions"]["conditions_sha256"]}

def _range(cell):
 o=cell["observation"]
 if o is None or o["status"]!="MEASURED":return 0,1
 return (1,1) if o["outcome"]=="success" else (0,0)

def _cohort(context,blocks):
 n=len(blocks)
 arms={};paired={}
 for arm in share.ARMS:
  low=high=measured=successes=0;counts={"missing":0,"not_run":0,"unknown":0,"measured_claimed":0}
  outcomes={k:0 for k in share.OUTCOMES}
  for b in blocks:
   cell=b["cells"][arm];l,h=_range(cell);low+=l;high+=h
   o=cell["observation"]
   if o is None:counts["missing"]+=1
   elif o["status"]=="MEASURED":
    counts["measured_claimed"]+=1;outcomes[o["outcome"]]+=1;measured+=1;successes+=o["outcome"]=="success"
   else:counts[o["status"].lower()]+=1
  arms[arm]={"expected":n,**counts,"claimed_outcomes":outcomes,
      "declared_success_count_bounds":[low,high],"actual_success_count_bounds":[0,n]}
  if arm!="none":
   lo=hi=both=0
   for b in blocks:
    a=b["cells"][arm];ref=b["cells"]["none"];al,ah=_range(a);rl,rh=_range(ref)
    lo+=al-rh;hi+=ah-rl
    both+=a["status"]=="MEASURED" and ref["status"]=="MEASURED"
   paired[arm]={"matched_blocks":n,"both_claimed_blocks":both,
      "declared_success_count_difference_bounds":[lo,hi],"actual_difference_bounds":[-n,n]}
 return {"cohort_sha256":digest(context),"axis":context["axis"],"lanes":context["lanes"],"context":context,
    "matched_blocks":n,"block_ids":[b["block_id"] for b in blocks],
    "schedule_ids":sorted({b["schedule_sha256"] for b in blocks}),"arms":arms,"paired_vs_none":paired,
    "comparison_certified":False,"actual_execution_verified":False}

def audit(data):
 exact(data,"version schedules contrast_claims")
 require(type(data["version"]) is int and data["version"]==1,"invalid registry version")
 schedules=data["schedules"];require(type(schedules) is list and 1<=len(schedules)<=MAX_SCHEDULES,"invalid schedule registry")
 seen_schedules={};subject_owner={};all_subjects=set();disclosed=set();isolated_copy_owners=defaultdict(set);prior_catalog_evidence=set();evidence_owner={};total=0
 registry=[];contexts={};cohort_blocks=defaultdict(list);all_cells=[]
 for supplied in schedules:
  # The authoritative v29 implementation regenerates exact schedule and
  # validates observations, including within-schedule outcome replay.
  r=share.audit(supplied);sid=sha(r["schedule_sha256"])
  require(sid not in seen_schedules,"duplicate schedule identity")
  p=plans.normalize(supplied["plan"])
  cat=supplied["catalog"]
  case=next(x for x in cat["cases"] if x["id"]==r["case_id"])
  g=next(x for x in cat["groups"] if x["id"]==r["group_id"])
  require(case["split"]=="holdout","registry accepts unseen/holdout case declarations only")
  subject={sha(case["task_sha256"]),sha(case["input_sha256"]),sha(p["task"]["holdout_sha256"])}
  if case["artifact_sha256"] is not None:subject.add(sha(case["artifact_sha256"]))
  for h in subject:
   require(h not in subject_owner,"holdout subject identity reused across schedules")
   subject_owner[h]=sid
  all_subjects.update(subject);disclosed.update(_catalog_disclosed(cat))
  isolated_copy_owners[sha(p["task"]["isolated_copy_sha256"])].add(sid)
  prior_catalog_evidence.update(o["evidence_sha256"] for o in cat["observations"] if o["evidence_sha256"] is not None)
  total+=len(r["cells"]);require(total<=MAX_CELLS,"registry cell bound exceeded")
  blocks={b["block_id"]:b for b in r["blocks"]}
  block_cells=defaultdict(dict)
  for c in r["cells"]:
   o=c["observation"]
   if o is not None and o["status"]=="MEASURED":
    e=sha(o["evidence_sha256"])
    require(e not in evidence_owner,"outcome evidence replay across registry cases")
    evidence_owner[e]=c["trial_id"]
    # Declared holdout outcome evidence must not be a future selected
    # subject, disclosure, or development case identity (checked at end).
   require(c["arm"] not in block_cells[c["block_id"]],"duplicate matched arm")
   block_cells[c["block_id"]][c["arm"]]=c
   all_cells.append({"schedule_sha256":sid,"case_id":case["id"],"block_id":c["block_id"],"axis":c["axis"],"lanes":c["lanes"],
       "arm":c["arm"],"trial_id":c["trial_id"],"status":c["status"],
       "outcome":None if o is None else o["outcome"],"evidence_sha256":None if o is None else o["evidence_sha256"],
       "constraint_gaps":c["constraint_gaps"],"actual_execution_verified":False})
  for bid,b in blocks.items():
   bc=block_cells[bid];require(set(bc)==set(share.ARMS),"incomplete scheduled matched block")
   context=_context(p,case,g,b,r);key=digest(context)
   if key in contexts:require(contexts[key]==context,"context digest collision")
   contexts[key]=context;cohort_blocks[key].append({"schedule_sha256":sid,"block_id":bid,"cells":bc})
  seen_schedules[sid]=(p,r,blocks)
  registry.append({"schedule_sha256":sid,"plan_sha256":plans.plan_digest(p),"catalog_sha256":r["schedule_identity"]["catalog_sha256"],
       "case_id":case["id"],"group_id":g["id"],"task_sha256":case["task_sha256"],"input_sha256":case["input_sha256"],
       "artifact_sha256":case["artifact_sha256"],"holdout_sha256":p["task"]["holdout_sha256"],
       "holdout_identity_independently_verified":False,"expected_cells":len(r["cells"])})
 require(not all_subjects&disclosed,"selected holdout identity appears in disclosed development/condition inventory")
 # An isolated copy is disclosed within its own authorized schedule, not
 # necessarily to another. Cross-schedule reuse of a selected subject as
 # another plan's isolated copy is a disclosure collision, irrespective of order.
 for subject,owner in subject_owner.items():
  require(not (isolated_copy_owners.get(subject,set())-{owner}),"selected holdout subject reused as another schedule isolated copy")
 require(not all_subjects&set(evidence_owner),"selected holdout identity reused as outcome evidence")
 require(not prior_catalog_evidence&set(evidence_owner),"prior catalog outcome evidence replayed as new registry trial")
 # Optional v33 claims must refer to one exact matched block, never a
 # cross-axis pair. Existing factor classifier owns declared change logic.
 factor_rows=[];factor_keys=set()
 claims=data["contrast_claims"];require(type(claims) is list and len(claims)<=MAX_CELLS,"invalid contrast claim list")
 for claim in claims:
  exact(claim,"schedule_sha256 block_id left_arm right_arm left right")
  sid=sha(claim["schedule_sha256"]);bid=sha(claim["block_id"])
  require(sid in seen_schedules,"foreign contrast schedule")
  p,r,blocks=seen_schedules[sid];require(bid in blocks,"foreign contrast block")
  a,b=claim["left_arm"],claim["right_arm"]
  require(type(a) is str and type(b) is str and a in share.ARMS and b in share.ARMS and a!=b,"invalid factor arms")
  key=(sid,bid,*sorted((a,b)));require(key not in factor_keys,"duplicate factor contrast");factor_keys.add(key)
  ctx=context_sha(sid,blocks[bid])
  # classify validates exact factor schema, engine and digests before use.
  result=contrast.classify(claim["left"],claim["right"])
  for side,arm in (("left",a),("right",b)):
   x=claim[side]
   require(x["algorithm_sha256"]==r["schedule_identity"]["policies"][arm]["policy_sha256"],"factor algorithm not bound to registered policy")
   require(x["context_sha256"]==ctx and x["hypothesis_sha256"]==p["common"]["hypotheses_sha256"],"factor context/hypothesis not bound to block")
   require(x["model_sha256"] is None or x["model_sha256"]==p["common"]["model_sha256"],"factor model differs from source declaration")
  factor_rows.append({"schedule_sha256":sid,"block_id":bid,"axis":blocks[bid]["axis"],"left_arm":a,"right_arm":b,"result":result})
 registry.sort(key=lambda x:x["schedule_sha256"]);all_cells.sort(key=lambda x:(x["schedule_sha256"],x["trial_id"]))
 factor_rows.sort(key=lambda x:(x["schedule_sha256"],x["block_id"],x["left_arm"],x["right_arm"]))
 cohorts=[]
 for key in sorted(contexts):
  rows=sorted(cohort_blocks[key],key=lambda x:(x["schedule_sha256"],x["block_id"]))
  cohorts.append(_cohort(contexts[key],rows))
 result={"version":1,"registry_sha256":digest(registry),"registry":registry,"cohorts":cohorts,"cells":all_cells,
    "factor_contrasts":factor_rows,"status":"INCOMPLETE" if any(c["status"]!="MEASURED" or c["constraint_gaps"] for c in all_cells) else "COMPLETE_DECLARED_UNVERIFIED","comparison_certified":False,"ranking":None,
    "actual_execution_verified":False,"real_llm_results_verified":False,"holdout_isolation_verified":False,
    "causal_superiority_inferred":False,
    "scope":"supplied unseen-case declarations only; fixed axes not pooled; claimed count intervals conditional on claims, actual outcomes unknown over all planned cells; unprovided entire schedules are outside this registry"}
 result["report_sha256"]=digest(result);return result

def main(argv=None):
 p=argparse.ArgumentParser(description=__doc__);p.add_argument("input");a=p.parse_args(argv)
 try:
  with open(a.input,"rb") as f:raw=f.read(MAX_BYTES+1)
  print(wire(audit(parse_json(raw))).decode())
 except (ValueError,OSError,TypeError,RecursionError,OverflowError) as e:
  print("invalid unseen registry: "+str(e),file=sys.stderr);return 2
 return 0
if __name__=="__main__":raise SystemExit(main())
