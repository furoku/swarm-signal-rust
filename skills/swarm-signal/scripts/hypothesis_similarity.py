"""Typed hypothesis signature comparison, no semantic inference or pruning."""
import argparse,hashlib,json,re,sys
from functools import lru_cache

MAX_BYTES=4*1024*1024
MAX_HYPOTHESES=100
MAX_PRECONDITIONS=32
MAX_EVIDENCE=64
SCOPE=("task_sha256","input_sha256","criterion_sha256","environment_sha256")
FIELDS="id actor surface_text task_sha256 input_sha256 criterion_sha256 environment_sha256 method_id method_sha256 preconditions evidence_sha256 unknown_reason"
ID=re.compile(r"[A-Za-z0-9][A-Za-z0-9._:@/-]{0,127}")
SHA=re.compile(r"[0-9a-f]{64}")
def require(ok,msg):
 if not ok:raise ValueError(msg)
def exact(v,fields):
 require(type(v) is dict and set(v)==set(fields.split()),"invalid exact schema")
def ident(v):
 require(type(v) is str and ID.fullmatch(v) is not None,"invalid bounded ASCII identity")
 return v
def sha(v):
 require(type(v) is str and SHA.fullmatch(v) is not None and v!="0"*64,"invalid nonzero SHA256")
 return v
def optional(fn,v):return None if v is None else fn(v)
def text(v,limit=512,allow_empty=False):
 require(type(v) is str and len(v)<=limit and (allow_empty or bool(v.strip())) and (v=="" or v.isprintable()),"invalid bounded text")
 try:v.encode("utf-8")
 except UnicodeError as e:raise ValueError("invalid Unicode") from e
 return v
def wire(x):return json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode("utf-8")
def digest(x):return hashlib.sha256(wire(x)).hexdigest()
def parse_json(raw):
 if type(raw) is str:
  try:raw=raw.encode("utf-8")
  except UnicodeError as e:raise ValueError("invalid UTF8") from e
 require(type(raw) is bytes and len(raw)<=MAX_BYTES,"invalid bounded JSON")
 def pairs(items):
  out={}
  for k,v in items:require(k not in out,"duplicate JSON member");out[k]=v
  return out
 def number(s):
  require(len(s)<=20,"integer overflow");n=int(s);require(abs(n)<2**63,"integer overflow");return n
 def bad(s):raise ValueError("noninteger or nonfinite JSON")
 try:
  value=json.loads(raw.decode("utf-8"),object_pairs_hook=pairs,parse_int=number,parse_float=bad,parse_constant=bad)
  stack=[(value,0)];nodes=0
  while stack:
   x,d=stack.pop();nodes+=1;require(d<=16 and nodes<=100000,"JSON structure exceeds bound")
   if type(x) is dict:stack.extend((v,d+1) for v in x.values())
   elif type(x) is list:stack.extend((v,d+1) for v in x)
  return value
 except (UnicodeError,RecursionError) as e:raise ValueError("invalid JSON") from e

def _condition_set(v):
 if v is None:return None
 require(type(v) is list and len(v)<=MAX_PRECONDITIONS,"invalid precondition set")
 pairs=[]
 for item in v:
  exact(item,"name value")
  pairs.append((text(item["name"],128),text(item["value"],512,True)))
 require(len(set(pairs))==len(pairs),"duplicate exact precondition")
 return [{"name":k,"value":v} for k,v in sorted(pairs)]
def _evidence_set(v):
 if v is None:return None
 require(type(v) is list and len(v)<=MAX_EVIDENCE,"invalid evidence set")
 out=[sha(x) for x in v];require(len(set(out))==len(out),"duplicate evidence digest")
 return sorted(out)
def normalize(item):
 exact(item,FIELDS)
 out={"id":ident(item["id"]),"actor":ident(item["actor"]),
   "surface_text":optional(lambda v:text(v,2000),item["surface_text"])}
 for k in SCOPE:out[k]=optional(sha,item[k])
 out["method_id"]=optional(ident,item["method_id"])
 out["method_sha256"]=optional(sha,item["method_sha256"])
 out["preconditions"]=_condition_set(item["preconditions"])
 out["evidence_sha256"]=_evidence_set(item["evidence_sha256"])
 unknown=[k for k,v in out.items() if v is None]
 if unknown:out["unknown_reason"]=text(item["unknown_reason"])
 else:
  require(item["unknown_reason"] is None,"known fields cannot assert unknown reason")
  out["unknown_reason"]=None
 return out

