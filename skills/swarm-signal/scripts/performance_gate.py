"""Declared local performance screen; never release or certify execution."""
import argparse,hashlib,json,re,sys,math
from fractions import Fraction

SIZES=(4,20,50,100)
METRICS=("cpu_ns","rss_bytes","communication_bytes","wall_ns")
TARGETS={"cpu_ns":80,"rss_bytes":70,"communication_bytes":70}
MAX_VALUE=2**63-1
MAX_BYTES=1024*1024
SHA=re.compile("[0-9a-f]{64}")
def require(ok,msg):
 if not ok:raise ValueError(msg)
def exact(x,k):
 require(type(x) is dict and set(x)==set(k.split()),"invalid exact schema")
def sha(v):
 require(type(v) is str and SHA.fullmatch(v) is not None and v!="0"*64,"invalid nonzero digest");return v
def optsha(v):return None if v is None else sha(v)
def text(v):
 require(type(v) is str and 1<=len(v)<=512 and v.strip() and v.isprintable(),"nonempty bounded text required")
 try:v.encode("utf-8")
 except UnicodeError as e:raise ValueError("invalid UTF8") from e
 return v
def count(v):
 require(type(v) is int and 0<=v<=MAX_VALUE,"invalid integer metric");return v
def wire(x):return json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()
def digest(x):return hashlib.sha256(wire(x)).hexdigest()
def parse_json(raw):
 if type(raw) is str:raw=raw.encode()
 require(type(raw) is bytes and len(raw)<=MAX_BYTES,"input exceeds bound")
 def pairs(items):
  result={}
  for k,v in items:require(k not in result,"duplicate JSON member");result[k]=v
  return result
 def bad(_):raise ValueError("noninteger/nonfinite JSON")
 def integer(s):require(len(s)<=20,"integer overflow");return int(s)
 try:return json.loads(raw.decode("utf-8"),object_pairs_hook=pairs,parse_int=integer,parse_float=bad,parse_constant=bad)
 except (UnicodeError,RecursionError) as e:raise ValueError("invalid JSON") from e

def _path(x):
 exact(x,"requested_backend actual_backend activation implementation_sha256 reason")
 requested=text(x["requested_backend"]);status=x["activation"]
 require(type(status) is str and status in ("ACTIVE","FALLBACK","UNAVAILABLE"),"invalid activation state")
 actual=None if x["actual_backend"] is None else text(x["actual_backend"])
 impl=optsha(x["implementation_sha256"])
 if status=="ACTIVE":require(actual==requested and impl is not None and x["reason"] is None,"active path must match request and artifact")
 elif status=="FALLBACK":require(actual is not None and actual!=requested and impl is not None,"fallback actual backend required");text(x["reason"])
 else:require(actual is None,"unavailable path cannot claim backend");text(x["reason"])
 return dict(x)
def _metrics(v):
 exact(v," ".join(METRICS)+" unknown_reasons")
 reasons=v["unknown_reasons"];require(type(reasons) is dict,"invalid unknown reasons")
 nulls={k for k in METRICS if v[k] is None}
 require(set(reasons)==nulls,"explicit reason for every and only unknown metric")
 for k in METRICS:
  if v[k] is None:text(reasons[k])
  else:
   val=count(v[k])
   if k!="communication_bytes":require(val>0,"known timing/RSS must be positive")
 return v
