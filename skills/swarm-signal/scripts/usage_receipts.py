"""v14 usage measurement receipts. Local input only; no execution or certification."""
import hashlib
import json
import re
import sys
from collections import defaultdict

MAX_VALUE=2**63-1
MAX_ATTEMPTS=10000
MAX_BYTES=16*1024*1024
PHASES=("exploration","verification","coordination")
TOKENS=("input_total","cached_input","output_total","total_tokens")
DURATIONS=("active_ns","waiting_ns")
# Frozen allowlist; no exchange rates or conversion. Test currency XTS allowed
# for synthetic fixtures only, no-currency XXX cannot express paid cost.
CURRENCIES=set("AED AFN ALL AMD ANG AOA ARS AUD AWG AZN BAM BBD BDT BGN BHD BIF BMD BND BOB BOV BRL BSD BTN BWP BYN BZD CAD CDF CHE CHF CHW CLF CLP CNY COP COU CRC CUP CVE CZK DJF DKK DOP DZD EGP ERN ETB EUR FJD FKP GBP GEL GHS GIP GMD GNF GTQ GYD HKD HNL HTG HUF IDR ILS INR IQD IRR ISK JMD JOD JPY KES KGS KHR KMF KPW KRW KWD KYD KZT LAK LBP LKR LRD LSL LYD MAD MDL MGA MKD MMK MNT MOP MRU MUR MVR MWK MXN MXV MYR MZN NAD NGN NIO NOK NPR NZD OMR PAB PEN PGK PHP PKR PLN PYG QAR RON RSD RUB RWF SAR SBD SCR SDG SEK SGD SHP SLE SOS SRD SSP STN SVC SYP SZL THB TJS TMT TND TOP TRY TTD TWD TZS UAH UGX USD USN UYI UYU UYW UZS VED VES VND VUV WST XAF XAG XAU XBA XBB XBC XBD XCD XCG XDR XOF XPD XPF XPT XSU XTS XUA YER ZAR ZMW ZWG".split())

def need(ok,msg):
 if not ok: raise ValueError(msg)
# Validation primitives are on every receipt's hot path. Use precompiled
# patterns and cached fixed schemas, and construct error messages only on error.
_ID_RE=re.compile(r"[A-Za-z0-9][A-Za-z0-9._:@/-]{0,199}")
_SHA_RE=re.compile("[a-f0-9]{64}")
_ZERO_SHA="0"*64
_SCHEMAS={keys:frozenset(keys.split()) for keys in (
 "value reason",
 "version kind plan_sha256 run_sha256 expected observations run_timing",
 "attempt_id scope model provider lane phase retry retry_of request_id",
 "clock_id start_ns end_ns evidence_sha256",
 "clock_id start_ns end_ns evidence_sha256 active_ns waiting_ns",
 "attempt_id plan_sha256 run_sha256 state",
 "attempt_id plan_sha256 run_sha256 state measurement_kind evidence_sha256 receipt_id request_id tokens cost timing",
 " ".join(TOKENS),"minor_units currency reason")}
def obj(x,keys,path):
 schema=_SCHEMAS.get(keys)
 if schema is None:schema=frozenset(keys.split())
 if type(x) is not dict or x.keys()!=schema:raise ValueError(f"{path}: unknown or missing fields")
 return x
def integer(x,path):
 if type(x) is not int or not 0<=x<=MAX_VALUE:raise ValueError(f"{path}: invalid integer")
 return x
def ident(x,path):
 if type(x) is not str or _ID_RE.fullmatch(x) is None:raise ValueError(f"{path}: invalid identity")
 return x
def optional_id(x,path):return None if x is None else ident(x,path)
def sha(x,path):
 if type(x) is not str or x==_ZERO_SHA or _SHA_RE.fullmatch(x) is None:raise ValueError(f"{path}: invalid digest")
 return x
def choice(x,options,path):
 if type(x) is not str or x not in options:raise ValueError(f"{path}: invalid choice")
 return x
def text(x,path):
 if type(x) is not str or not 1<=len(x)<=512 or x.strip()!=x or not x.isprintable():
  raise ValueError(f"{path}: unknown reason required")
 try:x.encode("utf-8")
 except UnicodeError as e:raise ValueError(f"{path}: invalid Unicode") from e
 return x
def counter(x,path):
 obj(x,"value reason",path)
 if x["value"] is None:return {"value":None,"reason":text(x["reason"],path)}
 if x["reason"] is not None:raise ValueError(f"{path}: known counter cannot include unknown reason")
 return {"value":integer(x["value"],path),"reason":None}
