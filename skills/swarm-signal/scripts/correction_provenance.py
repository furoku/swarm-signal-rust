"""Signed correction/retraction route provenance; local audit, no actual delivery claim."""
import argparse,collections,hashlib,hmac,json,re,sys
import auth_gate as auth
import failure_card_v2 as v2
MAX=10000;MAX_BYTES=32*1024*1024
RECORD_FIELDS='version producer scope revision kind prior_record_sha256 prior_routes routes card_id evidence_sha256'
RECEIPT_FIELDS='version recipient record_sha256 route_sha256 state evidence_sha256'
HEX=re.compile(r'[0-9a-f]+\Z')
def need(ok,msg):
    if not ok:raise ValueError(msg)
def exact(v,names):need(type(v) is dict and set(v)==set(names.split()),'invalid exact fields')
def canonical(v):return v2.canonical(v)
def digest(v):return hashlib.sha256(canonical(v)).hexdigest()
def sha(v):return v2.sha(v,'digest')
def optional_sha(v):return None if v is None else sha(v)
def parse_json(raw):return v2.parse_json(raw)
def _message(manifest,domain,value):
    return auth._canonical(dict(domain='swarm-signal/correction-provenance/'+domain+'/v1',manifest_sha256=digest(manifest),run_id=manifest['run_id'],value=value))
def _sign(manifest,domain,value,key):
    need(auth._key(key) and len(key)<=128,'invalid key')
    return hmac.new(key,_message(manifest,domain,value),hashlib.sha256).hexdigest()
def sign_record(manifest,record,key):return dict(record=json.loads(canonical(record)),mac=_sign(manifest,'record',record,key))
def sign_receipt(manifest,receipt,key):return dict(receipt=json.loads(canonical(receipt)),mac=_sign(manifest,'receipt',receipt,key))
def record_digest(envelope):return digest(envelope)
def _blob(v,lo=1,hi=1024*1024):
    need(type(v) is str and lo*2<=len(v)<=hi*2 and len(v)%2==0 and HEX.fullmatch(v) is not None,'invalid nonempty lowercase hex bytes')
    return bytes.fromhex(v)
def parse_keys(raw):
    v=parse_json(raw);need(type(v) is dict and len(v)<=MAX,'invalid key file')
    return {a:_blob(k,32,128) for a,k in v.items()}
def _routes(routes,workers,producer,allow_empty=False):
    need(type(routes) is dict and (allow_empty or bool(routes)) and len(routes)<=MAX,'invalid routes')
    need(set(routes)<=workers-{producer},'route to wrong actor')
    for x in routes.values():sha(x)
    need(len(set(routes.values()))==len(routes),'route identity reused across recipients')
def _record(env,m,keys,workers):
    exact(env,'record mac');r=env['record'];exact(r,RECORD_FIELDS)
    need(type(r['version']) is int and r['version']==1,'invalid record version')
    producer=r['producer'];need(type(producer) is str and producer in workers,'invalid producer')
    scope=v2.normalize_scope(r['scope']);need(canonical(scope)==canonical(r['scope']),'invalid scope')
    revision=r['revision'];need(type(revision) is int and 1<=revision<=MAX,'invalid revision')
    kind=r['kind'];need(type(kind) is str and kind in ('PUBLISH','SUPERSEDE','RETRACT'),'invalid kind')
    _routes(r['routes'],workers,producer);_routes(r['prior_routes'],workers,producer,True)
    sha(r['evidence_sha256'])
    if kind=='PUBLISH':
        need(revision==1 and r['prior_record_sha256'] is None and r['prior_routes']=={},'invalid publication predecessor')
    else:
        need(revision>1,'invalid correction revision');sha(r['prior_record_sha256'])
        need(set(r['prior_routes'])==set(r['routes']),'correction must preserve every prior recipient')
        need(not set(r['prior_routes'].values())&set(r['routes'].values()),'stale prior route identity reused')
    if kind=='RETRACT':need(r['card_id'] is None,'retraction cannot assert replacement card')
    else:sha(r['card_id'])
    need(type(env['mac']) is str and hmac.compare_digest(env['mac'],_sign(m,'record',r,keys[producer])),'record authentication failed')
    return r
def _receipt(env,m,keys,workers,records):
    exact(env,'receipt mac');r=env['receipt'];exact(r,RECEIPT_FIELDS)
    need(type(r['version']) is int and r['version']==1,'invalid receipt version')
    a=r['recipient'];need(type(a) is str and a in workers,'invalid recipient')
    rid=sha(r['record_sha256']);route=sha(r['route_sha256']);need(rid in records and records[rid]['routes'].get(a)==route,'receipt not exact addressed route')
    state=r['state'];need(type(state) is str and state in ('ACKNOWLEDGED','APPLIED'),'invalid receipt state')
    if state=='APPLIED':sha(r['evidence_sha256'])
    else:optional_sha(r['evidence_sha256'])
    need(type(env['mac']) is str and hmac.compare_digest(env['mac'],_sign(m,'receipt',r,keys[a])),'receipt authentication failed')
    return r
