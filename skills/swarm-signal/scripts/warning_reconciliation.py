"""Optional pure mandatory-warning expectation reconciliation (declared time only).

The externally pinned plan identifies the full denominator, not the observed
ledger. Recipient signatures verify supplied key possession; trusted-local
observations are caller declarations backed by exact bytes, not attestation.
No mutation, delivery execution, implicit route or stop authority.
"""
import argparse,hashlib,hmac,json,re,sys
MAX_BYTES=16*1024*1024
MAX_ROWS=10000
MAX_INT=2**63-1
MAX_BLOB=8192
SHA=re.compile(r'[0-9a-f]{64}\Z')
ID=re.compile(r'[A-Za-z0-9][A-Za-z0-9._:-]{0,99}\Z')
HEX=re.compile(r'[0-9a-f]*\Z')
DOMAIN='swarm-signal/warning-reconciliation/v1'
STATUSES=('MISSING','UNKNOWN','TIMELY_DECLARED','LATE_DECLARED','CONFLICT')
def need(ok,msg):
    if not ok:raise ValueError(msg)
def exact(x,fields,label):
    need(type(x) is dict and set(x)==set(fields.split()),'invalid '+label+' fields')
def canonical(x):
    try:return json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode('utf-8')
    except (TypeError,ValueError,UnicodeError,OverflowError,RecursionError) as e:raise ValueError('invalid JSON') from e
def sha(b):return hashlib.sha256(b).hexdigest()
def digest(x):return sha(canonical(x))
def hashfield(x,label):
    need(type(x) is str and SHA.fullmatch(x) is not None and x!='0'*64,'invalid '+label+' SHA');return x
def ident(x,label):
    need(type(x) is str and ID.fullmatch(x) is not None,'invalid '+label+' ID');return x
def integer(x,label):
    need(type(x) is int and 0<=x<=MAX_INT,'invalid '+label+' integer');return x
def reason(x):
    need(type(x) is str and 1<=len(x)<=512 and bool(x.strip()) and x.isprintable(),'invalid reason');return x
def bounds(x):
    todo=[(x,0)];nodes=0
    while todo:
        v,d=todo.pop();nodes+=1;need(d<=24 and nodes<=300000,'structure limit')
        if type(v) is dict:
            need(len(v)<=MAX_ROWS and all(type(k) is str and len(k)<=1000 for k in v),'object bound');todo.extend((y,d+1) for y in v.values())
        elif type(v) is list:
            need(len(v)<=MAX_ROWS,'array bound');todo.extend((y,d+1) for y in v)
        elif type(v) is int:integer(v,'JSON')
        elif type(v) is str:need(len(v)<=MAX_BYTES,'string bound')
        else:need(v is None or type(v) is bool,'unsupported scalar')
    need(len(canonical(x))<=MAX_BYTES,'input byte limit')
def pairs(items):
    out={}
    for k,v in items:need(k not in out,'duplicate JSON key');out[k]=v
    return out
def bad(_):raise ValueError('unsupported number')
def parse_int(s):
    need(len(s)<=19,'integer bound');return integer(int(s),'JSON')
def parse_json(raw):
    need(type(raw) is bytes and len(raw)<=MAX_BYTES,'raw byte limit')
    try:x=json.loads(raw.decode('utf-8'),object_pairs_hook=pairs,parse_int=parse_int,parse_float=bad,parse_constant=bad);bounds(x);return x
    except (UnicodeError,RecursionError,OverflowError) as e:raise ValueError('invalid JSON') from e
def _key(k):
    need(type(k) is bytes and 32<=len(k)<=128,'invalid key');return k
def _effective(k):return (hashlib.sha256(k).digest() if len(k)>64 else k).ljust(64,b'\0')
def _unsigned(row):return {k:v for k,v in row.items() if k!='mac'}
def proof_bytes(row):
    """Explicit local observation payload; excludes its own reference and MAC."""
    return canonical({'domain':DOMAIN+'/observation','observation':{k:v for k,v in row.items() if k not in ('mac','observation_blob_sha256')}})
def sign(row,key):
    return hmac.new(_key(key),canonical({'domain':DOMAIN+'/receipt','observation':_unsigned(row)}),hashlib.sha256).hexdigest()
