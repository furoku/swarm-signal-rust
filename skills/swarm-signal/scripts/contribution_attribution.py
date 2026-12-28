"""Optional v24 report projection: structural candidate linkage, not causal attribution."""
import argparse,collections,json,sys
import failure_link_audit as v24
import failure_card_v2 as v2
MAX_BYTES=32*1024*1024
MAX=10000
REPORT_FIELDS='version manifest_sha256 input_sha256 authenticated_prefix chronological_order expected_hypotheses observed_hypotheses missing_hypotheses envelopes duplicate_envelope_count offers recipient_obligations failure_recipient_obligations nonfailure_recipient_obligations failure_offer_count nonfailure_offer_count status_counts links nonfailure_links status supplied_card_count unused_card_ids supplied_blob_count all_supplied_blob_hashes_verified bound_decisions unique_semantic_credit_count duplicate_semantic_link_count distinct_recipient_semantic_link_count causal_credit comparison_certified automatic_stop_allowed identity_attested limitations report_sha256'
LINK_FIELDS='offer_id producer recipient card_id scope_sha256 offer_position receipt_id disposition_id verdict_id verifier disposition_outcome verdict_passed artifact_sha256 artifact_blob_verified verdict_evidence_blob_verified card_evidence_bytes_verified decision_sha256 decision_bound decision proof_basis exact_scope_advice status gaps semantic_sha256 semantic_credit duplicate_semantic_link causal_credit automatic_stop_allowed'
NORMAL_FIELDS='offer_id producer recipient receipt_id disposition_id verdict_id disposition_outcome verdict_passed semantic_credit causal_credit'
STATES=('MISSING_RECEIPT','MISSING_DISPOSITION','REJECTED','MISSING_VERDICT','VERDICT_FALSE','INCOMPLETE_LINK','COMPLETE_LINK_UNVERIFIED')
GAPS=('card_missing','card_evidence_unknown','card_evidence_blob_missing','receipt_missing','disposition_missing','artifact_blob_missing','signed_decision_missing','verdict_missing','verdict_evidence_blob_missing','before_artifact_blob_missing','change_evidence_blob_missing')
def need(ok,msg):
    if not ok:raise ValueError(msg)
def exact(v,names):need(type(v) is dict and set(v)==set(names.split()),'invalid exact schema')
def number(v,lo=0,hi=MAX):need(type(v) is int and lo<=v<=hi,'invalid bounded report integer');return v
def boolean(v):need(type(v) is bool,'invalid report boolean')
def sha(v):return v24.sha(v)
def optional_sha(v):return None if v is None else sha(v)
def text(v):return v24.text(v,200)
def optional_text(v):return None if v is None else text(v)
def digest(v):return v24.digest(v)
def canonical(v):return v24.canonical(v)
def parse_json(raw):return v24.parse_json(raw)
def _basic_link(x):
    text(x['offer_id']);text(x['producer']);text(x['recipient']);need(x['producer']!=x['recipient'],'self-addressed link')
    for k in ('receipt_id','disposition_id','verdict_id'):optional_text(x[k])
    rec,disp,verdict=(x[k] is not None for k in ('receipt_id','disposition_id','verdict_id'))
    need(not disp or rec,'disposition without receipt');need(not verdict or disp,'verdict without disposition')
    need((x['disposition_outcome'] in ('adopted','rejected') if disp else x['disposition_outcome'] is None),'invalid disposition outcome')
    need(type(x['verdict_passed']) is bool if verdict else x['verdict_passed'] is None,'invalid verdict state')
    need(number(x['causal_credit'],0,0)==0,'causal credit forbidden')
    return rec,disp,verdict
def _eligible(x):
    return x['status']=='COMPLETE_LINK_UNVERIFIED' and x['proof_basis']=='BUILTIN_PUBLIC_FIXTURE_REPLAY' and x['exact_scope_advice']=='AVOID_EXACT_REPEAT_ADVISORY' and x['semantic_sha256'] is not None
