"""Descriptive predeclared opportunity accounting; no causal or receipt attestation."""
import hashlib,json,re
from fractions import Fraction
MAX=10000
H=re.compile('[0-9a-f]{64}\\Z')
def exact(d,names):
    if type(d) is not dict or set(d)!=set(names.split()):raise ValueError('invalid fields')
def digest(x):
    if type(x) is not str or not H.fullmatch(x) or x=='0'*64:raise ValueError('invalid digest')
    return x
def optional(x):return None if x is None else digest(x)
def token(x):
    if type(x) is not str or not x.strip() or len(x)>200:raise ValueError('invalid identity')
    return x
def canonical(x):return json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode('utf-8')
def plan_digest(p):return hashlib.sha256(canonical(p)).hexdigest()
def summarize(p,rows):
    exact(p,'version run_id source opportunities');token(p['run_id'])
    if type(p['version']) is not int or p['version']!=1 or p['source'] not in ('SYNTHETIC','DECLARED_REAL'):raise ValueError('invalid plan')
    if type(p['opportunities']) is not list or not 2<=len(p['opportunities'])<=MAX or type(rows) is not list or len(rows)>MAX:raise ValueError('invalid bounded input')
    expected={};groups={'before':[],'after':[]}
    for item in p['opportunities']:
        exact(item,'id cohort scope_sha256 card_sha256');i=token(item['id']);c=item['cohort'];digest(item['scope_sha256']);digest(item['card_sha256'])
        if i in expected or type(c) is not str or c not in groups:raise ValueError('invalid opportunity')
        expected[i]=item;groups[c].append(i)
    if not all(groups.values()):raise ValueError('empty cohort')
    ph=plan_digest(p);seen={};duplicates=0;used_outcome_evidence={}
    for row in rows:
        exact(row,'id plan_sha256 scope_sha256 card_sha256 state outcome evidence_sha256 exposure receipt_evidence_sha256 duration_ns')
        i=token(row['id']);e=expected.get(i)
        if e is None or row['plan_sha256']!=ph or row['scope_sha256']!=e['scope_sha256'] or row['card_sha256']!=e['card_sha256']:raise ValueError('wrong opportunity binding')
        if row['state'] not in ('PENDING','CENSORED','TERMINAL') or row['outcome'] not in ('REPEAT','ALTERNATE','OTHER','UNKNOWN') or row['exposure'] not in ('BEFORE_ACTION','AFTER_ACTION','UNKNOWN'):raise ValueError('invalid observation')
        if row['state']!='TERMINAL' and row['outcome']!='UNKNOWN':raise ValueError('nonterminal outcome')
        optional(row['evidence_sha256']);optional(row['receipt_evidence_sha256']);t=row['duration_ns']
        if t is not None and (type(t) is not int or not 0<=t<=10**18):raise ValueError('invalid duration')
        if i in seen:
            if canonical(row)!=canonical(seen[i]):raise ValueError('conflicting observation')
            duplicates+=1;continue
        ed=row['evidence_sha256']
        if ed is not None and ed in used_outcome_evidence and used_outcome_evidence[ed]!=i:raise ValueError('outcome evidence reused across opportunities')
        if ed is not None:used_outcome_evidence[ed]=i
        seen[i]=row
    def counts(ids):
        r=dict(planned=len(ids),observed=0,repeat=0,alternate=0,other=0,unknown=0,missing=0,pending=0,censored=0,declared_before_action=0,declared_after_action=0,exposure_unknown=0,declared_duration_count=0,declared_duration_ns_sum=0)
        for i in ids:
            row=seen.get(i)
            if row is None:r['missing']+=1;r['unknown']+=1;r['exposure_unknown']+=1;continue
            r['observed']+=1
            if row['state']=='PENDING':r['pending']+=1
            elif row['state']=='CENSORED':r['censored']+=1
            if row['state']=='TERMINAL' and row['evidence_sha256'] and row['outcome']!='UNKNOWN':r[row['outcome'].lower()]+=1
            else:r['unknown']+=1
            if row['receipt_evidence_sha256'] and row['exposure']!='UNKNOWN':r['declared_'+row['exposure'].lower()]+=1
            else:r['exposure_unknown']+=1
            if row['duration_ns'] is not None and row['state']=='TERMINAL' and row['evidence_sha256']:
                r['declared_duration_count']+=1;r['declared_duration_ns_sum']+=row['duration_ns']
        bounds=(Fraction(r['repeat'],r['planned']),Fraction(r['repeat']+r['unknown'],r['planned']))
        r['repeat_fraction_bounds']=[float(t) for t in bounds];r['declared_duration_ns_sum']=str(r['declared_duration_ns_sum']);return r,bounds
    result={};bounds={}
    for c,ids in groups.items():result[c],bounds[c]=counts(ids)
    a,b=bounds['after'],bounds['before']
    strata={}
    for i,e in expected.items():
        key=(e['scope_sha256'],e['card_sha256']);strata.setdefault(key,{'before':[],'after':[]})[e['cohort']].append(i)
    strata_report=[];balanced=True
    for key,value in sorted(strata.items()):
        before=value['before'];after=value['after'];balanced &= Fraction(len(before),len(groups['before']))==Fraction(len(after),len(groups['after']))
        br,bb=counts(before) if before else (None,None);ar,ab=counts(after) if after else (None,None)
        strata_report.append(dict(scope_sha256=key[0],card_sha256=key[1],before=br,after=ar,after_minus_before_bounds=None if ab is None or bb is None else [float(ab[0]-bb[1]),float(ab[1]-bb[0])]))
    return dict(version=1,plan_sha256=ph,source=p['source'],cohorts=result,duplicate_rows=duplicates,strata=strata_report,comparison_scope_status='MATCHED_SCOPE_WEIGHTS' if balanced else 'UNMATCHED_SCOPE_COMPOSITION',after_minus_before_bounds=[float(a[0]-b[1]),float(a[1]-b[0])] if balanced else None,causal_effect_verified=False,receipt_authentication_verified=False,observation_evidence_verified=False,comparison_certified=False,automatic_stop_allowed=False,measurement_scope='DECLARED_OBSERVATIONS_ONLY_NOT_ACTUAL_EXPOSURE_OR_CAUSAL_EFFECT')
