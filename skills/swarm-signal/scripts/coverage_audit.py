"""v19 structural trial/usage coverage audit, local read-only, no certification."""
import argparse,collections,hashlib,json,re,sys
import real_trial_plan as plans
import usage_receipts as usage
MAX_BYTES=32*1024*1024
MAX_VALUE=2**63-1
SHA=re.compile(r'[0-9a-f]{64}\Z')
OUTCOMES=('pending','success','failed','timeout','budget-exhausted','cancelled')
TOKENS=usage.TOKENS
DURATIONS=usage.DURATIONS
ROW_FIELDS='trial_id plan_sha256 run_sha256 outcome outcome_evidence_sha256 usage model_sha256 tools_sha256 environment_sha256 quality human_interventions unknown_reason'
IDENTITY_FIELDS=('model_sha256','tools_sha256','environment_sha256')
def need(ok,reason):
    if not ok:raise ValueError(reason)
def fields(v,names,label):
    need(type(v) is dict and set(v)==set(names.split()),label+': missing or unknown fields')
def sha(v,label):
    need(type(v) is str and SHA.fullmatch(v) is not None and v!='0'*64,label+': invalid SHA256')
    return v
def text(v,label):
    need(type(v) is str and 0<len(v)<=512 and v.strip()==v and v.isprintable(),label+': required bounded reason')
    try:v.encode('utf-8')
    except UnicodeError as e:raise ValueError(label+': invalid UTF-8') from e
    return v
def uint(v,label):
    need(type(v) is int and 0<=v<=MAX_VALUE,label+': invalid bounded integer')
    return v
def wire(v):
    try:return usage.wire(v)
    except (ValueError,TypeError,UnicodeError,OverflowError,RecursionError) as e:raise ValueError('invalid canonical content') from e
def digest(v):return hashlib.sha256(wire(v)).hexdigest()
def _pairs(items):
    out={}
    for k,v in items:
        need(k not in out,'duplicate JSON member');out[k]=v
    return out
def _integer(raw):
    need(len(raw)<=20,'integer overflow');x=int(raw);need(-MAX_VALUE<=x<=MAX_VALUE,'integer overflow');return x
def _float(_):raise ValueError('noninteger JSON number')
def _constant(_):raise ValueError('nonfinite JSON')
def _shape_bound(v):
    stack=[(v,0)];nodes=0
    while stack:
        x,depth=stack.pop();nodes+=1
        need(depth<=32 and nodes<=2_000_000,'JSON structure exceeds bound')
        if type(x) is dict:
            for k,y in x.items():
                need(type(k) is str and len(k)<=512,'invalid JSON key');stack.append((y,depth+1))
        elif type(x) is list:
            stack.extend((y,depth+1) for y in reversed(x))
        elif type(x) is int:need(-MAX_VALUE<=x<=MAX_VALUE,'integer overflow')
        elif type(x) is str:need(len(x)<=MAX_BYTES,'string exceeds bound')
        else:need(x is None or type(x) is bool,'invalid JSON type')
def parse_json(raw):
    try:
        if type(raw) is bytes:raw=raw.decode('utf-8')
        need(type(raw) is str and len(raw.encode('utf-8'))<=MAX_BYTES,'invalid raw input size')
        result=json.loads(raw,object_pairs_hook=_pairs,parse_int=_integer,parse_float=_float,parse_constant=_constant)
        _shape_bound(result);return result
    except (UnicodeError,RecursionError,OverflowError,TypeError) as e:raise ValueError('invalid JSON') from e
def counter(v,label):
    fields(v,'value evidence_sha256 reason',label)
    if v['value'] is None:
        need(v['evidence_sha256'] is None,label+': unknown cannot assert evidence')
        text(v['reason'],label)
    else:
        uint(v['value'],label);sha(v['evidence_sha256'],label)
        need(v['reason'] is None,label+': known cannot assert unknown reason')
    return dict(v)
def checked_sum(values):
    total=0
    for x in values:total=uint(total+x,'aggregate overflow')
    return total
def reserve(seen,provider,ident,run,label):
    if ident is None:return
    key=(provider,ident)
    need(seen.get(key,run)==run,'cross-trial provider '+label+' reuse')
    seen[key]=run
def _base(cell):
    return {k:cell[k] for k in ('trial_id','plan_sha256','axis','mode','lanes','seed','resource','resource_limit')}