def val(x):return x["value"]
def add(a,b):
 return integer(a+b,"sum overflow")
_CANONICAL_ENCODER=json.JSONEncoder(sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False)
def wire(x):
 return _CANONICAL_ENCODER.encode(x).encode("utf-8")
def digest(x):return hashlib.sha256(wire(x)).hexdigest()
def load_json(raw):
 def pairs(items):
  result={}
  for k,v in items:
   if k in result:raise ValueError("duplicate JSON member")
   result[k]=v
  return result
 def bad(v):raise ValueError(f"nonfinite JSON constant: {v}")
 need(type(raw) in (str,bytes,bytearray) and len(raw)<=MAX_BYTES,"invalid raw input size")
 try:return json.loads(raw,object_pairs_hook=pairs,parse_constant=bad)
 except (UnicodeError,RecursionError) as e:raise ValueError("invalid JSON") from e

def time_values(x,run=False):
 fields="clock_id start_ns end_ns evidence_sha256"+("" if run else " active_ns waiting_ns")
 obj(x,fields,"timing")
 fields=("start_ns","end_ns")+(() if run else DURATIONS)
 t={k:counter(x[k],"timing."+k) for k in fields}
 t["clock_id"]=optional_id(x["clock_id"],"timing.clock_id")
 known=any(val(v) is not None for k,v in t.items() if k in fields)
 t["evidence_sha256"]=sha(x["evidence_sha256"],"timing.evidence_sha256") if x["evidence_sha256"] is not None else None
 need(not known or t["evidence_sha256"] is not None,"known timing requires evidence")
 subtotal=0 if run else add(val(t["active_ns"]) or 0,val(t["waiting_ns"]) or 0)
 s,e=val(t["start_ns"]),val(t["end_ns"])
 need((s is None)==(e is None),"interval endpoints must be jointly known or unknown")
 if s is not None:
  need(t["clock_id"] is not None and s<=e,"invalid monotonic interval")
  if not run:
   need(subtotal<=e-s,"active/waiting exceeds interval")
 else:
  need(t["clock_id"] is None,"unknown endpoints must not assert clock")
 return t

