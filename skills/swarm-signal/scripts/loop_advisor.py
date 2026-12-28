"""Advisory optimization-loop decision, not completion certification.

A host predeclares objective, regression requirements, effort and marginal
rate threshold. Evidence digest matching only binds supplied bytes, not their
truth or independent authorship; host must independently evaluate observations.
Never auto-spend, cancel tasks or create a new completion hurdle from optional
history. Rejected loops consume verified effort but earn zero marginal gain.
"""
from hashlib import sha256
from math import gcd
import re

_POLICY={'goal_met','regressions_pass','focus_loops','focus_seconds','focus_stage',
         'goal_evidence_sha256','focus_evidence_sha256','unresolved_findings','window',
         'min_rate_num','min_rate_den','stop_reason'}
_OBS={'id','stage','sequence','accepted','independently_verified','incremental_gain_points','active_seconds','evidence_sha256'}
_HEX=re.compile('[0-9a-f]{64}')
_LIMIT=10000

def _exact(x,fields):return type(x) is dict and all(type(k) is str for k in x) and set(x)==fields
def _integer(x,minimum=0):return type(x) is int and x>=minimum
def _digest(x):return type(x) is str and _HEX.fullmatch(x) is not None
def _text(x):
    if type(x) is not str or not 0<len(x)<=1000 or not x.strip():return False
    try:x.encode('utf-8')
    except UnicodeError:return False
    return True

def _policy_ok(p):
    return (_exact(p,_POLICY) and all(type(p[x]) is bool for x in ('goal_met','regressions_pass'))
            and all(_integer(p[x]) for x in ('focus_loops','focus_seconds','unresolved_findings','min_rate_num'))
            and _integer(p['min_rate_den'],1) and _integer(p['window'],1) and p['window']<=100
            and _text(p['focus_stage']) and _digest(p['goal_evidence_sha256']) and _digest(p['focus_evidence_sha256'])
            and (p['stop_reason'] is None or type(p['stop_reason']) is str and p['stop_reason'] in ('safety','cost','user')))

def _recent(policy,observations,verified):
    # Three reciprocal identity indexes. Conflict sets are permanent for this
    # evaluation; collection covers all stages to avoid focus-first false credit.
    indexes=[{}, {}, {}];conflicts=[set(),set(),set()]
    for o in observations:
        if not (_exact(o,_OBS) and _text(o['id']) and _text(o['stage'])
                and _integer(o['sequence'],1) and type(o['accepted']) is bool
                and o['independently_verified'] is True and _integer(o['incremental_gain_points'])
                and _integer(o['active_seconds'],1) and verified(o['evidence_sha256'])):continue
        record=(o['id'],o['stage'],o['sequence'],o['accepted'],o['incremental_gain_points'],
                o['active_seconds'],o['evidence_sha256'])
        keys=(record[0],(record[1],record[2]),record[-1])
        for index,conflict,key in zip(indexes,conflicts,keys):
            if index.setdefault(key,record)!=record:conflict.add(key)
    rows=[]
    for record in indexes[0].values():
        identity,stage,seq,_,_,_,digest=record
        if stage==policy['focus_stage'] and all(k not in bad for k,bad in zip((identity,(stage,seq),digest),conflicts)):
            rows.append(record)
    return sorted(rows,key=lambda row:row[2])[-policy['window']:]

def advise(policy,observations,evidence):
    result=dict(status='NEEDS_EVIDENCE',reasons=[],recent_n=0,gain=0,active_seconds=0,rate_num=None,rate_den=None)
    try:
        if not _policy_ok(policy):
            result['reasons']=['Invalid or missing predeclared optimization policy.'];return result
        if policy['stop_reason'] is not None:
            result.update(status='STOPPED',reasons=['Explicit safety, cost or user stop condition.']);return result
        inputs_ok=type(observations) is list and len(observations)<=_LIMIT and type(evidence) is dict and len(evidence)<=_LIMIT
        if not inputs_ok:
            result['reasons']=['Invalid observation or evidence inputs.']
            return result
        cache={}
        def verified(d):
            if not _digest(d):return False
            if d not in cache:
                b=evidence.get(d)
                cache[d]=type(b) is bytes and 0<len(b)<=1024*1024 and sha256(b).hexdigest()==d
            return cache[d]
        rows=_recent(policy,observations,verified)
        n=len(rows);gain=sum(r[4] for r in rows if r[3]);seconds=sum(r[5] for r in rows)
        num=den=None
        if n:
            divisor=gcd(gain*3600,seconds)
            num=gain*3600//divisor;den=seconds//divisor
        result.update(recent_n=n,gain=gain,active_seconds=seconds,rate_num=num,rate_den=den)
        if not (verified(policy['goal_evidence_sha256']) and verified(policy['focus_evidence_sha256'])):
            result['reasons']=['Goal or focus evidence is missing or does not match.'];return result
        reasons=[]
        if not policy['goal_met']:reasons.append('Predeclared goal remains unmet.')
        if not policy['regressions_pass']:reasons.append('Required regression checks have not passed.')
        if policy['unresolved_findings']>0:reasons.append('Unresolved findings require attention.')
        if policy['focus_loops']<5 and policy['focus_seconds']<3600:reasons.append('Verified focus effort lower bound remains unmet.')
        if reasons:
            result.update(status='CONTINUE',reasons=reasons);return result
        # Optional recent history only extends effort if full and above the
        # predeclared threshold. Equality, low rate and missing history do not
        # become arbitrary additional hard completion conditions.
        if n==policy['window'] and num*policy['min_rate_den']>policy['min_rate_num']*den:
            result.update(status='CONTINUE',reasons=['Verified marginal gain is above the predeclared useful rate.'])
        else:
            result.update(status='READY_FOR_FINAL_CHECK',reasons=['Verified objective and effort are met; proceed to independent final review.'])
        return result
    except Exception:
        result['reasons']=['Invalid optimization guidance inputs.'];return result