def audit(data,keys):
    v2._bound(data);need(len(canonical(data))<=MAX_BYTES,'input exceeds bound')
    exact(data,'version manifest cards records receipts blobs');need(type(data['version']) is int and data['version']==1,'invalid version')
    m=data['manifest'];roles=auth._manifest_roles(m);workers=set(m['workers'])
    need(type(keys) is dict and set(keys)==set(roles) and all(auth._key(k) and len(k)<=128 for k in keys.values()),'invalid actor keys')
    need(len({auth._effective_key(k) for k in keys.values()})==len(keys),'equivalent keys')
    cr=v2.audit(dict(version=2,cards=data['cards'],target=None));card_map={x['card_id']:x for x in cr['cards']};scopes=collections.defaultdict(list)
    for x in card_map.values():scopes[x['scope_sha256']].append(x)
    advice={k:v2._advice(v,v[0]['card']['scope'])[0] for k,v in scopes.items()}
    blobs=data['blobs'];need(type(blobs) is dict and len(blobs)<=MAX,'invalid blobs')
    for k,body in blobs.items():sha(k);need(hashlib.sha256(_blob(body)).hexdigest()==k,'blob hash mismatch')
    records={};positions={};groups=collections.defaultdict(list);duplicate_records=0;route_owners={}
    raw=data['records'];need(type(raw) is list and len(raw)<=MAX,'invalid records')
    for i,env in enumerate(raw):
        r=_record(env,m,keys,workers);rid=record_digest(env)
        if rid in records:duplicate_records+=1;continue
        for recipient,route_sha in r['routes'].items():
            need(route_sha not in route_owners,'route identity reused across signed history')
            route_owners[route_sha]=(rid,recipient)
        records[rid]=r;positions[rid]=i;scope_sha=digest(r['scope']);groups[(r['producer'],scope_sha)].append(rid)
        if r['card_id'] in card_map:need(card_map[r['card_id']]['scope_sha256']==scope_sha and canonical(card_map[r['card_id']]['card']['scope'])==canonical(r['scope']),'card scope mismatch')
    children=collections.defaultdict(list);missing=set();out_of_order=0
    for rid,r in records.items():
        parent=r['prior_record_sha256']
        if parent is None:continue
        if parent not in records:missing.add(rid);continue
        p=records[parent]
        need(p['producer']==r['producer'] and canonical(p['scope'])==canonical(r['scope']) and p['revision']+1==r['revision'] and p['kind']!='RETRACT','foreign or stale correction predecessor')
        need(p['routes']==r['prior_routes'],'prior route identities differ')
        children[parent].append(rid)
        if positions[parent]>positions[rid]:out_of_order+=1
    receipt_map=collections.defaultdict(list);receipt_seen=set();duplicate_receipts=0
    rr=data['receipts'];need(type(rr) is list and len(rr)<=MAX,'invalid receipts')
    for env in rr:
        r=_receipt(env,m,keys,workers,records);rid=digest(env)
        if rid in receipt_seen:duplicate_receipts+=1;continue
        receipt_seen.add(rid);receipt_map[(r['record_sha256'],r['recipient'],r['state'])].append((rid,r))
    recipients=[];correction_obligations=0
    for key,rids in sorted(groups.items()):
        producer,scope_sha=key
        roots=[rid for rid in rids if records[rid]['prior_record_sha256'] is None]
        leaves=[rid for rid in rids if not children[rid]]
        conflict=len(roots)>1 or len(leaves)>1 or any(len(children[rid])>1 for rid in rids)
        pending=any(rid in missing for rid in rids)
        selected=leaves[0] if len(leaves)==1 and not conflict else None
        ordered=sorted(rids,key=lambda rid:(records[rid]['revision'],rid))
        audience=sorted({a for rid in rids for a in records[rid]['routes']})
        correction_obligations+=sum(len(records[rid]['routes']) for rid in rids if records[rid]['kind']!='PUBLISH')
        for a in audience:
            gaps=[];route_states=[]
            if conflict:gaps.append('competing_correction_chain')
            if pending:gaps.append('pending_prior')
            initial_ack=False;initial_receipt=False;latest_applied=False
            for rid in ordered:
                r=records[rid]
                if a not in r['routes']:continue
                ack=receipt_map[(rid,a,'ACKNOWLEDGED')];app=receipt_map[(rid,a,'APPLIED')]
                if len(ack)>1 or len(app)>1:gaps.append('conflicting_receipt_claims')
                route_present=r['routes'][a] in blobs
                if not route_present:gaps.append('route_blob_missing')
                if r['evidence_sha256'] not in blobs:gaps.append('record_evidence_blob_missing')
                card=card_map.get(r['card_id'])
                if r['kind']!='RETRACT':
                    if card is None:gaps.append('card_missing')
                    elif not card['confirmed'] and card['card']['evidence_sha256'] not in blobs:gaps.append('card_evidence_unresolved')
                applied=len(app)==1 and app[0][1]['evidence_sha256'] in blobs
                if app and not applied:gaps.append('application_evidence_unresolved')
                if any(x[1]['evidence_sha256'] is not None and x[1]['evidence_sha256'] not in blobs for x in ack):gaps.append('acknowledgement_evidence_unresolved')
                if r['kind']=='PUBLISH':
                    initial_ack=bool(ack);initial_receipt=bool(ack or app)
                # A later correction must not invent an original ack. But
                # every correction in the chain requires signed application.
                if (r['kind']!='PUBLISH' or rid==selected) and not applied:gaps.append('application_claim_or_evidence_missing')
                if rid==selected:latest_applied=bool(app)
                route_states.append(dict(record_sha256=rid,revision=r['revision'],kind=r['kind'],route_sha256=r['routes'][a],route_blob_verified=route_present,
                    acknowledgement_claim_present=bool(ack),application_claim_present=bool(app),application_evidence_blob_verified=applied,actual_delivery_verified=False))
            gaps=sorted(set(gaps));latest=records[selected] if selected is not None else None
            if gaps or latest is None:state='QUARANTINED';recommendation='CONFLICT_RETEST'
            elif latest['kind']=='RETRACT':state='RETRACTED';recommendation='EXPLORE'
            else:
                state='CURRENT';card=card_map[latest['card_id']]
                recommendation='AVOID_EXACT_REPEAT_ADVISORY' if card['confirmed'] and card['card']['classification']=='COUNTEREXAMPLE' and advice[scope_sha]=='AVOID_EXACT_REPEAT_ADVISORY' else 'EXPLORE'
            recipients.append(dict(producer=producer,scope_sha256=scope_sha,recipient=a,state=state,advice=recommendation,conflict=conflict,
                latest_record_sha256=selected,original_acknowledgement_claim_present=initial_ack,original_receipt_claim_present=initial_receipt,
                application_claim_present=latest_applied,gaps=gaps,route_history=route_states,actual_delivery_verified=False,actual_application_verified=False,automatic_stop_allowed=False))
    # A pending/contradictory producer chain disables stale advice for that
    # same exact recipient/scope even if another chain is otherwise current.
    quarantine={(x['scope_sha256'],x['recipient']) for x in recipients if x['state']=='QUARANTINED'}
    for x in recipients:
        if (x['scope_sha256'],x['recipient']) in quarantine and x['state']=='CURRENT':
            x['state']='QUARANTINED';x['advice']='CONFLICT_RETEST';x['gaps'].append('other_chain_quarantined')
    report=dict(version=1,manifest_sha256=digest(m),input_sha256=digest(data),records=len(records),duplicate_records=duplicate_records,
        signed_receipt_claims=len(receipt_seen),duplicate_receipts=duplicate_receipts,pending_prior_count=len(missing),pending_prior_record_ids=sorted(missing),out_of_order_count=out_of_order,
        correction_obligations=correction_obligations,recipients=recipients,quarantined_count=sum(x['state']=='QUARANTINED' for x in recipients),
        actual_delivery_verified=False,actual_application_verified=False,automatic_stop_allowed=False,comparison_certified=False,identity_attested=False,
        limitations=['Signed records commit recipient routes, not actual delivery. Signed receipts are key-holder claims; supplied evidence hashes prove bytes only.',
                     'Exact original routes including unacknowledged are preserved; no fabricated prior receipt or application.',
                     'Only existing v2 exact public replay can advise exact repeat; quarantine prevents stale advice, never stops exploration.'])
    report['report_sha256']=digest(report);return report
def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('input');ap.add_argument('--keys',required=True);args=ap.parse_args(argv)
    try:
        with open(args.input,'rb') as f:raw=f.read(MAX_BYTES+1)
        need(len(raw)<=MAX_BYTES,'input exceeds bound')
        with open(args.keys,'rb') as f:k=f.read(1024*1024+1)
        need(len(k)<=1024*1024,'key file exceeds bound')
        print(canonical(audit(parse_json(raw),parse_keys(k))).decode())
    except (ValueError,OSError,TypeError,UnicodeError,OverflowError,RecursionError) as e:
        print('invalid correction provenance: '+str(e),file=sys.stderr);return 2
    return 0
if __name__=='__main__':raise SystemExit(main())
