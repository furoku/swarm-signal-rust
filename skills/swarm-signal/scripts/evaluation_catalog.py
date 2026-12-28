"""Read-only, bounded synthetic/real-plan evaluation catalog; no runner."""
import argparse,hashlib,json,math,re,sys
from pathlib import Path

SCHEMA="swarm-signal.evaluation-catalog.v1"
MAX_BYTES=1_048_576
LEVELS=("easy","medium","hard")
KINDS=("real_task","synthetic_executable","abstract_semantic")
FAILURES=("incorrect","incomplete","tool_failure","evaluator_failure","execution_failure")
OUTCOMES=("success","timeout")+FAILURES
HEX=re.compile(r"[0-9a-f]{64}\Z")
ID=re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}\Z")

def need(ok,msg):
    if not ok:raise ValueError(msg)
def fields(v, names):
    need(type(v) is dict and set(v)==set(names.split()),"invalid schema fields")
def text(v):
    need(type(v) is str and 0<len(v)<=512 and v.strip()==v,"invalid bounded text")
def identity(v):
    need(type(v) is str and ID.fullmatch(v) is not None,"invalid identity")
def digest(v):
    need(type(v) is str and HEX.fullmatch(v) is not None,"invalid sha256 identity")
def seq(v,cap):
    need(type(v) is list and len(v)<=cap,"invalid bounded list")
def choice(v, options):
    need(type(v) is str and v in options,"invalid enum")
def wire(v):
    try:return json.dumps(v,ensure_ascii=True,sort_keys=True,separators=(",",":"),allow_nan=False)
    except (ValueError,TypeError,OverflowError,RecursionError) as exc:raise ValueError("invalid canonical data") from exc
def canonical_hash(v):
    return hashlib.sha256(wire(v).encode()).hexdigest()
def _unique(pairs):
    out={}
    for k,v in pairs:
        need(k not in out,"duplicate JSON key")
        out[k]=v
    return out
def _int(raw):
    need(len(raw)<=20,"integer exceeds bound")
    n=int(raw);need(abs(n)<2**63,"integer exceeds bound");return n
def _constant(raw):raise ValueError("nonfinite JSON")
def _bound(v):
    nodes=0
    def walk(x,depth):
        nonlocal nodes
        nodes+=1;need(nodes<=100000 and depth<=24,"JSON structure exceeds bounds")
        if type(x) is dict:
            for k,y in x.items():
                need(type(k) is str and len(k)<=512,"invalid object key")
                walk(y,depth+1)
        elif type(x) is list:
            for y in x:walk(y,depth+1)
        elif type(x) is int:need(abs(x)<2**63,"integer exceeds bound")
        elif type(x) is float:need(math.isfinite(x),"nonfinite number")
        elif type(x) is str:need(len(x)<=4096,"string exceeds bound")
        else:need(x is None or type(x) is bool,"invalid JSON type")
    walk(v,0)
def parse_catalog(raw):
    try:
        if type(raw) is bytes:raw=raw.decode("utf-8")
        need(type(raw) is str and len(raw.encode("utf-8"))<=MAX_BYTES,"invalid bounded JSON")
        v=json.loads(raw,object_pairs_hook=_unique,parse_int=_int,parse_constant=_constant)
        _bound(v);return v
    except (UnicodeError,TypeError,RecursionError,OverflowError) as exc:raise ValueError("invalid catalog JSON") from exc
def _case(c):
    fields(c,"id classification split task_sha256 input_sha256 evaluator_sha256 artifact_sha256 difficulty provenance_sha256 reproducibility evaluator holdout")
    identity(c["id"]);choice(c["classification"],KINDS);choice(c["split"],("development","holdout"))
    for k in ("task_sha256","input_sha256","evaluator_sha256"):digest(c[k])
    d=c["difficulty"];fields(d,"level rubric_sha256 evidence_sha256")
    choice(d["level"],LEVELS);digest(d["rubric_sha256"]);digest(d["evidence_sha256"])
    kind=c["classification"]
    if kind=="synthetic_executable":
        digest(c["artifact_sha256"]);fields(c["reproducibility"],"contract_sha256 evidence_sha256")
        digest(c["reproducibility"]["contract_sha256"]);digest(c["reproducibility"]["evidence_sha256"])
        need(c["provenance_sha256"] is None,"synthetic provenance is not real")
    elif kind=="real_task":
        digest(c["provenance_sha256"])
        if c["artifact_sha256"] is not None:digest(c["artifact_sha256"])
        need(c["reproducibility"] is None,"real task not synthetic reproducibility")
    else:
        need(c["artifact_sha256"] is None and c["provenance_sha256"] is None and c["reproducibility"] is None,"abstract semantic fixture is non-executable")
    e=c["evaluator"];fields(e,"status reason");choice(e["status"],("AVAILABLE","UNVERIFIED"))
    if e["status"]=="UNVERIFIED":text(e["reason"])
    else:need(e["reason"] is None,"available evaluator must not carry unverified reason")
    if c["split"]=="holdout":
        fields(c["holdout"],"isolation reason");need(c["holdout"]["isolation"]=="UNVERIFIED","catalog cannot establish blind holdout");text(c["holdout"]["reason"])
    else:need(c["holdout"] is None,"development does not claim holdout")
