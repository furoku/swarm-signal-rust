"""Exact-scope failure evidence, built-in public replay only; never auto-stop."""
import argparse,hashlib,json,re,sys
import public_failure_card as public
MAX_BYTES=32*1024*1024
MAX_CARDS=10000
SHA=re.compile(r'[0-9a-f]{64}\Z')
ID=re.compile(r'[A-Za-z0-9][A-Za-z0-9._:@/-]{0,199}\Z')
HEX=re.compile(r'[0-9a-f]+\Z')
SCOPE_FIELDS='task_sha256 input_sha256 method_id method_sha256 criterion_sha256 environment_sha256 conditions'
CARD_FIELDS='version scope classification observation_sha256 expected_sha256 evidence_sha256 reproduction confidence reason'
REPRO_FIELDS='kind method fixture criterion evidence_hex steps_sha256'
CLASSES=('COUNTEREXAMPLE','CONDITIONAL_FAILURE','SLOW','UNKNOWN','PASS')
def need(ok,reason):
    if not ok:raise ValueError(reason)
def exact(v,names,label):
    need(type(v) is dict and set(v)==set(names.split()),label+': missing or unknown fields')
def sha(v,label):
    need(type(v) is str and SHA.fullmatch(v) is not None and v!='0'*64,label+': invalid digest')
    return v
def ident(v,label):
    need(type(v) is str and ID.fullmatch(v) is not None,label+': invalid bounded ASCII identity')
    return v
def text(v,label,maximum=512,allow_empty=False):
    need(type(v) is str and (0 if allow_empty else 1)<=len(v)<=maximum and (v=='' or v.isprintable()),label+': invalid bounded text')
    if not allow_empty:need(bool(v.strip()),label+': empty text')
    try:v.encode('utf-8')
    except UnicodeError as e:raise ValueError(label+': invalid UTF-8') from e
    return v
def canonical(v):
    try:return public.canonical(v)
    except (ValueError,TypeError,UnicodeError,OverflowError,RecursionError) as e:raise ValueError('invalid canonical content') from e
def digest(v):return hashlib.sha256(canonical(v)).hexdigest()
def _pairs(items):
    out={}
    for k,v in items:
        need(k not in out,'duplicate JSON member');out[k]=v
    return out
def _number(raw):
    need(len(raw)<=20,'integer overflow');v=int(raw);need(abs(v)<2**63,'integer overflow');return v
def _bad(_):raise ValueError('nonfinite or noninteger JSON')
def _bound(v):
    stack=[(v,0)];nodes=0
    while stack:
        x,depth=stack.pop();nodes+=1
        need(depth<=32 and nodes<=2_000_000,'JSON structure exceeds bound')
        if type(x) is dict:
            for k,y in x.items():
                need(type(k) is str and len(k)<=512,'invalid JSON key');stack.append((y,depth+1))
        elif type(x) is list:stack.extend((y,depth+1) for y in x)
        elif type(x) is int:need(abs(x)<2**63,'integer overflow')
        elif type(x) is str:need(len(x)<=MAX_BYTES,'string exceeds bound')
        else:need(x is None or type(x) is bool,'invalid JSON type')
def parse_json(raw):
    try:
        if type(raw) is bytes:raw=raw.decode('utf-8')
        need(type(raw) is str and len(raw.encode('utf-8'))<=MAX_BYTES,'invalid raw input size')
        v=json.loads(raw,object_pairs_hook=_pairs,parse_int=_number,parse_float=_bad,parse_constant=_bad)
        _bound(v);return v
    except (UnicodeError,TypeError,OverflowError,RecursionError) as e:raise ValueError('invalid JSON') from e
def normalize_scope(s):
    exact(s,SCOPE_FIELDS,'scope')
    for k in ('task_sha256','input_sha256','method_sha256','criterion_sha256','environment_sha256'):sha(s[k],k)
    ident(s['method_id'],'method_id')
    cond=s['conditions'];need(type(cond) is dict and len(cond)<=16,'conditions: invalid size or type')
    for k,v in cond.items():
        text(k,'condition key',80);text(v,'condition value',512,allow_empty=True)
    return dict(s,conditions=dict(cond))
def public_scope(method,fixture,criterion=public.CRITERION):
    ident(method,'method');ident(fixture,'fixture');ident(criterion,'criterion')
    need(method in public.METHODS and fixture in public.FIXTURES and criterion==public.CRITERION,'unapproved public replay')
    return dict(task_sha256=digest({'kind':'PUBLIC_FIXTURE','fixture':fixture}),
                input_sha256=digest(public.FIXTURES[fixture]),method_id=method,
                method_sha256=digest({'method':method}),criterion_sha256=digest({'criterion':criterion}),
                environment_sha256=digest({'environment':'public-failure-card-v1'}),conditions={'fixture':fixture})