def _plan(plan):
    exact(plan,'version run_sha256 expected','plan');need(type(plan['version']) is int and plan['version']==1,'invalid plan version')
    hashfield(plan['run_sha256'],'run')
    expected=plan['expected'];need(type(expected) is list and 1<=len(expected)<=MAX_ROWS,'expected denominator bound')
    m={}
    for p in expected:
        exact(p,'warning_id recipient scope_sha256 evidence_sha256 clock_id deadline_ns','expected warning')
        k=(ident(p['warning_id'],'warning'),ident(p['recipient'],'recipient'))
        need(k not in m,'duplicate expected pair')
        hashfield(p['scope_sha256'],'scope');hashfield(p['evidence_sha256'],'evidence');ident(p['clock_id'],'clock');integer(p['deadline_ns'],'deadline')
        m[k]=dict(p)
    return m
def _blobs(blobs):
    need(type(blobs) is dict and len(blobs)<=MAX_ROWS,'invalid blobs');out={}
    for h,v in blobs.items():
        hashfield(h,'blob');need(type(v) is str and len(v)%2==0 and 0<len(v)<=MAX_BLOB*2 and HEX.fullmatch(v) is not None,'invalid blob bytes')
        b=bytes.fromhex(v);need(sha(b)==h,'blob hash mismatch');out[h]=b
    return out
def _observation(r,plan_sha,expected,blobs,keys):
    exact(r,'version plan_sha256 warning_id recipient scope_sha256 evidence_sha256 kind observed_ns clock_id time_provenance provenance observation_blob_sha256 reason mac','observation')
    need(type(r['version']) is int and r['version']==1,'invalid observation version')
    need(hashfield(r['plan_sha256'],'observation plan')==plan_sha,'foreign plan')
    k=(ident(r['warning_id'],'warning'),ident(r['recipient'],'recipient'))
    need(k in expected,'unexpected warning/recipient')
    p=expected[k]
    need(hashfield(r['scope_sha256'],'scope')==p['scope_sha256'] and hashfield(r['evidence_sha256'],'evidence')==p['evidence_sha256'],'wrong scope or evidence')
    kind=r['kind'];need(kind in ('DELIVERY','RECEIPT'),'invalid kind')
    provenance=r['provenance'];need(provenance in ('SIGNED_RECIPIENT','TRUSTED_LOCAL_DECLARED','UNKNOWN'),'invalid provenance')
    tp=r['time_provenance'];need(tp in ('TRUSTED_MONOTONIC_DECLARED','UNTRUSTED','UNKNOWN'),'invalid time provenance')
    now=r['observed_ns'];clock=r['clock_id']
    if now is not None:integer(now,'observed time')
    if clock is not None:ident(clock,'observed clock')
    need((now is None)==(clock is None),'incomplete observed time')
    need(now is not None or tp=='UNKNOWN','unknown time cannot be trusted')
    if tp=='UNKNOWN':need(now is None,'unknown time must be absent')
    blob=r['observation_blob_sha256']
    if blob is not None:hashfield(blob,'observation blob')
    if r['reason'] is not None:reason(r['reason'])
    if tp!='TRUSTED_MONOTONIC_DECLARED' or provenance=='UNKNOWN' or now is None:reason(r['reason'])
    signed=False
    if provenance=='SIGNED_RECIPIENT':
        need(kind=='RECEIPT' and k[1] in keys,'recipient key required for signed receipt')
        mac=hashfield(r['mac'],'receipt MAC');need(hmac.compare_digest(mac,sign(r,keys[k[1]])),'receipt signature mismatch');signed=True
    else:need(r['mac'] is None,'unsigned provenance cannot assert signature')
    local=False
    if blob is not None and blob in blobs:
        need(blobs[blob]==proof_bytes(r),'observation bytes binding mismatch')
        local=provenance=='TRUSTED_LOCAL_DECLARED'
    if provenance=='UNKNOWN':local=False
    qualified=signed or local
    comparable=qualified and tp=='TRUSTED_MONOTONIC_DECLARED' and now is not None and clock==p['clock_id']
    status='UNKNOWN' if not comparable else 'TIMELY_DECLARED' if now<=p['deadline_ns'] else 'LATE_DECLARED'
    return k,kind,dict(observation_sha256=digest(r),observation=dict(r),signed_recipient_key_verified=signed,local_observation_bytes_verified=local,
                       warning_evidence_blob_present=p['evidence_sha256'] in blobs,time_comparable_declared=comparable,status=status,
                       actual_time_attested=False,actual_delivery_verified=False)