def _conditions(c):
    fields(c,"model tools metric conditions_sha256 budget")
    digest(c["conditions_sha256"])
    m=c["model"];fields(m,"status version sha256");choice(m["status"],("KNOWN","UNKNOWN"))
    if m["status"]=="KNOWN":text(m["version"]);digest(m["sha256"])
    else:need(m["version"] is None and m["sha256"] is None,"unknown model cannot imply identity")
    t=c["tools"];fields(t,"status permission_sha256 scope");choice(t["status"],("KNOWN","UNKNOWN"))
    if t["status"]=="KNOWN":digest(t["permission_sha256"]);text(t["scope"])
    else:need(t["permission_sha256"] is None and t["scope"] is None,"unknown tools cannot imply permission")
    q=c["metric"];fields(q,"name contract_sha256 denominator");text(q["name"]);digest(q["contract_sha256"])
    need(q["denominator"]=="all planned cells","denominator must include every planned cell")
    b=c["budget"];fields(b,"status contract_sha256");choice(b["status"],("KNOWN","UNKNOWN"))
    if b["status"]=="KNOWN":digest(b["contract_sha256"])
    else:need(b["contract_sha256"] is None,"unknown budget cannot imply measurement")
def _content_digests(v):
    """Exact digest inventory of already disclosed development/condition data."""
    result=set()
    if type(v) is dict:
        for k,x in v.items():
            if k=="sha256" or k.endswith("_sha256"):
                if type(x) is str and HEX.fullmatch(x):result.add(x)
            if type(x) in (dict,list):result.update(_content_digests(x))
    elif type(v) is list:
        for x in v:result.update(_content_digests(x))
    return result