def _normalize(p):
 obj(p,"version kind plan_sha256 run_sha256 expected observations run_timing","input")
 need(type(p["version"]) is int and p["version"]==1,"unknown version")
 result={"version":1,"kind":choice(p["kind"],("real","synthetic"),"kind"),
 "plan_sha256":sha(p["plan_sha256"],"plan_sha256"),"run_sha256":sha(p["run_sha256"],"run_sha256")}
 plan,result_run=result["plan_sha256"],result["run_sha256"]
 ex=p["expected"];ox=p["observations"]
 need(type(ex) is list and 1<=len(ex)<=MAX_ATTEMPTS,"expected: size")
 need(type(ox) is list and len(ox)<=MAX_ATTEMPTS*2,"observations: size")
 expected={};requests={}
 def reserve_request(provider,request_id,attempt):
  if request_id is None:return
  key=(provider,request_id);need(requests.get(key,attempt)==attempt,"provider request reused across attempts");requests[key]=attempt
 for x in ex:
  obj(x,"attempt_id scope model provider lane phase retry retry_of request_id","expected")
  a={k:ident(x[k],k) for k in ("attempt_id","scope","model","provider","lane")}
  a.update(phase=choice(x["phase"],PHASES,"phase"),retry=integer(x["retry"],"retry"),retry_of=optional_id(x["retry_of"],"retry_of"),request_id=optional_id(x["request_id"],"request_id"))
  need(a["attempt_id"] not in expected,"duplicate expected attempt")
  reserve_request(a["provider"],a["request_id"],a["attempt_id"])
  expected[a["attempt_id"]]=a
 children=set()
 for a in expected.values():
  if a["retry"]==0:need(a["retry_of"] is None,"root retry_of must be null")
  else:
   b=expected.get(a["retry_of"]);need(b is not None and b["retry"]+1==a["retry"],"retry predecessor mismatch")
   need(all(a[k]==b[k] for k in ("scope","model","provider","lane","phase")),"retry different context")
   need(a["retry_of"] not in children,"ambiguous duplicate retry successor");children.add(a["retry_of"])
 result["run_timing"]=time_values(p["run_timing"],True)
 observations={};receipts=set()
 for x in ox:
  need(type(x) is dict and x.get("state") in ("terminal","pending"),"unknown observation state")
  state=x["state"];base="attempt_id plan_sha256 run_sha256 state"
  obj(x,base if state=="pending" else base+" measurement_kind evidence_sha256 receipt_id request_id tokens cost timing","observation")
  attempt=ident(x["attempt_id"],"attempt_id")
  need(attempt in expected,"unexpected attempt")
  need(sha(x["plan_sha256"],"plan_sha256")==plan and sha(x["run_sha256"],"run_sha256")==result_run,"foreign plan/run")
  r={"attempt_id":attempt,"plan_sha256":plan,"run_sha256":result_run,"state":state}
  if state=="terminal":
   a=expected[attempt]
   kind=choice(x["measurement_kind"],("synthetic",) if result["kind"]=="synthetic" else ("host_receipt","provider_receipt","local_timing"),"measurement_kind")
   r.update(measurement_kind=kind,evidence_sha256=sha(x["evidence_sha256"],"evidence_sha256"),receipt_id=optional_id(x["receipt_id"],"receipt_id"),request_id=optional_id(x["request_id"],"request_id"))
   need(a["request_id"] is None or r["request_id"]==a["request_id"],"request ID mismatch")
   reserve_request(a["provider"],r["request_id"],attempt)
   obj(x["tokens"]," ".join(TOKENS),"tokens")
   r["tokens"]={k:counter(x["tokens"][k],"tokens."+k) for k in TOKENS}
   i,c,o,t=(val(r["tokens"][k]) for k in TOKENS)
   if i is not None and c is not None:need(c<=i,"cached input exceeds total input")
   lower=add(i if i is not None else (c or 0),o or 0)
   if t is not None:
    need(t>=lower,"total below known component subtotal")
    if i is not None and o is not None:need(t==lower,"inconsistent token total")
   cost=obj(x["cost"],"minor_units currency reason","cost")
   currency=cost["currency"]
   need(currency is None or type(currency) is str and currency in CURRENCIES and (currency!="XTS" or result["kind"]=="synthetic"),"invalid currency")
   if cost["minor_units"] is None:r["cost"]={"minor_units":None,"currency":currency,"reason":text(cost["reason"],"cost.reason")}
   else:
    need(currency is not None and cost["reason"] is None,"known cost requires currency and no unknown reason")
    r["cost"]={"minor_units":integer(cost["minor_units"],"cost"),"currency":currency,"reason":None}
   if kind=="local_timing":need(all(val(v) is None for v in r["tokens"].values()) and r["cost"]["minor_units"] is None,"local timing cannot attest token/price measurements")
   r["timing"]=time_values(x["timing"])
   rt=result["run_timing"];at=r["timing"]
   if val(rt["start_ns"]) is not None and val(at["start_ns"]) is not None and rt["clock_id"]==at["clock_id"]:
    need(val(rt["start_ns"])<=val(at["start_ns"])<=val(at["end_ns"])<=val(rt["end_ns"]),"attempt interval outside run")
  if attempt in observations:
   need(wire(r)==wire(observations[attempt]),"conflicting duplicate observation")
   continue
  if state=="terminal" and r["receipt_id"] is not None:
   key=(expected[attempt]["provider"],r["receipt_id"])
   need(key not in receipts,"receipt reused across attempts");receipts.add(key)
  observations[attempt]=r
 result["expected"]=[expected[k] for k in sorted(expected)]
 result["observations"]=[observations[k] for k in sorted(observations)]
 return result,expected,observations

# Normalization has already validated all individual nonnegative counters.
# Precompute one contribution per attempt, reused by overlapping groups.
_SUM_FIELDS=TOKENS+DURATIONS
def _contributions(expected,observations):
 result={}
 for k,a in expected.items():
  r=observations.get(k);retry=bool(a["retry"])
  if r is None or r["state"]=="pending":
   absent="missing" if r is None else "pending"
   result[k]=(retry,absent,(),None,"unknown_currency",absent)
   continue
  tokens=r["tokens"];timing=r["timing"]
  i,c,o,t=(tokens[k]["value"] for k in TOKENS)
  lower=(i if i is not None else c or 0)+(o or 0)
  if t is None and i is not None and o is not None:t=lower
  values=(i,c,o,t,timing["active_ns"]["value"],timing["waiting_ns"]["value"])
  fields=(tokens["input_total"],tokens["cached_input"],tokens["output_total"],tokens["total_tokens"],timing["active_ns"],timing["waiting_ns"])
  bounds=(c or 0,0,0,lower,0,0)
  # Reason None indicates known, including actual zero.
  entries=tuple((value,None) if value is not None else (bounds[index],fields[index]["reason"]) for index,value in enumerate(values))
  cost=r["cost"]
  result[k]=(retry,None,entries,cost["minor_units"],cost["currency"] or "unknown_currency",cost["reason"])
 return result

