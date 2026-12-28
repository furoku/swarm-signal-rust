"""Label a declared single-factor contrast without claiming actual model or causal identity."""
import re
H=re.compile('[0-9a-f]{64}\\Z')
FIELDS=set('engine model_sha256 hypothesis_sha256 algorithm_sha256 context_sha256 artifact_sha256'.split())
def _sha(x):
    if type(x) is not str or not H.fullmatch(x) or x=='0'*64:raise ValueError('invalid digest')
    return x
def _arm(x):
    if type(x) is not dict or set(x)!=FIELDS or x['engine'] not in ('LLM','ALGORITHM','HYBRID'):raise ValueError('invalid arm')
    for field in FIELDS-{'engine','model_sha256'}:_sha(x[field])
    if x['model_sha256'] is not None:_sha(x['model_sha256'])
    if x['engine']=='ALGORITHM' and x['model_sha256'] is not None:raise ValueError('algorithm-only model not applicable')
    return x
def classify(left,right):
    """Context SHA commits caller's complete common conditions, not independently verified.

    Engine applicability and unknown identities never treated as matched. The
    executable artifact is provenance only; it can differ as a derivative.
    """
    a,b=_arm(left),_arm(right)
    changed=[]
    if a['hypothesis_sha256']!=b['hypothesis_sha256']:changed.append('HYPOTHESIS')
    if a['algorithm_sha256']!=b['algorithm_sha256']:changed.append('ALGORITHM')
    unknown=a['engine']!='ALGORITHM' and a['model_sha256'] is None or b['engine']!='ALGORITHM' and b['model_sha256'] is None
    if a['engine']!=b['engine']:changed.append('ENGINE_KIND')
    if not unknown and a['engine']!='ALGORITHM' and b['engine']!='ALGORITHM' and a['model_sha256']!=b['model_sha256']:changed.append('MODEL')
    if a['context_sha256']!=b['context_sha256']:axis='CONTEXT_MISMATCH'
    elif 'ENGINE_KIND' in changed:axis='MIXED'
    elif unknown:axis='UNKNOWN'
    elif len(changed)>1:axis='MIXED'
    elif not changed:axis='NONE'
    else:axis=changed[0]
    return dict(axis=axis,changed_factors=changed,context_sha256_equal=a['context_sha256']==b['context_sha256'],artifact_sha256_equal=a['artifact_sha256']==b['artifact_sha256'],model_identity_verified=False,context_binding_verified=False,comparison_certified=False,causal_effect_verified=False,automatic_stop_allowed=False,scope='DECLARED_FACTOR_FINGERPRINTS_ONLY')
