"""Authenticated failure evidence linkage audit. Local structural evidence only."""
import argparse,collections,hashlib,json,re,sys
import auth_gate as auth
import completion_gate as completion
import failure_card_v2 as cards_v2
MAX_BYTES=32*1024*1024
MAX_ITEMS=10000
HEX=re.compile(r'[0-9a-f]+\Z')
DECISION_FIELDS='version disposition_id actor card_id scope_sha256 before_artifact_sha256 after_artifact_sha256 next_action change_evidence_sha256 reason'
ACTIONS=('CONTINUE_EXPLORATION','RETEST_EXACT','AVOID_REPEAT_ADVISORY','UNKNOWN')
PREFIX_KINDS=('hypothesis','offer','receipt','disposition','verdict')
def need(ok,msg):
    if not ok:raise ValueError(msg)
def exact(v,names):
    need(type(v) is dict and set(v)==set(names.split()),'invalid exact object fields')
def sha(v):
    return cards_v2.sha(v,'digest')
def optional_sha(v):return None if v is None else sha(v)
def text(v,n=200):
    need(completion.valid_text(v,n),'invalid bounded text');return v
def canonical(v):return cards_v2.canonical(v)
def digest(v):return hashlib.sha256(canonical(v)).hexdigest()
def parse_json(raw):return cards_v2.parse_json(raw)
def _hex_bytes(v,minimum,maximum):
    need(type(v) is str and minimum*2<=len(v)<=maximum*2 and len(v)%2==0 and HEX.fullmatch(v) is not None,'invalid bounded lowercase hex bytes')
    return bytes.fromhex(v)
def parse_keys(raw):
    data=parse_json(raw);need(type(data) is dict and len(data)<=MAX_ITEMS,'invalid key file')
    return {text(k):_hex_bytes(v,32,128) for k,v in data.items()}
def _auth(manifest,envelopes,keys):
    roles=auth._manifest_roles(manifest)
    need(type(keys) is dict and set(keys)==set(roles) and all(auth._key(k) and len(k)<=128 for k in keys.values()),'invalid actor key set')
    need(len({auth._effective_key(k) for k in keys.values()})==len(keys),'equivalent actor keys')
    need(type(envelopes) is list and len(envelopes)<=MAX_ITEMS,'invalid signed prefix size')
    seen=set()
    for env in envelopes:
        eid=digest(env);need(eid not in seen,'duplicate signed envelope replay');seen.add(eid)
    mh=hashlib.sha256(auth._canonical(manifest)).hexdigest()
    # Same exact baseline actor HMAC/chain implementation; completion gate
    # requires final verification, while this audit intentionally supports prefixes.
    return auth._authenticate(mh,envelopes,keys),completion.Manifest.parse(manifest),mh
def _decision(d):
    exact(d,DECISION_FIELDS);need(type(d['version']) is int and d['version']==1,'invalid decision version')
    text(d['disposition_id']);text(d['actor']);sha(d['card_id']);optional_sha(d['scope_sha256'])
    optional_sha(d['before_artifact_sha256']);sha(d['after_artifact_sha256']);optional_sha(d['change_evidence_sha256'])
    need(type(d['next_action']) is str and d['next_action'] in ACTIONS,'invalid decision action')
    text(d['reason'],1000);return dict(d)
def _event(e,m):
    need(type(e) is dict and completion.COMMON<=set(e) and all(completion.valid_text(e[k]) for k in completion.COMMON),'invalid event identity')
    k=e['kind'];a=e['actor'];need(k in PREFIX_KINDS and completion.exact_keys(e,completion.COMMON|completion.KEYS[k]),'invalid prefix event kind/schema')
    need(e['run_id']==m.run and a in (m.verifiers if k=='verdict' else m.workers),'wrong event run or role')
    for f in ('artifact_sha256','evidence_sha256'):
        if f in e:sha(e[f])
    for f in ('fact','offer','receipt','disposition'):
        if f in e:text(e[f])
    if k=='hypothesis':text(e['text'],1000)
    elif k=='offer':need(completion.string_set(e['recipients'],1)<=m.workers-{a},'invalid recipients')
    elif k=='disposition':
        need(type(e['outcome']) is str and e['outcome'] in ('adopted','rejected'),'invalid disposition outcome')
        text(e['reason'],1000)
    elif k=='verdict':need(type(e['passed']) is bool,'invalid verdict boolean')
