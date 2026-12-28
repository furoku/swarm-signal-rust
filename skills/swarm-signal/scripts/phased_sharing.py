"""Pure per-recipient phased sharing advice. No sending, stopping, or causal claim."""
import hashlib,re
import auth_gate as auth
from completion_gate import Manifest,COMMON,KEYS,valid_text
import failure_card_v2 as v2
MAX_ROWS=10000
MAX_BYTES=32*1024*1024
MAX_INT=2**63-1
HEX=re.compile(r"[0-9a-f]*")
ITEM_FIELDS="id sender recipients kind mandatory scope_sha256 evidence_sha256 verifier verification_sha256 score available_round receipt_deadline_round"
def need(ok,msg):
    if not ok:raise ValueError(msg)
def exact(x,fields,label):
    need(type(x) is dict and set(x)==set(fields.split()),label+" fields")
def integer(x,label):
    need(type(x) is int and 0<=x<=MAX_INT,label+" integer");return x
def optional_sha(x,label):return None if x is None else v2.sha(x,label)
def digest(x):return v2.digest(x)
def _barrier(manifest,envelopes,keys):
    roles=auth._manifest_roles(manifest);m=Manifest.parse(manifest)
    need(type(keys) is dict and set(keys)==set(roles) and all(auth._key(k) for k in keys.values()),"invalid actor keys")
    need(len({auth._effective_key(k) for k in keys.values()})==len(keys),"nonindependent actor keys")
    need(type(envelopes) is list and len(envelopes)<=len(m.workers),"invalid initial prefix")
    mh=hashlib.sha256(auth._canonical(manifest)).hexdigest()
    events=auth._authenticate(mh,envelopes,keys)
    initial=set();ids=set()
    for env,e in zip(envelopes,events):
        need(set(e)==COMMON|KEYS["hypothesis"] and e["kind"]=="hypothesis" and e["run_id"]==m.run and e["actor"] in m.workers and env["sequence"]==1,
             "invalid initial hypothesis")
        need(valid_text(e["id"]) and valid_text(e["text"],1000) and e["actor"] not in initial and e["id"] not in ids,"duplicate/malformed hypothesis")
        initial.add(e["actor"]);ids.add(e["id"])
    return m,initial,mh

def _proof(run,i):
    return {"run_id":run,"item_id":i["id"],"sender":i["sender"],"recipients":sorted(i["recipients"]),"kind":i["kind"],"mandatory":i["mandatory"],
            "scope_sha256":i["scope_sha256"],"evidence_sha256":i["evidence_sha256"],"score":i["score"],"available_round":i["available_round"],
            "receipt_deadline_round":i["receipt_deadline_round"],"verifier":i["verifier"],"passed":True}

