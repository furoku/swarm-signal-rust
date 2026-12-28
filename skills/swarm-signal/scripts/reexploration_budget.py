"""Declared reservation floor audit; no actual provider spend or launch authorization."""
import re
SHA=re.compile('[0-9a-f]{64}\\Z')
MAX=10**15
MAX_ITEMS=10000
def exact(x,s):
    if type(x) is not dict or set(x)!=set(s.split()):raise ValueError('invalid fields')
def ident(x):
    if type(x) is not str or not x.strip() or len(x)>128:raise ValueError('invalid identity')
    return x
def integer(x):
    if type(x) is not int or not 0<=x<=MAX:raise ValueError('invalid budget unit')
    return x
def digest(x):
    if type(x) is not str or not SHA.fullmatch(x) or x=='0'*64:raise ValueError('invalid digest')
    return x
def audit(p,rows):
    exact(p,'version total resource allowed_models floors');total=integer(p['total'])
    if type(p['version']) is not int or p['version']!=1 or p['resource'] not in ('evaluations','tokens'):raise ValueError('invalid comparison axis')
    if type(p['allowed_models']) is not list or not p['allowed_models'] or len(p['allowed_models'])>MAX_ITEMS:raise ValueError('invalid allowed models')
    models={digest(x) for x in p['allowed_models']}
    if type(p['floors']) is not dict or not p['floors'] or len(p['floors'])>MAX_ITEMS or type(rows) is not list or len(rows)>MAX_ITEMS:raise ValueError('invalid plan')
    floors={ident(k):integer(v) for k,v in p['floors'].items()};seen={};receipts=set();duplicates=0;used=reserved=0;overrun=False;converted={k:0 for k in floors}
    for r in rows:
        exact(r,'id lane reserved used state retry_of method_sha256 model_sha256 reason outcome receipt_sha256 floor_units')
        i=ident(r['id']);lane=ident(r['lane']);n=integer(r['reserved']);f=integer(r['floor_units']);method=digest(r['method_sha256']);model=digest(r['model_sha256']);state=r['state'];reason=r['reason'];outcome=r['outcome']
        if lane not in floors or model not in models or f>n or state not in ('PENDING','TERMINAL','CANCELLED_UNKNOWN') or outcome not in ('FAILURE','SUCCESS','UNKNOWN'):raise ValueError('invalid attempt')
        if i in seen:
            if r!=seen[i]:raise ValueError('conflicting duplicate attempt')
            duplicates+=1;continue
        if f>floors[lane]-converted[lane]:raise ValueError('protected floor reservation exceeds remaining pool')
        parent=r['retry_of']
        if reason=='INITIAL':
            if parent is not None:raise ValueError('initial retry reference')
        else:
            if reason not in ('REEXPLORE','SWITCH_METHOD','SWITCH_MODEL') or type(parent) is not str or parent not in seen:raise ValueError('invalid retry reason or prior')
            old=seen[parent]
            if old['lane']!=lane or old['state']!='TERMINAL' or old['outcome']!='FAILURE':raise ValueError('retry lacks settled same-lineage failure')
            if reason=='REEXPLORE' and (method!=old['method_sha256'] or model!=old['model_sha256']):raise ValueError('reexplore changed factor')
            if reason=='SWITCH_METHOD' and (method==old['method_sha256'] or model!=old['model_sha256']):raise ValueError('invalid method-only switch')
            if reason=='SWITCH_MODEL' and (model==old['model_sha256'] or method!=old['method_sha256']):raise ValueError('invalid model-only switch')
        if state=='TERMINAL':
            u=integer(r['used']);h=digest(r['receipt_sha256'])
            if h in receipts:raise ValueError('usage receipt reused')
            receipts.add(h);used+=u;overrun|=u>n;converted[lane]+=min(u,f)
        else:
            if r['used'] is not None or r['receipt_sha256'] is not None or outcome!='UNKNOWN':raise ValueError('unsettled outcome or usage')
            reserved+=n;converted[lane]+=f
        if converted[lane]>floors[lane]:raise ValueError('protected floor over-allocation')
        seen[i]=r
    outstanding={k:f-converted[k] for k,f in floors.items()};protected=sum(outstanding.values());remainder=total-used-reserved-protected
    return dict(status='HOLD_OVERRUN' if overrun else 'HOLD_BUDGET' if remainder<0 else 'DECLARED_BUDGET_FEASIBLE',total=total,declared_settled_used=used,outstanding_reserved=reserved,protected_unallocated_floor=protected,floor_remaining_by_lane=outstanding,discretionary_remaining=remainder,duplicate_attempts=duplicates,actual_spend_verified=False,receipt_authentication_verified=False,execution_authorized=False,automatic_stop_allowed=False,scope='DECLARED_RESERVATIONS_ONLY_NOT_ACTUAL_SPEND')