def _percentile(values):
 values=sorted(values);n=len(values)
 med=Fraction(values[n//2],1) if n%2 else Fraction(values[n//2-1]+values[n//2],2)
 p95=Fraction(values[(95*n+99)//100-1],1)
 return med,p95
def ration(x):return None if x is None else {"numerator":x.numerator,"denominator":x.denominator}

def _case(c):
 exact(c,"logical_lanes baseline_fixture_sha256 candidate_fixture_sha256 baseline_host_sha256 candidate_host_sha256 baseline_output_sha256 candidate_output_sha256 negative_contract_sha256 baseline_negative_passed candidate_negative_passed evidence_sha256 samples")
 size=c["logical_lanes"];require(type(size) is int and size in SIZES,"invalid logical lane count")
 keys=("baseline_fixture_sha256","candidate_fixture_sha256","baseline_host_sha256","candidate_host_sha256","baseline_output_sha256","candidate_output_sha256","negative_contract_sha256","evidence_sha256")
 for k in keys:optsha(c[k])
 for k in ("baseline_negative_passed","candidate_negative_passed"):require(c[k] is None or type(c[k]) is bool,"invalid negative result")
 mismatch=any(c["baseline_"+k+"_sha256"] is not None and c["candidate_"+k+"_sha256"] is not None and c["baseline_"+k+"_sha256"]!=c["candidate_"+k+"_sha256"] for k in ("fixture","host","output")) or c["baseline_negative_passed"] is False or c["candidate_negative_passed"] is False
 complete=all(c[k] is not None for k in keys) and c["baseline_negative_passed"] is True and c["candidate_negative_passed"] is True
 samples=c["samples"];require(type(samples) is list and len(samples)<=100,"invalid paired sample list")
 orders=[]
 for i,s in enumerate(samples,1):
  exact(s,"pair_id order baseline candidate")
  require(type(s["pair_id"]) is int and s["pair_id"]==i,"noncontiguous sample pair IDs")
  require(type(s["order"]) is str and s["order"] in ("baseline_first","candidate_first"),"invalid execution order")
  require(not orders or s["order"]!=orders[-1],"paired order must alternate");orders.append(s["order"])
  _metrics(s["baseline"]);_metrics(s["candidate"])
 measured={};stats={}
 for k in METRICS:
  a=[s["baseline"][k] for s in samples];b=[s["candidate"][k] for s in samples]
  known=len(samples)>=3 and all(v is not None for v in a+b)
  measured[k]=known
  if not known:
   stats[k]={"status":"UNMEASURED","samples":len(samples),"baseline_p50":None,"candidate_p50":None,"baseline_p95":None,"candidate_p95":None}
   continue
  am,ap=_percentile(a);bm,bp=_percentile(b)
  stats[k]={"status":"DECLARED_MEASURED","samples":len(samples),"baseline_p50":ration(am),"candidate_p50":ration(bm),"baseline_p95":ration(ap),"candidate_p95":ration(bp),
     "guard_le_5pct":100*bm<=105*am and 100*bp<=105*ap,
     "primary_target_met":size==100 and k in TARGETS and am>0 and 100*bm<=TARGETS[k]*am}
 return {"logical_lanes":size,"contract_status":"MISMATCH" if mismatch else "MATCHED_DECLARED" if complete else "UNMEASURED",
   "metric_summaries":stats,"all_metrics_measured":all(measured.values()),"paired_samples":len(samples)}
def screen(data):
 exact(data,"version workload_id contract_sha256 scope baseline candidate metric_scopes cases")
 require(type(data["version"]) is int and data["version"]==1,"invalid version")
 text(data["workload_id"]);sha(data["contract_sha256"])
 require(data["scope"]=="LOCAL_SYNTHETIC_LOGICAL","unsupported workload scope")
 baseline=_path(data["baseline"]);candidate=_path(data["candidate"])
 exact(data["metric_scopes"]," ".join(METRICS))
 for v in data["metric_scopes"].values():text(v)
 cases=data["cases"];require(type(cases) is list and len(cases)<=len(SIZES),"invalid case set")
 seen={};hosts=set();evidence=set()
 for c in cases:
  r=_case(c);n=r["logical_lanes"];require(n not in seen,"duplicate logical width");seen[n]=r
  hosts.update(c[k] for k in ("baseline_host_sha256","candidate_host_sha256") if c[k] is not None)
  e=c["evidence_sha256"]
  if e is not None:require(e not in evidence,"evidence digest reused across widths");evidence.add(e)
  for side,path in (("baseline",baseline),("candidate",candidate)):
   if path["activation"]=="UNAVAILABLE":
    require(all(s[side][k] is None for s in c["samples"] for k in METRICS),"unavailable path cannot claim measured samples")
 rows=[seen.get(n,{"logical_lanes":n,"contract_status":"UNMEASURED","all_metrics_measured":False,"metric_summaries":{},"paired_samples":0}) for n in SIZES]
 activated=baseline["activation"]=="ACTIVE" and candidate["activation"]=="ACTIVE"
 matched=all(r["contract_status"]=="MATCHED_DECLARED" for r in rows)
 complete=all(r["all_metrics_measured"] for r in rows)
 small_guard=None
 if all(n in seen and seen[n]["all_metrics_measured"] for n in (4,20)):
  small_guard=all(seen[n]["metric_summaries"][k]["guard_le_5pct"] for n in (4,20) for k in METRICS)
 primary=[]
 if 100 in seen:
  for k in TARGETS:
   if seen[100]["metric_summaries"][k].get("primary_target_met"):primary.append(k)
 if len(hosts)>1 or any(r["contract_status"]=="MISMATCH" for r in rows):status="CONTRACT_NOT_MATCHED"
 elif not activated:status="UNMEASURED"
 elif not matched or not complete:status="INCOMPLETE"
 elif small_guard and primary:status="NUMERIC_TARGET_MET_DECLARED_UNVERIFIED"
 else:status="NUMERIC_TARGET_NOT_MET"
 qualified=primary if status=="NUMERIC_TARGET_MET_DECLARED_UNVERIFIED" else []
 result={"version":1,"input_sha256":digest(data),"workload_id":data["workload_id"],"scope":data["scope"],
  "status":status,"baseline":baseline,"candidate":candidate,"metric_scopes":dict(data["metric_scopes"]),
  "cases":rows,"primary_logical_width":100,"primary_targets_met_declared":primary if activated and 100 in seen and seen[100]["contract_status"]=="MATCHED_DECLARED" else [],
  "small_width_guard_pass":small_guard,"qualified_targets":qualified,
  "cross_width_host_match_declared":len(hosts)==1 and matched,"cross_width_host_match_verified":False,"actual_execution_verified":False,"actual_performance_certified":False,"automatic_release_allowed":False,
  "interpretation":"caller-declared numeric screen for this named workload only; exact output/evidence claims still require independent inspection; no real LLM, general startup, RSS, native acceleration or release claim",
  "tail_note":"nearest-rank P95; n=3 equals maximum; not robust tail evidence"}
 result["report_sha256"]=digest(result);return result

def main(argv=None):
 p=argparse.ArgumentParser(description=__doc__);p.add_argument("input");a=p.parse_args(argv)
 try:
  with open(a.input,"rb") as f:raw=f.read(MAX_BYTES+1)
  print(wire(screen(parse_json(raw))).decode())
 except (ValueError,OSError,TypeError,RecursionError,OverflowError) as e:
  print("invalid performance screen: "+str(e),file=sys.stderr);return 2
 return 0
if __name__=="__main__":raise SystemExit(main())