def _empty(cell,status):
    return dict(**_base(cell),record_status=status,outcome=None if status=='MISSING' else 'pending',run_sha256=None,
                outcome_evidence_sha256=None,usage_report=None,usage_report_sha256=None,usage_totals=None,
                quality=None,human_interventions=None,model_sha256=None,tools_sha256=None,environment_sha256=None,
                unknown_reason='no trial row submitted' if status=='MISSING' else None,measurement_gaps=['trial_row_missing' if status=='MISSING' else 'trial_pending'],
                missing_exploration_lanes=list(cell['workers']),verification_phase_missing=True,verification_terminal_receipt_missing=True,
                budget=dict(status='UNKNOWN',resource=cell['resource'],resource_limit=cell['resource_limit'],declared_value=None,unit=cell['resource'],reason='no terminal trial evidence',policy_compliance_verified=False),
                assertions_verified=False,verification_certified=False)
def _budget(cell,report,full,clock_known):
    r=cell['resource'];limit=cell['resource_limit'];value=None;reason=None
    if report is None:reason='usage receipt absent'
    elif r=='tokens':
        value=report['overall']['tokens']['total_tokens']['actual_total'] if full else None
        if value is None:reason='declared total token coverage incomplete'
    elif r=='wall_ms':
        if full and clock_known:value=report['run_wall_elapsed_ns']
        if value is None:reason='common complete run clock unavailable'
    else:reason='usage receipts do not measure synthetic evaluation count'
    status='UNKNOWN' if value is None else 'EXCEEDS' if value>(limit*1_000_000 if r=='wall_ms' else limit) else 'WITHIN_DECLARED'
    return dict(status=status,resource=r,resource_limit=limit,declared_value=value,unit='ns' if r=='wall_ms' else r,reason=reason,policy_compliance_verified=False)
def _usage(raw,row,cell,p,requests,receipts):
    need(type(raw) is dict and len(wire(raw))<=usage.MAX_BYTES,'usage: invalid or oversized raw receipt')
    report=usage.aggregate(raw) # Existing v14 validator and canonical report, untouched.
    need(raw['kind']==p['kind'],'usage kind does not match plan kind')
    need(raw['plan_sha256']==row['plan_sha256'] and raw['run_sha256']==row['run_sha256'],'usage plan/run mismatch')
    attempts={a['attempt_id']:a for a in raw['expected']}
    expected_lanes=set();verify_planned=False
    for a in raw['expected']:
        need(a['scope']==cell['trial_id'],'usage attempt scope mismatch')
        phase,lane=a['phase'],a['lane']
        if phase=='exploration':
            need(lane in cell['workers'],'exploration lane outside preregistered cell');expected_lanes.add(lane)
        elif phase=='verification':
            need(lane==p['evaluation']['verifier_id'],'verification lane differs from plan');verify_planned=True
        else:need(lane==p['trust']['operator_id'] or lane in cell['workers'],'coordination lane outside plan operator/workers')
        reserve(requests,a['provider'],a['request_id'],row['run_sha256'],'request')
    terminal={}
    for o in raw['observations']:
        if o['state']!='terminal':continue
        a=attempts[o['attempt_id']]
        reserve(requests,a['provider'],o['request_id'],row['run_sha256'],'request')
        reserve(receipts,a['provider'],o['receipt_id'],row['run_sha256'],'receipt')
        terminal[o['attempt_id']]=o # identical duplicates already validated/deduplicated by v14.
    missing_lanes=sorted(set(cell['workers'])-expected_lanes)
    terminal_lanes={attempts[k]['lane'] for k in terminal if attempts[k]['phase']=='exploration'}
    missing_terminal_lanes=sorted(set(cell['workers'])-terminal_lanes)
    verify_terminal=any(attempts[k]['phase']=='verification' for k in terminal)
    full=report['coverage']['terminal']==len(attempts) and not missing_lanes and verify_planned and verify_terminal
    gaps=[]
    if missing_lanes:gaps.append('planned_exploration_lane_missing')
    if missing_terminal_lanes:gaps.append('exploration_terminal_receipt_missing')
    if not verify_planned:gaps.append('verification_phase_missing')
    if not verify_terminal:gaps.append('verification_terminal_receipt_missing')
    if report['coverage']['missing']:gaps.append('usage_attempt_missing')
    if report['coverage']['pending']:gaps.append('usage_attempt_pending')
    if any(o['request_id'] is None for o in terminal.values()):gaps.append('unknown_provider_request_id')
    if any(o['receipt_id'] is None for o in terminal.values()):gaps.append('unknown_provider_receipt_id')
    totals={}
    for field in TOKENS+DURATIONS:
        section='tokens' if field in TOKENS else 'timing'
        v=report['overall'][section][field]
        known=v['known_attempts']>0 or v['known_subtotal_lower_bound']>0
        totals[field]=dict(known_subtotal_lower_bound=v['known_subtotal_lower_bound'] if known else None,
                           actual_total=v['actual_total'] if full else None,known_attempts=v['known_attempts'],unknown_attempts=v['unknown_attempts'],
                           scope='DECLARED_RECEIPT_ONLY')
        if v['actual_total'] is None:gaps.append('unknown_'+field)
    c=report['overall']['cost']
    cost=dict(known_subtotals=dict(c['known_subtotals']),actual_totals_by_currency=c['actual_totals_by_currency'] if full else None,known_attempts=c['known_attempts'],unknown_attempts=c['unknown_attempts'],scope='DECLARED_RECEIPT_ONLY')
    if c['actual_totals_by_currency'] is None:gaps.append('unknown_cost')
    clock=raw['run_timing']['clock_id']
    clock_known=clock is not None and report['run_wall_elapsed_ns'] is not None and all(o['timing']['clock_id']==clock and o['timing']['start_ns']['value'] is not None and o['timing']['end_ns']['value'] is not None for o in terminal.values())
    if not clock_known:gaps.append('unknown_or_mixed_run_clock')
    budget=_budget(cell,report,full,clock_known)
    if budget['status']=='UNKNOWN':gaps.append('budget_measurement_unknown')
    return dict(usage_report=report,usage_report_sha256=report['report_sha256'],usage_totals=totals,usage_cost=cost,
                missing_exploration_lanes=missing_lanes,missing_terminal_exploration_lanes=missing_terminal_lanes,
                verification_phase_missing=not verify_planned,verification_terminal_receipt_missing=not verify_terminal,
                budget=budget,usage_expected_list_complete_verified=False,measurement_gaps=gaps)