def select(data,keys):
    v2._bound(data);need(len(v2.canonical(data))<=MAX_BYTES,"input bound")
    exact(data,"version manifest hypotheses policy round recipient scope_sha256 items receipts blobs","input")
    need(type(data["version"]) is int and data["version"]==1,"invalid version")
    m,initial,mh=_barrier(data["manifest"],data["hypotheses"],keys)
    policy=data["policy"];exact(policy,"early_rounds positive_min_score max_ordinary","policy")
    cutoff=integer(policy["early_rounds"],"early rounds");threshold=integer(policy["positive_min_score"],"positive threshold");limit=integer(policy["max_ordinary"],"ordinary limit")
    need(cutoff>=1 and limit<=MAX_ROWS,"invalid policy limits")
    now=integer(data["round"],"round");recipient=data["recipient"];need(type(recipient) is str and recipient in m.workers,"invalid recipient")
    target=v2.sha(data["scope_sha256"],"recipient scope")
    opened=initial==m.workers
    phase="INITIAL" if not opened else "EARLY" if now<cutoff else "LATE"
    blobs=data["blobs"];need(type(blobs) is dict and len(blobs)<=MAX_ROWS,"invalid blobs")
    for sha,h in blobs.items():
        v2.sha(sha,"blob SHA");need(type(h) is str and len(h)%2==0 and HEX.fullmatch(h) is not None,"invalid blob hex")
        need(hashlib.sha256(bytes.fromhex(h)).hexdigest()==sha,"blob digest mismatch")
    items=data["items"];need(type(items) is list and len(items)<=MAX_ROWS,"invalid items")
    byid={}
    for i in items:
        exact(i,ITEM_FIELDS,"item");iid=v2.ident(i["id"],"item id");need(iid not in byid,"duplicate item")
        need(type(i["sender"]) is str and i["sender"] in m.workers,"invalid sender")
        rec=i["recipients"];need(type(rec) is list and 1<=len(rec)<=len(m.workers) and all(type(x) is str and x in m.workers and x!=i["sender"] for x in rec) and len(set(rec))==len(rec),"invalid exact route")
        kind=i["kind"];need(type(kind) is str and kind in ("WARNING","FAILURE","POSITIVE") and type(i["mandatory"]) is bool and (not i["mandatory"] or kind=="WARNING"),"invalid item kind")
        v2.sha(i["scope_sha256"],"scope");optional_sha(i["evidence_sha256"],"evidence");optional_sha(i["verification_sha256"],"verification")
        verifier=i["verifier"]
        need((verifier is None)==(i["verification_sha256"] is None),"incomplete verifier claim")
        if verifier is not None:need(type(verifier) is str and verifier in m.verifiers,"verifier not independent")
        integer(i["score"],"score");start=integer(i["available_round"],"available");end=integer(i["receipt_deadline_round"],"receipt deadline")
        need(end>=start,"invalid receipt window")
        if i["verification_sha256"] is not None and i["verification_sha256"] in blobs:
            need(bytes.fromhex(blobs[i["verification_sha256"]])==v2.canonical(_proof(m.run,i)),"verification binding mismatch")
        byid[iid]=i
    receipts=data["receipts"];need(type(receipts) is list and len(receipts)<=MAX_ROWS,"invalid receipts")
    receiptmap={}
    for r in receipts:
        exact(r,"item_id recipient received_round evidence_sha256","receipt")
        iid=v2.ident(r["item_id"],"receipt item");need(iid in byid,"foreign receipt")
        i=byid[iid];who=r["recipient"];need(type(who) is str and who in i["recipients"],"receipt route mismatch")
        key=(iid,who);need(key not in receiptmap,"duplicate receipt")
        t=integer(r["received_round"],"received round");need(i["available_round"]<=t<=now,"invalid receipt round")
        sha=optional_sha(r["evidence_sha256"],"receipt evidence")
        proof=dict(item_id=iid,recipient=who,received_round=t,run_id=m.run,item_evidence_sha256=i["evidence_sha256"])
        if sha is not None and sha in blobs:
            need(bytes.fromhex(blobs[sha])==v2.canonical(proof),"receipt binding mismatch")
            status="ON_TIME_DECLARED" if t<=i["receipt_deadline_round"] else "LATE_DECLARED"
        else:status="UNKNOWN"
        receiptmap[key]=status
    rows=[];warnings=[];ordinary=[]
    for iid,i in sorted(byid.items()):
        # Never include unaddressed content in recipient advice.
        if recipient not in i["recipients"]:continue
        receipt=receiptmap.get((iid,recipient),"UNKNOWN")
        ev=i["evidence_sha256"] is not None and i["evidence_sha256"] in blobs
        vp=i["verification_sha256"] is not None and i["verification_sha256"] in blobs
        verified=ev and vp and i["verifier"] is not None
        row={"item_id":iid,"sender":i["sender"],"recipient":recipient,"kind":i["kind"],"mandatory":i["mandatory"],
             "scope_match":i["scope_sha256"]==target,"evidence_bytes_verified":ev,"independent_verifier_declared":verified,
             "receipt_status":receipt,"timely_receipt_declared":receipt=="ON_TIME_DECLARED","actual_receipt_attested":False,
             "selection":"WITHHELD","reason":None}
        rows.append(row)
        if now<i["available_round"]:row["reason"]="NOT_AVAILABLE"
        elif i["mandatory"]:warnings.append((i,row));row["reason"]="MANDATORY_WARNING"
        elif receipt=="ON_TIME_DECLARED":row["reason"]="DECLARED_ALREADY_RECEIVED"
        elif not opened:row["reason"]="INITIAL_HYPOTHESIS_BARRIER"
        elif not row["scope_match"]:row["reason"]="SCOPE_MISMATCH"
        elif not verified:row["reason"]="UNVERIFIED_OR_MISSING_EVIDENCE"
        elif i["kind"]=="POSITIVE" and phase=="EARLY":row["reason"]="EARLY_FAILURE_ONLY"
        elif i["kind"]=="POSITIVE" and i["score"]<threshold:row["reason"]="BELOW_DECLARED_PROMISE_THRESHOLD"
        else:ordinary.append((i,row));row["reason"]="ELIGIBLE"
    warnings.sort(key=lambda pair:(pair[0]["available_round"],pair[0]["id"]))
    ordinary.sort(key=lambda pair:({"WARNING":0,"FAILURE":1,"POSITIVE":2}[pair[0]["kind"]],-pair[0]["score"],pair[0]["available_round"],pair[0]["id"]))
    for _,row in warnings+ordinary[:limit]:row["selection"]="ADVISE_SHARE"
    for _,row in ordinary[limit:]:row["reason"]="ORDINARY_RECIPIENT_LIMIT"
    picked=[row["item_id"] for _,row in warnings+ordinary[:limit]]
    out={"version":1,"manifest_sha256":mh,"policy_sha256":digest(policy),"recipient":recipient,"phase":phase,"round":now,
         "fixed_hypotheses":len(initial),"expected_hypotheses":len(m.workers),"barrier_open":opened,
         "prebarrier_warning_exception":not opened and bool(warnings),"selected_ids":picked,"recipient_rows":rows,
         "automatic_stop_allowed":False,"automatic_broadcast_allowed":False,"comparison_certified":False,"causal_credit":0,
         "proof_limit":"Signed supplied initial hypotheses only. Other verifier and receipt bytes bind caller declarations, not actual authorship or delivery time. Mandatory warning exception may expose safety evidence; no proof of independent thinking, runtime confinement, actual transfer or causal benefit."}
    out["report_sha256"]=digest(out);return out
