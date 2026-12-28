"""Declared warning-lifecycle projection; existing warning_audit is unchanged.

Only supplied structure is checked. No signatures, evidence bytes, authority,
identity or actual independent verification is established by this wrapper.
"""
import argparse,hashlib,json,sys
from warning_audit import audit as audit_legacy
MAX_BYTES=2*1024*1024
MAX_ROWS=10000
def need(ok,msg):
    if not ok:raise ValueError(msg)
def pairs(items):
    out={}
    for k,v in items:
        need(k not in out,'duplicate JSON member');out[k]=v
    return out
def invalid(_):raise ValueError('nonfinite JSON')
def integer(s):
    need(len(s)<=20,'oversized integer')
    n=int(s);need(-(2**63)<=n<=2**63-1,'oversized integer');return n
def canonical(v):
    try:return json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode('utf-8')
    except (TypeError,ValueError,UnicodeError,OverflowError,RecursionError) as exc:raise ValueError('invalid canonical JSON') from exc
def digest(v):return hashlib.sha256(canonical(v)).hexdigest()
def bounded(v):
    todo=[(v,0)];seen=0
    while todo:
        x,depth=todo.pop();seen+=1;need(depth<=32 and seen<=200000,'input structure bound')
        if type(x) is dict:
            need(len(x)<=MAX_ROWS and all(type(k) is str and len(k)<=1000 for k in x),'object bound')
            todo.extend((y,depth+1) for y in x.values())
        elif type(x) is list:
            need(len(x)<=MAX_ROWS,'array bound');todo.extend((y,depth+1) for y in x)
        elif type(x) is str:need(len(x)<=MAX_BYTES,'string bound')
        elif type(x) is int:need(-(2**63)<=x<=2**63-1,'integer bound')
        else:need(x is None or type(x) is bool,'unsupported scalar')
    need(len(canonical(v))<=MAX_BYTES,'input size bound')
def parse_json(raw):
    need(type(raw) is bytes and len(raw)<=MAX_BYTES,'input size bound')
    try:
        value=json.loads(raw.decode('utf-8'),object_pairs_hook=pairs,parse_int=integer,parse_float=invalid,parse_constant=invalid)
        bounded(value);return value
    except (UnicodeError,OverflowError,RecursionError) as exc:raise ValueError('invalid JSON') from exc
def project(data):
    bounded(data)
    need(type(data) is dict and set(data)=={'version','frames','source'},'invalid fields')
    need(type(data['version']) is int and data['version']==1,'invalid version')
    frames=data['frames'];source=data['source']
    need(type(frames) is list and len(frames)<=MAX_ROWS,'invalid frames')
    need(source is None or type(source) is str and bool(source.strip()) and len(source)<=1000,'invalid source')
    report=audit_legacy(frames,source=source)
    out=dict(version=1,status='DECLARED_PROJECTION_ONLY',input_sha256=digest(data),legacy_projection=report,
             legacy_projection_sha256=digest(report),declared_projected_verdict_count=len(report['verified_ever_observed']),
             identity_attested=False,proof_bytes_verified=False,signed_provenance_verified=False,
             independent_verifier_verified=False,actual_delivery_verified=False,actual_application_verified=False,
             comparison_certified=False,automatic_stop_allowed=False,causal_credit=0,
             limitations=['The nested legacy verified_ever_observed field records caller-projected lifecycle rows, not authenticated verifier identity or verified proof bytes.',
                          'Self-claims and unverified projection data remain visible without conferring execution or stop authority.'])
    out['report_sha256']=digest(out);return out
def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('input');args=ap.parse_args(argv)
    try:
        with open(args.input,'rb') as f:data=parse_json(f.read(MAX_BYTES+1))
        print(canonical(project(data)).decode('utf-8'))
    except (ValueError,TypeError,KeyError,OSError,UnicodeError,RecursionError):
        print('invalid warning projection',file=sys.stderr);return 2
    return 0
if __name__=='__main__':raise SystemExit(main())