def _summary(rows):
    n=len(rows);terminal=[r for r in rows if r['record_status']=='TERMINAL']
    outcome_counts={outcome:sum(r['outcome']==outcome for r in terminal) for outcome in OUTCOMES if outcome!='pending'}
    totals={}
    for field in TOKENS+DURATIONS:
        xs=[r['usage_totals'][field] for r in terminal if r['usage_totals'] is not None]
        lower=[x['known_subtotal_lower_bound'] for x in xs if x['known_subtotal_lower_bound'] is not None]
        actual=[x['actual_total'] for x in xs if x['actual_total'] is not None]
        totals[field]=dict(known_subtotal_lower_bound=checked_sum(lower) if lower else None,
            actual_total=checked_sum(actual) if len(actual)==n else None,known_declared_trials=len(actual),unknown_trials=n-len(actual))
    by_currency=collections.defaultdict(list);known_cost_trials=0
    for r in terminal:
        c=r.get('usage_cost')
        if c is None:continue
        if c['actual_totals_by_currency'] is not None:known_cost_trials+=1
        for currency,value in c['known_subtotals'].items():by_currency[currency].append(value)
    costs={currency:checked_sum(values) for currency,values in sorted(by_currency.items())}
    return dict(expected=n,terminal=len(terminal),missing=sum(r['record_status']=='MISSING' for r in rows),
                pending=sum(r['record_status']=='PENDING' for r in rows),unknown=sum(bool(r['measurement_gaps']) for r in terminal),
                failed=outcome_counts['failed'],timeouts=outcome_counts['timeout'],cancelled=outcome_counts['cancelled'],budget_exhausted=outcome_counts['budget-exhausted'],success=outcome_counts['success'],
                quality_known=sum(r['quality'] is not None and r['quality']['value'] is not None for r in terminal),
                human_interventions_known=sum(r['human_interventions'] is not None and r['human_interventions']['value'] is not None for r in terminal),
                usage_available=sum(r['usage_report'] is not None for r in terminal),
                verification_phase_missing=sum(r['verification_phase_missing'] for r in rows),
                verification_terminal_receipt_missing=sum(r['verification_terminal_receipt_missing'] for r in rows),
                budget_status=dict(collections.Counter(r['budget']['status'] for r in rows)),usage_totals=totals,
                cost=dict(known_subtotals=costs,actual_totals_by_currency=costs if known_cost_trials==n else None,known_declared_trials=known_cost_trials,unknown_trials=n-known_cost_trials),
                measurement_basis='DECLARED_UNVERIFIED',comparison_certified=False)
