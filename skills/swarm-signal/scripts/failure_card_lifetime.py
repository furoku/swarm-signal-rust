"""Read-only historical failure-card freshness audit; explicit declared clock, no auto-stop."""
import hashlib,re,sys
import failure_card_v2 as v2
MAX=2**63-1
MAX_ITEMS=10000
MAX_BYTES=32*1024*1024
HEX=re.compile(r"[0-9a-f]*")
def need(ok,msg):
    if not ok:raise ValueError(msg)
def exact(v,fields,label):
    need(type(v) is dict and set(v)==set(fields.split()),label+" fields")
def opt_sha(v,label):return None if v is None else v2.sha(v,label)
def timestamp(v,label):
    need(v is None or type(v) is int and 0<=v<=MAX,label+" invalid timestamp")
    return v
def opt_id(v,label):return None if v is None else v2.ident(v,label)
def why(v,required,label):
    if v is None:need(not required,label+" reason required")
    else:v2.text(v,label)
    return v
def load_json(raw):return v2.parse_json(raw)
def _clock(c):
    exact(c,"clock_id now_ms evidence_sha256 reason","clock")
    clock=opt_id(c["clock_id"],"clock_id");now=timestamp(c["now_ms"],"now_ms");proof=opt_sha(c["evidence_sha256"],"clock evidence")
    known=now is not None
    need((clock is not None)==known and (proof is not None)==known,"incomplete current clock provenance")
    why(c["reason"],not known,"clock reason")
    return dict(c)
def _record(r,cardmap):
    exact(r,"card_id source_run_sha256 source_task_sha256 clock_id clock_evidence_sha256 observed_ms expires_ms evidence_access reason","record")
    cid=v2.sha(r["card_id"],"card_id");need(cid in cardmap,"foreign historical card")
    entry=cardmap[cid];v2.sha(r["source_task_sha256"],"source_task_sha256")
    need(r["source_task_sha256"]==entry["card"]["scope"]["task_sha256"],"historical task mismatch")
    run=opt_sha(r["source_run_sha256"],"source_run_sha256");clock=opt_id(r["clock_id"],"clock_id");proof=opt_sha(r["clock_evidence_sha256"],"observation clock evidence")
    observed=timestamp(r["observed_ms"],"observed_ms");expires=timestamp(r["expires_ms"],"expires_ms")
    need((clock is None)==(proof is None),"historical clock provenance mismatch")
    need(observed is not None or expires is None,"expiry without observation")
    need(observed is None or clock is not None,"observation without clock")
    need(expires is None or expires>=observed,"expiry precedes observation")
    access=r["evidence_access"];need(type(access) is str and access in ("AVAILABLE","UNAVAILABLE","UNKNOWN"),"invalid evidence access")
    why(r["reason"],run is None or observed is None or expires is None or access!="AVAILABLE","history reason")
    return dict(r)
def audit(data):
    v2._bound(data);need(len(v2.canonical(data))<=MAX_BYTES,"input exceeds size")
    exact(data,"version cards records target clock blobs","input")
    need(type(data["version"]) is int and data["version"]==1,"invalid version")
    clock=_clock(data["clock"])
    base=v2.audit({"version":2,"cards":data["cards"],"target":data["target"]})
    cards={e["card_id"]:e for e in base["cards"]}
    blobs=data["blobs"];need(type(blobs) is dict and len(blobs)<=MAX_ITEMS,"invalid evidence map")
    for digest,h in blobs.items():
        v2.sha(digest,"blob digest");need(type(h) is str and len(h)%2==0 and HEX.fullmatch(h) is not None,"invalid evidence hex")
        need(hashlib.sha256(bytes.fromhex(h)).hexdigest()==digest,"evidence bytes hash mismatch")
    records=data["records"];need(type(records) is list and len(records)<=MAX_ITEMS,"invalid history size")
    unique={};by_source={};duplicates=0
    for record in records:
        r=_record(record,cards);rid=v2.digest(r)
        if rid in unique:duplicates+=1;continue
        if r["source_run_sha256"] is not None:
            key=(r["card_id"],r["source_run_sha256"])
            need(key not in by_source,"contradictory history for same card/source run");by_source[key]=rid
        unique[rid]=r
    history=[];fresh=set();used=set()
    for rid,r in sorted(unique.items()):
        entry=cards[r["card_id"]];evidence=entry["card"]["evidence_sha256"];blob=evidence is not None and evidence in blobs
        if blob:used.add(evidence)
        if r["source_run_sha256"] is None or r["observed_ms"] is None or r["expires_ms"] is None or clock["now_ms"] is None:
            time_status="UNKNOWN"
        elif r["clock_id"]!=clock["clock_id"]:time_status="CLOCK_MISMATCH"
        elif clock["now_ms"]<r["observed_ms"]:time_status="FUTURE_OBSERVATION"
        elif clock["now_ms"]>=r["expires_ms"]:time_status="EXPIRED"
        else:time_status="FRESH_DECLARED"
        access_status=("AVAILABLE_VERIFIED_LOCAL_BYTES" if blob else "UNAVAILABLE_LOCAL_BYTES") if r["evidence_access"]=="AVAILABLE" else r["evidence_access"]
        eligible=time_status=="FRESH_DECLARED" and access_status=="AVAILABLE_VERIFIED_LOCAL_BYTES"
        if eligible:fresh.add(r["card_id"])
        history.append({"record_id":rid,"record":r,"time_status":time_status,"access_status":access_status,"local_blob_verified":blob,
                        "fresh_accessible":eligible,"recommendation":"REUSE_DECLARED_EVIDENCE" if eligible else "RETEST",
                        "clock_provenance_verified":False,"source_identity_attested":False})
    matching={eid for eid,e in cards.items() if e["matching_target"]};stale=matching-fresh
    advice=base["advice"]
    if stale and advice not in ("CONFLICT_RETEST","NO_TARGET"):advice="RETEST"
    result={"version":1,"clock":clock,"clock_provenance_verified":False,"target":base["target"],"target_scope_sha256":base["target_scope_sha256"],
            "base_v2_advice":base["advice"],"advice":advice,"card_audit_sha256":base["report_sha256"],"cards":base["cards"],"history":history,
            "fresh_card_ids":sorted(fresh),"matching_retest_card_ids":sorted(stale),"unused_blob_ids":sorted(set(blobs)-used),
            "counts":{"submitted_records":len(records),"unique_records":len(history),"duplicate_records":duplicates,"matching_cards":len(matching),
                      "fresh_matching_cards":len(matching&fresh),"matching_retest_cards":len(stale),"expired_records":sum(r["time_status"]=="EXPIRED" for r in history),
                      "unknown_or_unavailable_records":sum(not r["fresh_accessible"] for r in history)},
            "comparison_certified":False,"automatic_stop_allowed":False,"deletion_allowed":False,"identity_attested":False,
            "proof_limit":"Declared clock and scope-bound source provenance, verified local blob bytes and actual v2 public replay only. No external source accessibility, provider telemetry or causal proof."}
    result["report_sha256"]=v2.digest(result);return result
def main(argv=None):
    import argparse
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("input");args=p.parse_args(argv)
    try:
        with open(args.input,"rb") as f:data=load_json(f.read(MAX_BYTES+1))
        print(v2.canonical(audit(data)).decode("utf-8"))
    except (ValueError,OSError,TypeError,UnicodeError,RecursionError):
        print("invalid lifetime audit",file=sys.stderr);return 2
    return 0
if __name__=="__main__":raise SystemExit(main())