def _steps(method,fixture,criterion):
    return digest(dict(kind='PUBLIC_FIXTURE',method=method,fixture=fixture,criterion=criterion))
def public_card(method,fixture,criterion=public.CRITERION):
    """Construct fixed allowlisted local demonstrator card; no caller program."""
    scope=public_scope(method,fixture,criterion)
    evidence_sha,body=public.observe(method,fixture,criterion)
    v=json.loads(body)
    proof=public.verify(evidence_sha,body)
    need(proof['status'] in ('independently-reproduced-failure','independently-reproduced-pass'),'existing replay failed')
    return dict(version=2,scope=scope,classification='COUNTEREXAMPLE' if v['status']=='observed-failure' else 'PASS',
                observation_sha256=digest({'equal':v['observed_equal']}),expected_sha256=digest({'equal':v['expected_equal']}),
                evidence_sha256=evidence_sha,reproduction=dict(kind='PUBLIC_FIXTURE',method=method,fixture=fixture,criterion=criterion,evidence_hex=body.hex(),steps_sha256=_steps(method,fixture,criterion)),
                confidence='ASSERTED',reason=None)
def _validate_card(card):
    exact(card,CARD_FIELDS,'card');need(type(card['version']) is int and card['version']==2,'invalid card version')
    scope=normalize_scope(card['scope'])
    classification=card['classification'];need(type(classification) is str and classification in CLASSES,'invalid classification')
    if card['reason'] is not None:text(card['reason'],'reason')
    r=card['reproduction'];exact(r,REPRO_FIELDS,'reproduction')
    if classification=='UNKNOWN':
        need(card['confidence']=='UNKNOWN' and card['reason'] is not None,'unknown card needs reason and unknown confidence')
        need(all(card[k] is None for k in ('observation_sha256','expected_sha256','evidence_sha256')),'unknown card cannot assert observed evidence')
        need(r['kind']=='NONE' and all(r[k] is None for k in ('method','fixture','criterion','evidence_hex','steps_sha256')),'unknown repro must be NONE only')
        basis='UNKNOWN';confirmed=False;status=None
    else:
        need(card['confidence']=='ASSERTED','known evidence remains asserted confidence')
        for k in ('observation_sha256','expected_sha256','evidence_sha256'):sha(card[k],k)
        if classification!='PASS':need(card['observation_sha256']!=card['expected_sha256'],'failure observation must differ from expected')
        if r['kind']=='DECLARED':
            need(all(r[k] is None for k in ('method','fixture','criterion','evidence_hex')),'declared reproduction cannot inject method or bytes')
            sha(r['steps_sha256'],'steps_sha256')
            basis='ASSERTED_UNVERIFIED';confirmed=False;status=None
        elif r['kind']=='PUBLIC_FIXTURE':
            need(classification in ('COUNTEREXAMPLE','PASS'),'public replay only precise pass or counterexample')
            approved_scope=public_scope(r['method'],r['fixture'],r['criterion'])
            need(canonical(scope)==canonical(approved_scope),'public fixture scope mismatch')
            sha(r['steps_sha256'],'steps_sha256')
            need(r['steps_sha256']==_steps(r['method'],r['fixture'],r['criterion']),'public replay steps mismatch')
            evidence_hex=r['evidence_hex']
            need(type(evidence_hex) is str and 2<=len(evidence_hex)<=4096 and len(evidence_hex)%2==0 and HEX.fullmatch(evidence_hex) is not None,'invalid public replay bytes')
            body=bytes.fromhex(evidence_hex)
            actual_sha,actual_body=public.observe(r['method'],r['fixture'],r['criterion'])
            replay=public.verify(card['evidence_sha256'],body)
            need(actual_sha==card['evidence_sha256'] and actual_body==body,'public evidence does not equal actual replay')
            values=json.loads(actual_body)
            status='independently-reproduced-failure' if values['status']=='observed-failure' else 'independently-reproduced-pass'
            need(replay['status']==status and replay.get('scope')==[r['method'],r['criterion'],r['fixture']],'public verifier rejected replay')
            need(classification==('COUNTEREXAMPLE' if status.endswith('failure') else 'PASS'),'public classification mismatch')
            need(card['observation_sha256']==digest({'equal':values['observed_equal']}) and card['expected_sha256']==digest({'equal':values['expected_equal']}),'public observation/expectation mismatch')
            basis='BUILTIN_PUBLIC_FIXTURE_REPLAY';confirmed=True
        else:raise ValueError('known evidence must use DECLARED or PUBLIC_FIXTURE')
    normalized=dict(card,scope=scope,reproduction=dict(r))
    return normalized,basis,confirmed,status