def _failure_link(x,envelopes):
    exact(x,LINK_FIELDS);rec,disp,verdict=_basic_link(x);sha(x['card_id']);optional_sha(x['scope_sha256']);optional_sha(x['semantic_sha256'])
    number(x['offer_position'],1,envelopes);optional_text(x['verifier']);need((x['verifier'] is not None)==verdict,'invalid verifier identity')
    if verdict:need(x['verifier'] not in (x['producer'],x['recipient']),'verifier overlaps link worker')
    optional_sha(x['artifact_sha256']);need((x['artifact_sha256'] is not None)==disp,'artifact binding absent or foreign')
    for k in ('artifact_blob_verified','verdict_evidence_blob_verified','card_evidence_bytes_verified','decision_bound','duplicate_semantic_link','automatic_stop_allowed'):boolean(x[k])
    need(x['automatic_stop_allowed'] is False,'automatic stop forbidden')
    need(not x['artifact_blob_verified'] or disp,'artifact bytes without disposition')
    need(not x['verdict_evidence_blob_verified'] or verdict,'verdict bytes without verdict')
    optional_sha(x['decision_sha256']);need(disp or x['decision_sha256'] is None,'decision without disposition')
    if x['decision_bound']:
        d=v24._decision(x['decision']);need(x['decision_sha256']==digest(d) and d['disposition_id']==x['disposition_id'] and d['actor']==x['recipient'] and d['card_id']==x['card_id'] and d['scope_sha256']==x['scope_sha256'] and d['after_artifact_sha256']==x['artifact_sha256'],'decision linkage mismatch')
    else:need(x['decision'] is None,'unbound decision object')
    basis=x['proof_basis'];need(basis is None or type(basis) is str and basis in ('UNKNOWN','ASSERTED_UNVERIFIED','BUILTIN_PUBLIC_FIXTURE_REPLAY'),'invalid proof basis')
    if basis is None:
        need(x['scope_sha256'] is None and x['semantic_sha256'] is None and x['exact_scope_advice'] is None and not x['card_evidence_bytes_verified'],'missing card cannot assert semantic fields')
    else:
        need(x['scope_sha256'] is not None and x['semantic_sha256'] is not None and x['exact_scope_advice'] in ('EXPLORE','RETEST','CONFLICT_RETEST','AVOID_EXACT_REPEAT_ADVISORY'),'missing semantic scope/advice')
    if basis=='UNKNOWN':need(not x['card_evidence_bytes_verified'],'unknown card evidence cannot be verified')
    if basis=='BUILTIN_PUBLIC_FIXTURE_REPLAY':need(x['card_evidence_bytes_verified'],'built-in replay bytes missing')
    gaps=x['gaps'];need(type(gaps) is list and all(type(g) is str and g in GAPS for g in gaps) and len(set(gaps))==len(gaps),'invalid report gaps')
    required=set()
    if basis is None:required.add('card_missing')
    elif basis=='UNKNOWN':required.add('card_evidence_unknown')
    elif not x['card_evidence_bytes_verified']:required.add('card_evidence_blob_missing')
    if not rec:required.add('receipt_missing')
    if not disp:required.add('disposition_missing')
    else:
        if not x['artifact_blob_verified']:required.add('artifact_blob_missing')
        if x['decision_sha256'] is not None and not x['decision_bound']:required.add('signed_decision_missing')
    if not verdict:required.add('verdict_missing')
    elif not x['verdict_evidence_blob_verified']:required.add('verdict_evidence_blob_missing')
    allowed=set(required)
    if x['decision_bound']:
        if x['decision']['before_artifact_sha256'] is not None:allowed.add('before_artifact_blob_missing')
        if x['decision']['change_evidence_sha256'] is not None:allowed.add('change_evidence_blob_missing')
    need(required<=set(gaps)<=allowed,'inconsistent report gaps')
    state=('MISSING_RECEIPT' if not rec else 'MISSING_DISPOSITION' if not disp else 'REJECTED' if x['disposition_outcome']=='rejected' else 'MISSING_VERDICT' if not verdict else 'VERDICT_FALSE' if x['verdict_passed'] is False else 'INCOMPLETE_LINK' if gaps else 'COMPLETE_LINK_UNVERIFIED')
    need(x['status']==state,'inconsistent link status')
    number(x['semantic_credit'],0,1)