def audit(data,keys,*,expected_plan_sha256):
    bounds(data);exact(data,'version plan plan_sha256 observations blobs','input')
    need(type(data['version']) is int and data['version']==1,'invalid input version')
    expected=_plan(data['plan']);plan_sha=digest(data['plan'])
    need(hashfield(data['plan_sha256'],'plan')==plan_sha and hashfield(expected_plan_sha256,'external plan pin')==plan_sha,'plan pin mismatch')
    recipients={k[1] for k in expected};need(type(keys) is dict and set(keys)<=recipients,'foreign key')
    need(len({_effective(_key(k)) for k in keys.values()})==len(keys),'equivalent keys')
    blobs=_blobs(data['blobs']);raw=data['observations'];need(type(raw) is list and len(raw)<=MAX_ROWS,'observations bound')
    grouped={};dups=0;seen=set()
    for row in raw:
        k,kind,detail=_observation(row,plan_sha,expected,blobs,keys)
        rid=detail['observation_sha256']
        if rid in seen:dups+=1;continue
        seen.add(rid);grouped.setdefault((k,kind),[]).append(detail)
    rows=[];counts={kind:{status:0 for status in STATUSES} for kind in ('DELIVERY','RECEIPT')}
    for k,p in sorted(expected.items()):
        item=dict(expected=p)
        for kind in counts:
            details=sorted(grouped.get((k,kind),[]),key=lambda x:x['observation_sha256'])
            status='MISSING' if not details else 'CONFLICT' if len(details)>1 else details[0]['status']
            counts[kind][status]+=1;item[kind.lower()]=dict(status=status,observations=details)
        rows.append(item)
    report=dict(version=1,status='DECLARED_OBSERVATION_RECONCILIATION',plan_sha256=plan_sha,input_sha256=digest(data),
                expected_pairs=len(expected),submitted_observations=len(raw),unique_observations=len(seen),duplicate_observations=dups,
                counts=counts,pairs=rows,expected_plan_pin_matched=True,caller_plan_authority_verified=False,actual_time_attested=False,
                actual_delivery_verified=False,actual_receipt_verified=False,identity_attested=False,comparison_certified=False,
                automatic_broadcast_allowed=False,automatic_stop_allowed=False,causal_credit=0,
                limitations=['Expected plan hash must be preserved by trusted caller; a supplied pin is not itself proof of authorization.',
                             'Signature establishes supplied key possession, local record bytes establish exact declaration only. Deadline comparison is caller-declared monotonic time, not actual elapsed time.',
                             'Missing, unknown, late and contradictory records remain in denominator. Receipt alone does not imply observed delivery.'])
    report['report_sha256']=digest(report);return report
def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('input');ap.add_argument('--plan-pin',required=True);ap.add_argument('--keys');args=ap.parse_args(argv)
    try:
        with open(args.input,'rb') as f:data=parse_json(f.read(MAX_BYTES+1))
        keys={}
        if args.keys:
            with open(args.keys,'rb') as f:raw=parse_json(f.read(MAX_BYTES+1))
            need(type(raw) is dict,'invalid key map')
            for a,b in raw.items():
                ident(a,'key actor');need(type(b) is str and 64<=len(b)<=256 and len(b)%2==0 and HEX.fullmatch(b) is not None,'invalid key hex');keys[a]=bytes.fromhex(b)
        print(canonical(audit(data,keys,expected_plan_sha256=args.plan_pin)).decode())
    except (ValueError,OSError,TypeError,KeyError,UnicodeError,RecursionError):
        print('invalid warning reconciliation',file=sys.stderr);return 2
    return 0
if __name__=='__main__':raise SystemExit(main())