def evaluate(v):
    _bound(v);need(len(wire(v))<=MAX_BYTES,"catalog exceeds byte bound")
    fields(v,"schema version disclosed_input_sha256 cases groups observations")
    need(v["schema"]==SCHEMA and type(v["version"]) is int and 1<=v["version"]<2**31,"invalid catalog version/schema")
    seq(v["disclosed_input_sha256"],4096)
    for x in v["disclosed_input_sha256"]:digest(x)
    disclosed=set(v["disclosed_input_sha256"]);need(len(disclosed)==len(v["disclosed_input_sha256"]),"duplicate disclosed digest")
    seq(v["cases"],512);need(bool(v["cases"]),"empty catalog")
    cases={};keys={"development":set(),"holdout":set()}
    disclosed_development=set(disclosed)
    for c in v["cases"]:
        _case(c);name=c["id"];need(name not in cases,"duplicate case id");cases[name]=c
        identities={c["task_sha256"],c["input_sha256"]}
        if c["artifact_sha256"] is not None:identities.add(c["artifact_sha256"])
        other="holdout" if c["split"]=="development" else "development"
        need(not identities&keys[other],"cross-split artifact identity reuse")
        if c["split"]=="holdout":need(not identities&disclosed,"holdout identity disclosed")
        keys[c["split"]].update(identities)
        if c["split"]=="development":disclosed_development.update(_content_digests(c))
    seq(v["groups"],32);need(bool(v["groups"]),"empty evaluation groups")
    groups={};total=0
    for g in v["groups"]:
        fields(g,"id conditions expected_case_ids");identity(g["id"]);need(g["id"] not in groups,"duplicate group id")
        _conditions(g["conditions"]);seq(g["expected_case_ids"],512)
        for x in g["expected_case_ids"]:identity(x)
        need(len(g["expected_case_ids"])==len(cases) and set(g["expected_case_ids"])==set(cases),"group coverage must equal fixed case set")
        need(all(c["evaluator_sha256"]==g["conditions"]["metric"]["contract_sha256"] for c in cases.values()),"evaluator contract mismatch within group")
        groups[g["id"]]=g;total+=len(cases)
        disclosed_development.update(_content_digests(g["conditions"]))
    need(total<=4096,"too many planned cells")
    need(not keys["holdout"]&disclosed_development,"holdout subject identity matches disclosed development/condition content")
    plan={k:x for k,x in v.items() if k!="observations"}
    plan_sha=canonical_hash(plan)
    seq(v["observations"],4096);observed={}
    for o in v["observations"]:
        fields(o,"group_id case_id status outcome evidence_sha256 reason catalog_sha256")
        need(o["catalog_sha256"]==plan_sha,"observation frozen catalog mismatch")
        identity(o["group_id"]);identity(o["case_id"]);key=(o["group_id"],o["case_id"])
        need(key[0] in groups and key[1] in cases and key not in observed,"unknown or duplicate observation cell")
        choice(o["status"],("NOT_RUN","UNKNOWN","MEASURED"));c=cases[key[1]]
        if o["status"]=="MEASURED":
            need(c["classification"]!="abstract_semantic" and c["evaluator"]["status"]=="AVAILABLE","nonexecutable/unverified evaluator cannot be measured")
            choice(o["outcome"],OUTCOMES);digest(o["evidence_sha256"]);need(o["reason"] is None,"measured observation cannot have unknown reason")
        else:
            need(o["outcome"] is None and o["evidence_sha256"] is None,"unmeasured observation cannot assert outcome/evidence")
            text(o["reason"])
        observed[key]=o
        if c["split"]=="development" and o["evidence_sha256"] is not None:disclosed_development.add(o["evidence_sha256"])
    need(not keys["holdout"]&disclosed_development,"holdout subject identity matches disclosed development observation evidence")
    reports=[]
    for group,g in groups.items():
        cells=[];strata={(l,k):dict(expected=0,measured=0,missing=0,not_run=0,unknown=0,successes=0,failures=0,timeouts=0) for l in LEVELS for k in KINDS}
        counts=dict(expected=0,measured=0,missing=0,not_run=0,unknown=0,successes=0,failures=0,timeouts=0)
        failures={k:0 for k in FAILURES}
        for case_id in g["expected_case_ids"]:
            c=cases[case_id];o=observed.get((group,case_id))
            status="MISSING" if o is None else o["status"];outcome=None if o is None else o["outcome"]
            summary=strata[c["difficulty"]["level"],c["classification"]]
            for a in (counts,summary):
                a["expected"]+=1;a[status.lower()]+=1
                if outcome=="success":a["successes"]+=1
                if outcome=="timeout":a["timeouts"]+=1
                if outcome in FAILURES:a["failures"]+=1
            if outcome in FAILURES:failures[outcome]+=1
            cells.append(dict(case_id=case_id,status=status,outcome=outcome,explicit_observation=o is not None,execution_verified=False,evidence_sha256=None if o is None else o["evidence_sha256"],reason="no submitted evidence" if o is None else o["reason"]))
        reports.append(dict(id=group,conditions_sha256=canonical_hash(g["conditions"]),expected_case_ids=list(g["expected_case_ids"]),**counts,pending=counts["expected"]-counts["measured"],complete_measured=False,claimed_measured=counts["measured"],verified_measured=0,measurement_basis="CALLER_ASSERTED_ONLY",complete_claimed_measurement_coverage=counts["measured"]==counts["expected"],complete_verified_measurement=False,failure_counts=failures,strata=[dict(difficulty=l,classification=k,**s,measurement_basis="CALLER_ASSERTED_ONLY",claimed_measured=s["measured"],verified_measured=0) for (l,k),s in strata.items()],cells=cells))
    return json.loads(wire(dict(schema=SCHEMA,version=v["version"],catalog_sha256=plan_sha,report_sha256=canonical_hash(v),catalog=plan,groups=reports,source_scope="caller_supplied_evidence_claims_only",authority_verified=False,blind_holdout_verified=False,actual_execution_verified=False,measurement_basis="CALLER_ASSERTED_ONLY",superiority_inferred=False,ranking=None,failure_taxonomy=list(FAILURES),limitations=["Difficulty is declared, not calibrated.","Evidence identities are caller-supplied claims; no authority, execution, blind access, timing or cost independently verified.","Abstract semantic examples are never executable performance results."])))
def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument("catalog");args=ap.parse_args(argv)
    try:
        with open(args.catalog,"rb") as f:raw=f.read(MAX_BYTES+1)
        need(len(raw)<=MAX_BYTES,"catalog file too large")
        print(wire(evaluate(parse_catalog(raw))))
    except (ValueError,OSError) as exc:
        print("INVALID: "+str(exc),file=sys.stderr);return 2
    return 0
if __name__=="__main__":sys.exit(main())