def _validate_report(r):
    exact(r,REPORT_FIELDS);need(type(r['version']) is int and r['version']==1,'invalid v24 version')
    sha(r['manifest_sha256']);sha(r['input_sha256']);need(sha(r['report_sha256'])==digest({k:v for k,v in r.items() if k!='report_sha256'}),'v24 report hash mismatch')
    need(r['authenticated_prefix'] is True and r['all_supplied_blob_hashes_verified'] is True and r['comparison_certified'] is False and r['automatic_stop_allowed'] is False and r['identity_attested'] is False,'invalid v24 claim scope')
    need(r['chronological_order']=='CALLER_SUPPLIED_STRUCTURAL_ORDER_NOT_GLOBAL_ATTESTATION','invalid chronology scope')
    number(r['causal_credit'],0,0);number(r['duplicate_envelope_count'],0,0)
    for k in ('expected_hypotheses','observed_hypotheses','envelopes','offers','recipient_obligations','failure_recipient_obligations','nonfailure_recipient_obligations','failure_offer_count','nonfailure_offer_count','supplied_card_count','supplied_blob_count','bound_decisions','unique_semantic_credit_count','duplicate_semantic_link_count','distinct_recipient_semantic_link_count'):number(r[k])
    need(r['expected_hypotheses']>=2 and r['observed_hypotheses']<=r['expected_hypotheses'],'invalid hypothesis coverage')
    missing=r['missing_hypotheses'];need(type(missing) is list and len(missing)==r['expected_hypotheses']-r['observed_hypotheses'],'invalid missing hypotheses')
    for a in missing:text(a)
    need(len(set(missing))==len(missing),'duplicate missing hypothesis')
    links=r['links'];normal=r['nonfailure_links'];need(type(links) is list and type(normal) is list and len(links)==r['failure_recipient_obligations'] and len(normal)==r['nonfailure_recipient_obligations'] and len(links)+len(normal)==r['recipient_obligations'],'recipient count mismatch')
    pairs=set();offer_map={};event_ids=set();semantic_seen=set();recipient_seen=set();semantic_scope={};duplicates=0;used_cards=set();offered_cards=set();positions={}
    for rows,is_failure in ((links,True),(normal,False)):
        for x in rows:
            if is_failure:
                _failure_link(x,r['envelopes']);offered_cards.add(x['card_id'])
                if x['proof_basis'] is not None:used_cards.add(x['card_id'])
                pos=x['offer_position'];need(pos>r['observed_hypotheses'],'offer before hypotheses')
                need(positions.get(pos,x['offer_id'])==x['offer_id'],'offer position conflict');positions[pos]=x['offer_id']
                semantic=x['semantic_sha256']
                if semantic is not None:
                    need(semantic_scope.get(semantic,x['scope_sha256'])==x['scope_sha256'],'semantic digest crosses scopes')
                    semantic_scope[semantic]=x['scope_sha256']
                qualified=_eligible(x)
                duplicate=qualified and semantic in semantic_seen
                credit=1 if qualified and not duplicate else 0
                need(x['semantic_credit']==credit and x['duplicate_semantic_link'] is duplicate,'inconsistent global semantic credit')
                if qualified:
                    recipient_seen.add((x['recipient'],semantic));semantic_seen.add(semantic);duplicates+=duplicate
            else:
                exact(x,NORMAL_FIELDS);_basic_link(x);number(x['semantic_credit'],0,0)
            pair=(x['offer_id'],x['recipient']);need(pair not in pairs,'duplicate recipient link');pairs.add(pair)
            context=(is_failure,x['producer'],x['card_id'] if is_failure else None,x['offer_position'] if is_failure else None)
            need(offer_map.get(x['offer_id'],context)==context,'inconsistent offer context');offer_map[x['offer_id']]=context
            for k in ('receipt_id','disposition_id','verdict_id'):
                if x[k] is not None:need(x[k] not in event_ids,'duplicate event link');event_ids.add(x[k])
    need(not set(offer_map)&event_ids,'offer/event identity collision')
    need(len(offer_map)==r['offers'] and sum(x[0] for x in offer_map.values())==r['failure_offer_count'] and r['offers']-r['failure_offer_count']==r['nonfailure_offer_count'],'offer count mismatch')
    need(r['envelopes']==r['observed_hypotheses']+r['offers']+len(event_ids),'envelope coverage mismatch')
    counts=r['status_counts'];need(type(counts) is dict and all(k in STATES and type(v) is int and v>0 for k,v in counts.items()) and counts==dict(collections.Counter(x['status'] for x in links)),'status count mismatch')
    need(r['unique_semantic_credit_count']==len(semantic_seen) and r['duplicate_semantic_link_count']==duplicates and r['distinct_recipient_semantic_link_count']==len(recipient_seen),'semantic total mismatch')
    need(r['bound_decisions']==sum(x['decision_bound'] for x in links),'decision count mismatch')
    unused=r['unused_card_ids'];need(type(unused) is list and len(unused)<=MAX,'invalid unused cards')
    for cid in unused:sha(cid)
    need(len(set(unused))==len(unused) and not set(unused)&offered_cards and r['supplied_card_count']==len(used_cards|set(unused)),'card coverage mismatch')
    exp_status='INCOMPLETE' if missing or not links or any(x['status']!='COMPLETE_LINK_UNVERIFIED' or x['gaps'] for x in links) else 'COMPLETE_DECLARED_UNVERIFIED'
    need(r['status']==exp_status,'inconsistent prefix status')
    need(type(r['limitations']) is list and len(r['limitations'])==3 and all(type(x) is str and x for x in r['limitations']),'invalid limitation fields')
    return r