def _summary(identities, contributions):
 totals=[0]*6;known=[0]*6;reasons=[defaultdict(int) for _ in range(6)]
 currencies=defaultdict(int);currency_unknown=defaultdict(int);cost_reasons=defaultdict(int)
 unknown_cost=known_cost=missing=pending=terminal=retries=terminal_retries=0
 for k in identities:
  retry,absent,entries,price,currency,cost_reason=contributions[k]
  retries+=retry
  if absent:
   missing+=absent=="missing";pending+=absent=="pending"
   for bucket in reasons:bucket[absent]+=1
  else:
   terminal+=1;terminal_retries+=retry
   for index,(subtotal,reason) in enumerate(entries):
    totals[index]+=subtotal
    if reason is None:known[index]+=1
    else:reasons[index][reason]+=1
  if price is None:
   unknown_cost+=1;currency_unknown[currency]+=1;cost_reasons[cost_reason]+=1
  else:
   known_cost+=1;currencies[currency]+=price
 # The summands are nonnegative validated integers, so testing final
 # subtotal is equivalent to testing each monotonic addition for overflow.
 for total in totals:integer(total,"sum overflow")
 for total in currencies.values():integer(total,"sum overflow")
 n=len(identities)
 def stats(index):
  return {"known_subtotal_lower_bound":totals[index],"actual_total":totals[index] if known[index]==n else None,
   "known_attempts":known[index],"unknown_attempts":n-known[index],"unknown_reasons":dict(reasons[index])}
 return {"attempts":n,"terminal":terminal,"missing":missing,"pending":pending,"retries":retries,"terminal_retries":terminal_retries,
 "tokens":{k:stats(index) for index,k in enumerate(TOKENS)},"timing":{k:stats(index+4) for index,k in enumerate(DURATIONS)},
 "cost":{"known_subtotals":dict(currencies),"actual_totals_by_currency":dict(currencies) if unknown_cost==0 else None,
 "known_attempts":known_cost,"unknown_attempts":unknown_cost,"unknown_by_currency":dict(currency_unknown),"unknown_reasons":dict(cost_reasons)}}

def aggregate(p):
 normalized,expected,observations=_normalize(p)
 groups=defaultdict(list);phase=defaultdict(list)
 for k,a in expected.items():
  phase[a["phase"]].append(k);groups[(a["provider"],a["model"],a["scope"])].append(k)
 contributions=_contributions(expected,observations)
 overall=_summary(list(expected),contributions)
 rt=normalized["run_timing"]
 wall=None if val(rt["start_ns"]) is None else val(rt["end_ns"])-val(rt["start_ns"])
 unknown_request_ids=sum(r["state"]=="terminal" and r["request_id"] is None for r in observations.values())
 coverage={"request_identity_verified":False,"unknown_request_ids":unknown_request_ids,
 "request_identity_status":"COMPLETE_DECLARED_UNVERIFIED" if unknown_request_ids==0 and overall["terminal"]==len(expected) else "INCOMPLETE_OR_UNKNOWN",
 "status":"COMPLETE_UNVERIFIED" if overall["terminal"]==len(expected) else "INCOMPLETE",
 "expected":len(expected),"terminal":overall["terminal"],"missing":overall["missing"],"pending":overall["pending"]}
 result={"version":1,"kind":normalized["kind"],"plan_sha256":normalized["plan_sha256"],"run_sha256":normalized["run_sha256"],
 "input_sha256":digest(normalized),"coverage":coverage,"overall":overall,
 "by_phase":{k:_summary(v,contributions) for k,v in sorted(phase.items())},
 "by_model_scope":[{"provider":k[0],"model":k[1],"scope":k[2],**_summary(v,contributions)} for k,v in sorted(groups.items())],
 "run_wall_elapsed_ns":wall,"run_wall_timing":rt,"compute_certified":False}
 result["report_sha256"]=digest(result)
 return result

def main(argv=None):
 import argparse
 parser=argparse.ArgumentParser(description="Local usage receipt report; no execution")
 parser.add_argument("input");args=parser.parse_args(argv)
 try:
  with open(args.input,"rb") as f:raw=f.read(MAX_BYTES+1)
  print(wire(aggregate(load_json(raw))).decode("utf-8"))
 except (ValueError,OSError,TypeError,RecursionError) as e:
  print(f"invalid usage receipts: {e}",file=sys.stderr);return 2
 return 0
if __name__=="__main__":raise SystemExit(main())