def _equality(a,b):
 return "UNKNOWN" if a is None or b is None else "EXACT" if a==b else "DISTINCT"
def _combine(states):
 return "DISTINCT" if "DISTINCT" in states else "UNKNOWN" if "UNKNOWN" in states else "EXACT"
def _overlap_signature(a,b):
 shared=sorted(set(a)&set(b));union=len(a)+len(b)-len(shared)
 return len(shared),union,digest(shared)

def _evidence(a,b,overlap):
 if a is None or b is None:
  return {"status":"UNKNOWN","intersection":None,"union":None,"jaccard":None,"intersection_sha256":None}
 count,union,signature=overlap(tuple(a),tuple(b))
 return {"status":"KNOWN" if union else "NO_EVIDENCE","intersection":count,"union":union,
    "jaccard":{"numerator":count,"denominator":union} if union else None,"intersection_sha256":signature}

def _pair(a,b,overlap):
 scope={k:_equality(a[k],b[k]) for k in SCOPE}
 methods={k:_equality(a[k],b[k]) for k in ("method_id","method_sha256")}
 scope_status=_combine(list(scope.values()));method_status=_combine(list(methods.values()))
 precondition_status=_equality(a["preconditions"],b["preconditions"])
 relation=_combine([scope_status,method_status,precondition_status])
 relation={"EXACT":"EXACT_DECLARED_SIGNATURE","DISTINCT":"DISTINCT_DECLARED_SIGNATURE","UNKNOWN":"UNKNOWN"}[relation]
 surface=None if a["surface_text"] is None or b["surface_text"] is None else a["surface_text"]==b["surface_text"]
 return {"left_id":a["id"],"right_id":b["id"],"scope_fields":scope,"scope_status":scope_status,
    "method_fields":methods,"method_status":method_status,"precondition_status":precondition_status,
    "typed_relation":relation,"surface_text_equal":surface,"evidence_overlap":_evidence(a["evidence_sha256"],b["evidence_sha256"],overlap),
    "automatic_grouping_allowed":False,"automatic_pruning_allowed":False}

def audit(data):
 exact(data,"version hypotheses")
 require(type(data["version"]) is int and data["version"]==1,"invalid version")
 raw=data["hypotheses"];require(type(raw) is list and len(raw)<=MAX_HYPOTHESES,"invalid bounded hypothesis list")
 items=[normalize(x) for x in raw];items.sort(key=lambda x:x["id"])
 require(len({x["id"] for x in items})==len(items),"duplicate hypothesis identity")
 # Per-audit bounded immutable signature cache; no retained history or aliases.
 overlap=lru_cache(maxsize=128)(_overlap_signature)
 pairs=[_pair(a,b,overlap) for i,a in enumerate(items) for b in items[i+1:]]
 counts={k:sum(p["typed_relation"]==k for p in pairs) for k in ("EXACT_DECLARED_SIGNATURE","DISTINCT_DECLARED_SIGNATURE","UNKNOWN")}
 result={"version":1,"input_sha256":digest({"version":1,"hypotheses":items}),
    "hypotheses":items,"hypothesis_count":len(items),"pair_count":len(pairs),"overlap_representation":"canonical-sorted-intersection-sha256-v1","typed_relation_counts":counts,"pairs":pairs,
    "automatic_grouping_allowed":False,"automatic_pruning_allowed":False,"comparison_certified":False,
    "proof_scope":"exact equality of caller-declared typed signatures only; no semantic equivalence, evidence provenance, independent quality or authority inference"}
 result["report_sha256"]=digest(result);return result

def main(argv=None):
 p=argparse.ArgumentParser(description=__doc__);p.add_argument("input");args=p.parse_args(argv)
 try:
  with open(args.input,"rb") as f:raw=f.read(MAX_BYTES+1)
  print(wire(audit(parse_json(raw))).decode())
 except (ValueError,OSError,TypeError,RecursionError,OverflowError) as e:
  print("invalid hypothesis comparison: "+str(e),file=sys.stderr);return 2
 return 0
if __name__=="__main__":raise SystemExit(main())