def attribute(data):
    v2._bound(data);need(len(canonical(data))<=MAX_BYTES,'input exceeds bound')
    exact(data,'version audit_report candidate');need(type(data['version']) is int and data['version']==1,'invalid input version')
    r=_validate_report(data['audit_report']);c=data['candidate'];exact(c,'manifest_sha256 worker artifact_sha256')
    need(sha(c['manifest_sha256'])==r['manifest_sha256'],'foreign candidate manifest')
    worker=text(c['worker']);artifact=sha(c['artifact_sha256'])
    addressed=[x for x in r['links'] if x['recipient']==worker]
    bound=[x for x in addressed if x['artifact_sha256']==artifact]
    foreign=[x for x in addressed if x['artifact_sha256'] is not None and x['artifact_sha256']!=artifact]
    unbound=[x for x in addressed if x['artifact_sha256'] is None]
    eligible=[x for x in bound if _eligible(x)];unique={x['semantic_sha256'] for x in eligible}
    by_producer=collections.defaultdict(list)
    for x in eligible:by_producer[x['producer']].append(x)
    output=dict(version=1,status='DECLARED_LINK_ATTRIBUTION_UNVERIFIED',input_sha256=digest(data),v24_report_sha256=r['report_sha256'],
        candidate=dict(manifest_sha256=c['manifest_sha256'],worker=worker,artifact_sha256=artifact,status='DECLARED_ONLY',artifact_blob_verified_in_supplied_report=any(x['artifact_blob_verified'] for x in bound),winner_verified=False,owner_verified=False),
        candidate_bound_link_count=len(bound),candidate_link_counts=dict(collections.Counter(x['status'] for x in bound)),
        accepted_disposition_count=sum(x['disposition_outcome']=='adopted' for x in bound),rejected_disposition_count=sum(x['disposition_outcome']=='rejected' for x in bound),
        passing_verdict_count=sum(x['verdict_passed'] is True for x in bound),false_verdict_count=sum(x['verdict_passed'] is False for x in bound),
        missing_verdict_count=sum(x['verdict_id'] is None for x in bound),foreign_artifact_link_count=len(foreign),unbound_artifact_link_count=len(unbound),
        unbound_link_counts=dict(collections.Counter(x['status'] for x in unbound)),other_recipient_link_count=len(r['links'])-len(addressed),
        nonfailure_links_not_attributed=len(r['nonfailure_links']),eligible_recipient_link_count=len(eligible),
        linked_unique_semantic_content_count=len(unique),linked_unique_semantic_ids=sorted(unique),duplicate_eligible_recipient_link_count=len(eligible)-len(unique),
        eligible_links=[dict(offer_id=x['offer_id'],producer=x['producer'],recipient=x['recipient'],disposition_id=x['disposition_id'],verdict_id=x['verdict_id'],semantic_sha256=x['semantic_sha256'],global_v24_semantic_credit=x['semantic_credit']) for x in eligible],
        upstream_by_producer=[dict(producer=a,eligible_recipient_links=len(xs),unique_semantic_ids=sorted({x['semantic_sha256'] for x in xs}),unique_semantic_count=len({x['semantic_sha256'] for x in xs})) for a,xs in sorted(by_producer.items())],
        report_hash_verified=True,report_authenticity_reverified=False,artifact_bytes_reverified=False,comparison_certified=False,automatic_stop_allowed=False,causal_credit=0,causal_effect=None,winning_score=None,
        limitations=['Exact v24 schema/hash and structural counters checked; a caller can rehash an altered report, so original actor signatures and artifact bytes are NOT reverified.',
                     'Candidate worker/artifact are declared, not independently proven winner or ownership.',
                     'Unique semantic content matched to the declared artifact is a structural association, not causal effect, winning score or permission to stop. Per-producer counts overlap.'])
    output['report_sha256']=digest(output);return output
def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('input');args=ap.parse_args(argv)
    try:
        with open(args.input,'rb') as f:raw=f.read(MAX_BYTES+1)
        need(len(raw)<=MAX_BYTES,'input exceeds bound');print(canonical(attribute(parse_json(raw))).decode())
    except (ValueError,OSError,TypeError,UnicodeError,OverflowError,RecursionError) as e:
        print('invalid contribution attribution: '+str(e),file=sys.stderr);return 2
    return 0
if __name__=='__main__':raise SystemExit(main())