def audit(data,keys):
    cards_v2._bound(data);need(len(canonical(data))<=MAX_BYTES,'input exceeds bound')
    exact(data,'version manifest envelopes cards decisions blobs');need(type(data['version']) is int and data['version']==1,'invalid input version')
    events,m,mh=_auth(data['manifest'],data['envelopes'],keys)
    card_report=cards_v2.audit(dict(version=2,cards=data['cards'],target=None))
    card_map={x['card_id']:x for x in card_report['cards']};scopes=collections.defaultdict(list)
    for x in card_map.values():scopes[x['scope_sha256']].append(x)
    advice={k:cards_v2._advice(v,v[0]['card']['scope'])[0] for k,v in scopes.items()}
    blobs=data['blobs'];need(type(blobs) is dict and len(blobs)<=MAX_ITEMS,'invalid blob map')
    validated_blobs=set()
    for k,v in blobs.items():
        sha(k);body=_hex_bytes(v,1,1024*1024)
        need(hashlib.sha256(body).hexdigest()==k,'blob SHA mismatch');validated_blobs.add(k)
    raw_decisions=data['decisions'];need(type(raw_decisions) is list and len(raw_decisions)<=MAX_ITEMS,'invalid decisions list')
    decisions={}
    for d in raw_decisions:
        d=_decision(d);did=digest(d);need(did not in decisions,'duplicate decision digest')
        decisions[did]=d
    ids=set();hypotheses=set();facts=set();offers={};obligations={};receipts={};dispositions={};used_decisions=set()
    for position,e in enumerate(events,1):
        _event(e,m);kind=e['kind'];eid=e['id'];actor=e['actor']
        need(eid not in ids,'duplicate event ID');ids.add(eid)
        if kind=='hypothesis':
            need(not offers and actor not in hypotheses,'late or duplicate hypothesis');hypotheses.add(actor)
        elif kind=='offer':
            need(hypotheses==m.workers,'all hypotheses must precede offers')
            cid=e['evidence_sha256'];is_failure=e['fact'].startswith('failure-card:')
            if is_failure:need(e['fact']=='failure-card:'+cid+':'+eid,'offer fact/card identity mismatch')
            need(e['fact'] not in facts,'duplicate offer fact');facts.add(e['fact'])
            need(len(obligations)+len(e['recipients'])<=MAX_ITEMS,'offer obligations exceed bound')
            offers[eid]=e
            for who in e['recipients']:obligations[(eid,who)]=dict(offer=e,recipient=who,receipt=None,disposition=None,verdict=None,decision_sha256=None,decision=None,offer_position=position,is_failure=is_failure)
        elif kind=='receipt':
            key=(e['offer'],actor);need(key in obligations and obligations[key]['receipt'] is None,'receipt not for prior addressed offer or duplicate')
            link=obligations[key];link['receipt']=e;receipts[eid]=link
        elif kind=='disposition':
            ref=e['receipt'];need(ref in receipts,'disposition missing prior receipt')
            link=receipts[ref];need(link['recipient']==actor and link['disposition'] is None,'wrong or duplicate disposition')
            link['disposition']=e;dispositions[eid]=link
            reason=e['reason']
            if reason.startswith('decision:'):
                need(link['is_failure'],'failure decision attached to nonfailure offer')
                did=sha(reason[len('decision:'):]);link['decision_sha256']=did
                if did in decisions:
                    need(did not in used_decisions,'decision reused')
                    d=decisions[did];used_decisions.add(did)
                    cid=link['offer']['evidence_sha256'];card=card_map.get(cid)
                    need(d['disposition_id']==eid and d['actor']==actor and d['card_id']==cid and d['after_artifact_sha256']==e['artifact_sha256'],'foreign signed decision binding')
                    need(d['scope_sha256']==(card['scope_sha256'] if card else None),'decision scope mismatch')
                    if d['next_action']=='AVOID_REPEAT_ADVISORY':
                        need(card is not None and card['confirmed'] and card['card']['classification']=='COUNTEREXAMPLE' and advice[card['scope_sha256']]=='AVOID_EXACT_REPEAT_ADVISORY','unsupported avoid advisory')
                    link['decision']=d
        else:
            ref=e['disposition'];need(ref in dispositions,'verdict missing prior disposition')
            link=dispositions[ref];need(link['verdict'] is None and e['artifact_sha256']==link['disposition']['artifact_sha256'],'duplicate verdict or artifact mismatch')
            link['verdict']=e
    need(used_decisions==set(decisions),'unbound provided decision')
    results=[];normal_results=[];semantic_seen=set();recipient_seen=set();duplicate_semantic=0
    for (offer_id,recipient),link in obligations.items():
        offer=link['offer'];cid=offer['evidence_sha256'];card=card_map.get(cid);rec=link['receipt'];disp=link['disposition'];verdict=link['verdict'];dec=link['decision']
        gaps=[];artifact_present=False;verdict_blob=False;evidence_present=False
        if not link['is_failure']:
            normal_results.append(dict(offer_id=offer_id,producer=offer['actor'],recipient=recipient,receipt_id=None if rec is None else rec['id'],disposition_id=None if disp is None else disp['id'],verdict_id=None if verdict is None else verdict['id'],disposition_outcome=None if disp is None else disp['outcome'],verdict_passed=None if verdict is None else verdict['passed'],semantic_credit=0,causal_credit=0))
            continue
        if card is None:gaps.append('card_missing')
        else:
            c=card['card'];evidence=c['evidence_sha256']
            evidence_present=evidence is not None and (evidence in validated_blobs or card['confirmed'])
            if evidence is None:gaps.append('card_evidence_unknown')
            elif not evidence_present:gaps.append('card_evidence_blob_missing')
        if rec is None:gaps.append('receipt_missing')
        if disp is None:gaps.append('disposition_missing')
        else:
            artifact_present=disp['artifact_sha256'] in validated_blobs
            if not artifact_present:gaps.append('artifact_blob_missing')
            if link['decision_sha256'] is not None and dec is None:gaps.append('signed_decision_missing')
        if verdict is None:gaps.append('verdict_missing')
        else:
            verdict_blob=verdict['evidence_sha256'] in validated_blobs
            if not verdict_blob:gaps.append('verdict_evidence_blob_missing')
        if dec is not None:
            if dec['before_artifact_sha256'] is not None and dec['before_artifact_sha256'] not in validated_blobs:gaps.append('before_artifact_blob_missing')
            if dec['change_evidence_sha256'] is not None and dec['change_evidence_sha256'] not in validated_blobs:gaps.append('change_evidence_blob_missing')
        if rec is None:state='MISSING_RECEIPT'
        elif disp is None:state='MISSING_DISPOSITION'
        elif disp['outcome']=='rejected':state='REJECTED'
        elif verdict is None:state='MISSING_VERDICT'
        elif verdict['passed'] is False:state='VERDICT_FALSE'
        elif gaps:state='INCOMPLETE_LINK'
        else:state='COMPLETE_LINK_UNVERIFIED'
        semantic_credit=0;duplicate=False;semantic_sha=None
        if card is not None:
            c=card['card'];semantic_sha=digest(dict(scope_sha256=card['scope_sha256'],classification=c['classification'],observation_sha256=c['observation_sha256'],expected_sha256=c['expected_sha256']))
            if state=='COMPLETE_LINK_UNVERIFIED' and card['confirmed'] and c['classification']=='COUNTEREXAMPLE' and advice[card['scope_sha256']]=='AVOID_EXACT_REPEAT_ADVISORY':
                recipient_seen.add((recipient,semantic_sha))
                if semantic_sha in semantic_seen:duplicate=True;duplicate_semantic+=1
                else:semantic_seen.add(semantic_sha);semantic_credit=1
        results.append(dict(offer_id=offer_id,producer=offer['actor'],recipient=recipient,card_id=cid,scope_sha256=None if card is None else card['scope_sha256'],
                      offer_position=link['offer_position'],receipt_id=None if rec is None else rec['id'],disposition_id=None if disp is None else disp['id'],
                      verdict_id=None if verdict is None else verdict['id'],verifier=None if verdict is None else verdict['actor'],
                      disposition_outcome=None if disp is None else disp['outcome'],verdict_passed=None if verdict is None else verdict['passed'],
                      artifact_sha256=None if disp is None else disp['artifact_sha256'],artifact_blob_verified=artifact_present,
                      verdict_evidence_blob_verified=verdict_blob,card_evidence_bytes_verified=evidence_present,
                      decision_sha256=link['decision_sha256'],decision_bound=dec is not None,decision=dec,
                      proof_basis=None if card is None else card['proof_basis'],exact_scope_advice=None if card is None else advice[card['scope_sha256']],
                      status=state,gaps=gaps,semantic_sha256=semantic_sha,semantic_credit=semantic_credit,duplicate_semantic_link=duplicate,causal_credit=0,automatic_stop_allowed=False))
    status_counts=dict(collections.Counter(x['status'] for x in results))
    report=dict(version=1,manifest_sha256=mh,input_sha256=digest(data),authenticated_prefix=True,chronological_order='CALLER_SUPPLIED_STRUCTURAL_ORDER_NOT_GLOBAL_ATTESTATION',
                expected_hypotheses=len(m.workers),observed_hypotheses=len(hypotheses),missing_hypotheses=sorted(m.workers-hypotheses),
                envelopes=len(events),duplicate_envelope_count=0,offers=len(offers),recipient_obligations=len(obligations),failure_recipient_obligations=len(results),nonfailure_recipient_obligations=len(normal_results),failure_offer_count=sum(e['fact'].startswith('failure-card:') for e in offers.values()),nonfailure_offer_count=sum(not e['fact'].startswith('failure-card:') for e in offers.values()),status_counts=status_counts,links=results,nonfailure_links=normal_results,
                status='INCOMPLETE' if hypotheses!=m.workers or not results or any(x['status']!='COMPLETE_LINK_UNVERIFIED' or x['gaps'] for x in results) else 'COMPLETE_DECLARED_UNVERIFIED',
                supplied_card_count=len(card_map),unused_card_ids=sorted(set(card_map)-{e['evidence_sha256'] for e in offers.values() if e['fact'].startswith('failure-card:')}),
                supplied_blob_count=len(validated_blobs),all_supplied_blob_hashes_verified=True,bound_decisions=len(used_decisions),
                unique_semantic_credit_count=len(semantic_seen),duplicate_semantic_link_count=duplicate_semantic,distinct_recipient_semantic_link_count=len(recipient_seen),causal_credit=0,
                comparison_certified=False,automatic_stop_allowed=False,identity_attested=False,
                limitations=['HMAC proves supplied key holder and actor-local chain, not independent human/model identity or global chronology.',
                             'Blob hashes establish supplied byte identity only; generic evidence and verdict truth remain unverified.',
                             'Semantic credit is one structurally linked exact public failure content/outcome globally; distinct recipient delivery counted separately, never causal contribution or permission to stop.'])
    report['report_sha256']=digest(report);return report
def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('input');ap.add_argument('--keys',required=True);args=ap.parse_args(argv)
    try:
        with open(args.input,'rb') as f:raw=f.read(MAX_BYTES+1)
        need(len(raw)<=MAX_BYTES,'input exceeds bound')
        with open(args.keys,'rb') as f:k=f.read(1024*1024+1)
        need(len(k)<=1024*1024,'key file exceeds bound')
        print(canonical(audit(parse_json(raw),parse_keys(k))).decode('utf-8'))
    except (ValueError,OSError,TypeError,UnicodeError,OverflowError,RecursionError) as e:
        print('invalid failure links: '+str(e),file=sys.stderr);return 2
    return 0
if __name__=='__main__':raise SystemExit(main())