def _advice(matching,target):
    if target is None:return 'NO_TARGET',[]
    if not matching:return 'EXPLORE',[]
    failures=[x for x in matching if x['confirmed'] and x['card']['classification']=='COUNTEREXAMPLE']
    known=[x for x in matching if x['card']['classification']!='UNKNOWN']
    conflicting=set()
    if failures:
        first=failures[0]['card']
        expected_pair=(first['observation_sha256'],first['expected_sha256'])
        for x in known:
            c=x['card']
            pair=(c['observation_sha256'],c['expected_sha256'])
            if c['classification']=='PASS' or pair!=expected_pair or c['classification'] not in ('COUNTEREXAMPLE',):
                conflicting.add(x['card_id'])
        if conflicting:
            conflicting.update(x['card_id'] for x in failures)
            return 'CONFLICT_RETEST',sorted(conflicting)
        # An unknown matching report is not contradictory evidence; still
        # conservative: a precise repeated failure advisory only when every
        # other matching assertion is consistent known failure evidence.
        if len(known)!=len(matching):return 'RETEST',[]
        return 'AVOID_EXACT_REPEAT_ADVISORY',[]
    # Even mutually contradictory unverified assertions are a reason to retest,
    # but cannot establish a failure or suppress any independent branch.
    has_pass=any(x['card']['classification']=='PASS' for x in known)
    has_failure=any(x['card']['classification']!='PASS' for x in known)
    pairs={(x['card']['observation_sha256'],x['card']['expected_sha256']) for x in known}
    if (has_pass and has_failure) or len(pairs)>1:
        return 'CONFLICT_RETEST',sorted(x['card_id'] for x in known)
    return ('EXPLORE' if known and all(x['card']['classification']=='PASS' for x in known) and len(known)==len(matching) else 'RETEST'),[]
def audit(data):
    _bound(data);need(len(canonical(data))<=MAX_BYTES,'input exceeds bound')
    exact(data,'version cards target','input');need(type(data['version']) is int and data['version']==2,'invalid version')
    cards=data['cards'];need(type(cards) is list and len(cards)<=MAX_CARDS,'invalid card list')
    target=None if data['target'] is None else normalize_scope(data['target'])
    target_sha=None if target is None else digest(target)
    unique={}
    for card in cards:
        normalized,basis,confirmed,status=_validate_card(card)
        card_id=digest(normalized);scope_sha=digest(normalized['scope'])
        if card_id in unique:
            need(canonical(unique[card_id]['card'])==canonical(normalized),'card digest collision')
            continue
        matches=target is not None and scope_sha==target_sha and canonical(normalized['scope'])==canonical(target)
        unique[card_id]=dict(card_id=card_id,scope_sha256=scope_sha,card=normalized,proof_basis=basis,confirmed=confirmed,
                             actual_replay_status=status,matching_target=matches,identity_attested=False)
    entries=[unique[k] for k in sorted(unique)]
    matching=[x for x in entries if x['matching_target']]
    advice,conflicts=_advice(matching,target)
    confirmed=[x for x in entries if x['confirmed']]
    result=dict(version=2,submitted_count=len(cards),unique_count=len(entries),duplicate_count=len(cards)-len(entries),
                matching_count=len(matching),nonmatching_count=len(entries)-len(matching),unique_card_ids=list(sorted(unique)),
                target=target,target_scope_sha256=target_sha,cards=entries,confirmed_count=len(confirmed),
                confirmed_failure_count=sum(x['card']['classification']=='COUNTEREXAMPLE' for x in confirmed),
                confirmed_pass_count=sum(x['card']['classification']=='PASS' for x in confirmed),
                matching_confirmed_failure_count=sum(x['confirmed'] and x['card']['classification']=='COUNTEREXAMPLE' for x in matching),
                matching_confirmed_pass_count=sum(x['confirmed'] and x['card']['classification']=='PASS' for x in matching),
                conflict_card_ids=conflicts,advice=advice,comparison_certified=False,automatic_stop_allowed=False,
                identity_attested=False,proof_limit='Built-in replay checks precise public fixture only; generic hashes are assertions, never broad pruning or authorization.',
                input_sha256=digest(data))
    result['report_sha256']=digest(result)
    return result
def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('input');args=ap.parse_args(argv)
    try:
        with open(args.input,'rb') as f:raw=f.read(MAX_BYTES+1)
        need(len(raw)<=MAX_BYTES,'invalid raw input size')
        print(canonical(audit(parse_json(raw))).decode('utf-8'))
    except (ValueError,OSError,TypeError,UnicodeError,OverflowError,RecursionError) as e:
        print('invalid failure cards: '+str(e),file=sys.stderr);return 2
    return 0
if __name__=='__main__':raise SystemExit(main())
