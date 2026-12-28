"""Measured focus ranking using exact integer cross-products, not floating point.

Weights and units must be frozen in advance. Each observation records one
independently verified actual loop's unique marginal adopted points and effort;
rejected or test-only gains count zero, but their verified effort remains.
Input evidence hashes bind bytes, not the truth of underlying measurements or
model independence: the trusted host must verify these externally. Per-loop
resource seconds are NOT a union of wall-clock active intervals for completion.
Ranking is advisory; it never authorizes spending or infers a stopping rule.
"""
from hashlib import sha256
from math import gcd
from functools import cmp_to_key
import re

_LIMIT=10000
_MAX_EVIDENCE=1024*1024
_HEX=re.compile('[0-9a-f]{64}')
_OBS={'id','stage','accepted','independently_verified','incremental_gain_points','active_seconds','evidence_sha256'}

def _exact(x,fields):
    return type(x) is dict and all(type(k) is str for k in x) and set(x)==fields

def _text(x):
    if type(x) is not str or not 0<len(x)<=1000 or not x.strip():return False
    try:x.encode('utf-8')
    except UnicodeError:return False
    return True

def _integer(x,minimum):
    return type(x) is int and x>=minimum

def _compare(a,b):
    an,bn=a['rate_num'],b['rate_num']
    if an is None or bn is None:
        if an is not None:return -1
        if bn is not None:return 1
    else:
        # Cross multiply exact integers; no overflow/NaN or float ties.
        left=an*b['rate_den'];right=bn*a['rate_den']
        if left!=right:return -1 if left>right else 1
    return (a['stage_id']>b['stage_id'])-(a['stage_id']<b['stage_id'])

def rank_focus(stages,observations,evidence):
    result={'status':'BLOCKED','recommended_focus':None,'rank':[],'blockers':[]}
    try:
        if not(type(stages) is list and 0<len(stages)<=_LIMIT and type(observations) is list
               and len(observations)<=_LIMIT and type(evidence) is dict and len(evidence)<=_LIMIT):
            raise ValueError
        weights={}
        for s in stages:
            if not (_exact(s,{'id','impact_weight'}) and _text(s['id'])
                    and _integer(s['impact_weight'],1) and s['id'] not in weights):
                raise ValueError
            weights[s['id']]=s['impact_weight']
        cache={}
        def verified(d):
            if type(d) is not str or not _HEX.fullmatch(d):return False
            if d not in cache:
                blob=evidence.get(d)
                cache[d]=type(blob) is bytes and 1<=len(blob)<=_MAX_EVIDENCE and sha256(blob).hexdigest()==d
            return cache[d]
        by_id={};by_witness={};id_conflicts=set();witness_conflicts=set()
        for o in observations:
            if not (_exact(o,_OBS) and _text(o['id']) and _text(o['stage'])
                    and o['stage'] in weights and type(o['accepted']) is bool
                    and o['independently_verified'] is True
                    and _integer(o['incremental_gain_points'],0) and _integer(o['active_seconds'],1)
                    and verified(o['evidence_sha256'])):continue
            record=(o['id'],o['stage'],o['accepted'],o['incremental_gain_points'],o['active_seconds'],o['evidence_sha256'])
            identity=record[0];witness=record[-1]
            if by_id.setdefault(identity,record)!=record:id_conflicts.add(identity)
            if by_witness.setdefault(witness,record)!=record:witness_conflicts.add(witness)
        totals={stage:[0,0,0] for stage in weights}
        for identity,record in by_id.items():
            _,stage,accepted,gain,seconds,digest=record
            if identity in id_conflicts or digest in witness_conflicts:continue
            row=totals[stage]
            if accepted:row[0]+=gain
            row[1]+=seconds;row[2]+=1
        ranked=[]
        for stage,(gain,seconds,n) in totals.items():
            num=den=None
            if n:
                weighted=gain*3600*weights[stage];divisor=gcd(weighted,seconds)
                num=weighted//divisor;den=seconds//divisor
            ranked.append(dict(stage_id=stage,gain=gain,active_seconds=seconds,n=n,rate_num=num,rate_den=den))
        ranked.sort(key=cmp_to_key(_compare))
        result['rank']=ranked
        if ranked[0]['n']:
            result['status']='OK';result['recommended_focus']=ranked[0]['stage_id']
        else:
            result['status']='NEEDS_EVIDENCE';result['blockers']=['Collect independently verified observations before choosing focus.']
        return result
    except Exception:
        result['blockers']=['Invalid focus estimator input.'];return result
