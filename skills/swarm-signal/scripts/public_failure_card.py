"""Public, reproducible failure card demonstrator; not a new certification gate.

Only approved fixture/method/criterion IDs may be described. A received
digest is an assertion until actual bytes and independent replay agree.
A confirmed counterexample applies to exactly its declared criterion and
fixture; it is not permission to curtail independent exploration globally.
"""
import hashlib,json
from typing import Any

def canonical(x):return json.dumps(x,separators=(',',':'),sort_keys=True,ensure_ascii=False,allow_nan=False).encode()
FIXTURES={'nested-bool-number':({'value':[False]},{'value':[0]}),
          'nested-int-float':({'value':[1]},{'value':[1.0]}),
          'negative-zero':({'value':[0.0]},{'value':[-0.0]})}
METHODS={'python-structural-equality':lambda a,b:a==b,
         'canonical-json-equality':lambda a,b:canonical(a)==canonical(b)}
CRITERION='exact-json-lexical-equality-v1'

def observe(method,fixture,criterion=CRITERION):
    if method not in METHODS or fixture not in FIXTURES or criterion!=CRITERION:raise ValueError('unapproved public replay')
    a,b=FIXTURES[fixture];observed=METHODS[method](a,b);expected=canonical(a)==canonical(b)
    card={'v':1,'method':method,'fixture':fixture,'criterion':criterion,
          'expected_equal':expected,'observed_equal':observed,'status':'observed-failure' if expected!=observed else 'observed-pass'}
    body=canonical(card);return hashlib.sha256(body).hexdigest(),body

def verify(digest,body):
    if type(body) is not bytes or type(digest) is not str or len(body)>2048:return {'status':'unverified'}
    try:
        if hashlib.sha256(body).hexdigest()!=digest:return {'status':'unverified'}
        x=json.loads(body)
        if type(x) is not dict or set(x)!={'v','method','fixture','criterion','expected_equal','observed_equal','status'} or type(x['v']) is not int or x['v']!=1:return {'status':'unverified'}
        if type(x['expected_equal']) is not bool or type(x['observed_equal']) is not bool:return {'status':'unverified'}
        observed_digest,replay=observe(x['method'],x['fixture'],x['criterion'])
        if replay!=body or observed_digest!=digest:return {'status':'unverified'}
        return {'status':'independently-reproduced-failure' if x['status']=='observed-failure' else 'independently-reproduced-pass',
                'scope':[x['method'],x['criterion'],x['fixture']]}
    except (ValueError,TypeError,KeyError):return {'status':'unverified'}

def test():
    # One producer discovers a concrete failing method/domain; recipient replay
    # verifies in that precise scope. Other method/fixtures remain candidates.
    d,b=observe('python-structural-equality','nested-bool-number')
    r=verify(d,b);assert r['status']=='independently-reproduced-failure'
    assert verify('0'*64,b)['status']=='unverified'
    x=json.loads(b);x['observed_equal']=False;bad=canonical(x)
    assert verify(hashlib.sha256(bad).hexdigest(),bad)['status']=='unverified'
    x['method']='private unapproved';bad=canonical(x)
    assert verify(hashlib.sha256(bad).hexdigest(),bad)['status']=='unverified'
    d2,b2=observe('canonical-json-equality','nested-bool-number')
    assert verify(d2,b2)['status']=='independently-reproduced-pass'
    print(json.dumps({'card_bytes':len(b),'sha256':d,'disposition':r,'independent_other_method':'still evaluated','tests':5}))
if __name__=='__main__':test()