def audit(data):
    _shape_bound(data);need(len(wire(data))<=MAX_BYTES,'input exceeds bound')
    fields(data,'version plan trials','input');need(type(data['version']) is int and data['version']==1,'unknown version')
    p=plans.normalize(data['plan']);matrix=plans.trial_matrix(p);plan_sha=plans.plan_digest(p)
    by_id={c['trial_id']:c for c in matrix};rows=data['trials'];need(type(rows) is list and len(rows)<=len(matrix),'invalid trial list size')
    seen={};runs=set();requests={};receipts={};projected=[]
    for row in rows:
        fields(row,ROW_FIELDS,'trial')
        ident=sha(row['trial_id'],'trial_id');need(ident in by_id and ident not in seen,'unknown or duplicate trial identity')
        cell=by_id[ident];need(sha(row['plan_sha256'],'plan_sha256')==plan_sha,'foreign plan hash')
        outcome=row['outcome'];need(type(outcome) is str and outcome in OUTCOMES,'invalid outcome')
        q=counter(row['quality'],'quality');human=counter(row['human_interventions'],'human_interventions')
        missing_id=[]
        for k in IDENTITY_FIELDS:
            if row[k] is None:missing_id.append(k)
            else:need(sha(row[k],k)==p['common'][k],'observed identity differs from plan '+k)
        unknown=row['usage'] is None or bool(missing_id)
        if unknown:text(row['unknown_reason'],'unknown_reason')
        else:need(row['unknown_reason'] is None,'unexpected unknown_reason with complete declared identity/usage')
        if outcome=='pending':
            need(row['run_sha256'] is None and row['outcome_evidence_sha256'] is None and row['usage'] is None and len(missing_id)==3 and q['value'] is None and human['value'] is None,'pending cannot assert terminal evidence')
            r=_empty(cell,'PENDING');r.update(quality=q,human_interventions=human,unknown_reason=row['unknown_reason'])
        else:
            run=sha(row['run_sha256'],'run_sha256');need(run not in runs,'duplicate run identity');runs.add(run)
            evidence=sha(row['outcome_evidence_sha256'],'outcome_evidence_sha256')
            r=_empty(cell,'TERMINAL');r.update(outcome=outcome,run_sha256=run,outcome_evidence_sha256=evidence,
                 quality=q,human_interventions=human,unknown_reason=row['unknown_reason'],**{k:row[k] for k in IDENTITY_FIELDS})
            if row['usage'] is None:
                r['measurement_gaps']=['usage_missing','planned_exploration_lane_missing','verification_phase_missing','verification_terminal_receipt_missing','budget_measurement_unknown']
                r['budget']=_budget(cell,None,False,False)
            else:r.update(_usage(row['usage'],row,cell,p,requests,receipts))
            r['measurement_gaps']+=['unknown_'+k for k in missing_id]
            if q['value'] is None:r['measurement_gaps'].append('unknown_quality')
            if human['value'] is None:r['measurement_gaps'].append('unknown_human_interventions')
            r['measurement_gaps']=sorted(set(r['measurement_gaps']))
        seen[ident]=r;projected.append(dict(trial_id=ident,plan_sha256=plan_sha,outcome=outcome,evidence_sha256=row['outcome_evidence_sha256']))
    cohort=plans.cohort_status(p,projected) # Original plan contract's coverage oracle.
    ordered=[seen[c['trial_id']] if c['trial_id'] in seen else _empty(c,'MISSING') for c in matrix]
    overall=_summary(ordered);groups=collections.defaultdict(list)
    for r in ordered:groups[(r['axis'],r['mode'],r['lanes'])].append(r)
    result=dict(version=1,kind=p['kind'],plan_sha256=plan_sha,input_sha256=digest(data),
                status='INCOMPLETE' if overall['missing'] or overall['pending'] or overall['unknown'] else 'COMPLETE_DECLARED_UNVERIFIED',
                cohort_status=cohort,overall=overall,trials=ordered,cohorts=[dict(axis=k[0],mode=k[1],lanes=k[2],**_summary(v)) for k,v in sorted(groups.items())],
                measurement_basis='CALLER_DECLARED_UNVERIFIED',comparison_certified=False,verification_certified=False,authority_verified=False,
                limitations=['Usage expected attempts are caller-declared and cannot certify complete provider telemetry.',
                             'Known outcome, quality, intervention, identity and usage evidence hashes remain unverified assertions.',
                             'No success rate, superiority, causal comparison, effective cost or policy compliance is certified.',
                             'Synthetic evaluation counts are not represented by usage receipts.'])
    result['report_sha256']=digest(result)
    return result
def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('input');args=ap.parse_args(argv)
    try:
        with open(args.input,'rb') as f:raw=f.read(MAX_BYTES+1)
        need(len(raw)<=MAX_BYTES,'invalid raw input size')
        print(wire(audit(parse_json(raw))).decode('utf-8'))
    except (ValueError,OSError,TypeError,RecursionError,OverflowError,UnicodeError) as e:
        print('invalid coverage audit: '+str(e),file=sys.stderr);return 2
    return 0
if __name__=='__main__':raise SystemExit(main())
