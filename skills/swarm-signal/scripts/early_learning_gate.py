"""Conservative arithmetic for predeclared opportunities/obligations; never a certificate."""
from fractions import Fraction
MAX=10000

def exact(d,names):
    if type(d) is not dict or set(d)!=set(names.split()):raise ValueError('invalid fields')
def ids(rows):
    if type(rows) is not list or len(rows)>MAX or any(type(x) is not str or not x.strip() or len(x)>200 for x in rows) or len(set(rows))!=len(rows):raise ValueError('invalid registry')
    return set(rows)
def observed(reg,rows,allowed):
    if type(rows) is not dict or set(rows)-reg or any(type(x) is not str or x not in allowed for x in rows.values()):raise ValueError('invalid observations')
    return rows
def assess(p,d):
    exact(p,'version opportunities warnings exclusions');exact(d,'baseline candidate warnings exclusions')
    if type(p['version']) is not int or p['version']!=1:raise ValueError('invalid version')
    o=ids(p['opportunities']);ex=ids(p['exclusions'])
    if type(p['warnings']) is not list or len(p['warnings'])>MAX:raise ValueError('invalid warning registry')
    required=[];w=[]
    for item in p['warnings']:
        exact(item,'id required')
        if type(item['required']) is not bool:raise ValueError('invalid warning qualification')
        w.append(item['id'])
        if item['required']:required.append(item['id'])
    w=ids(w);required=ids(required)
    ba=observed(o,d['baseline'],('REPEAT','OTHER','UNKNOWN'));ca=observed(o,d['candidate'],('REPEAT','OTHER','UNKNOWN'))
    wr=observed(w,d['warnings'],('ON_TIME','LATE','UNKNOWN'));er=observed(ex,d['exclusions'],('CORRECT','FALSE','UNKNOWN'))
    def bounds(rows):
        n=len(o);r=sum(v=='REPEAT' for v in rows.values());u=n-sum(v in ('REPEAT','OTHER') for v in rows.values());return r,u
    br,bu=bounds(ba);cr,cu=bounds(ca)
    reduction=None if br==0 else 1-Fraction(cr+cu,br)
    on=sum(v=='ON_TIME' for v in wr.values());missing=sum(wr.get(k,'UNKNOWN')=='UNKNOWN' for k in w);needed=sum(wr.get(k,'UNKNOWN')!='ON_TIME' for k in required)
    rate=None if not w else Fraction(on,len(w))
    f=sum(v=='FALSE' for v in er.values());u=len(ex)-sum(v in ('CORRECT','FALSE') for v in er.values());upper=None if not ex else Fraction(f+u,len(ex))
    fail=[]
    if reduction is None or reduction<Fraction(3,10):fail.append('REPEAT_REDUCTION_UNPROVEN')
    if rate is None or rate<Fraction(95,100):fail.append('WARNING_DEADLINE_TARGET_UNPROVEN')
    if needed:fail.append('REQUIRED_WARNING_LATE_OR_UNKNOWN')
    if upper is None or upper>Fraction(1,100):fail.append('FALSE_EXCLUSION_TARGET_UNPROVEN')
    if f:fail.append('FALSE_EXCLUSION_PRESENT_REVIEW_REQUIRED')
    return dict(version=1,repeat=dict(planned=len(o),baseline_repeat=br,baseline_unknown=bu,candidate_repeat=cr,candidate_unknown=cu,conservative_reduction=None if reduction is None else float(reduction)),warnings=dict(planned=len(w),on_time=on,unknown=missing,required=len(required),required_unknown_or_late=needed,on_time_fraction=None if rate is None else float(rate)),exclusions=dict(planned=len(ex),false=f,unknown=u,false_or_unknown_upper=None if upper is None else float(upper)),arithmetic_holds=fail,eligible_for_independent_review=not fail,release_certified=False,registry_independently_verified=False,receipt_authentication_verified=False,causal_effect_verified=False,quality_noninferiority_verified=False,automatic_stop_allowed=False,measurement_scope='DECLARED_REGISTRIES_AND_OBSERVATIONS_ONLY')
