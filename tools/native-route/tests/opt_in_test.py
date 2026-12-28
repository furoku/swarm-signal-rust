"""Verify unchanged default and fail-safe opt-in library availability."""
import os,sys,tempfile,hashlib,json
from pathlib import Path
from unittest.mock import patch
P=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(P/'skills'/'swarm-signal'/'scripts'))
from route_ledger import RoutedReceiptLedger
import native_adapter
H=hashlib.sha256(b'public synthetic').hexdigest()
S={'workers':['a','b'],'verifiers':['v'],'profiles':{w:{'topics':['x'],'tags':['a']} for w in ('a','b')}}
def trial(env,missing=False):
    with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,env,clear=True):
        with RoutedReceiptLedger(str(Path(d)/'db'),S) as r:
            r.hypothesis('a',1,'independent a');r.hypothesis('b',1,'independent b')
            if missing:
                with patch.dict(sys.modules,{'native_adapter':None}):r.offer('a',2,'f','x','public fact','ref',H,tags=['a'])
            else:r.offer('a',2,'f','x','public fact','ref',H,tags=['a'])
            result=r.pull('b',2)
            assert result['receipts'][0]['fact']['fact_id']=='f'
            return r.native_status()
assert trial({})=={'active':False,'fallback':True,'reason':'opt-out'}
assert trial({'SWARM_NATIVE_ROUTE':'0'})=={'active':False,'fallback':True,'reason':'opt-out'}
assert trial({'SWARM_NATIVE_ROUTE':'1'},missing=True)=={'active':False,'fallback':True,'reason':'initialization-or-bounds'}
assert trial({'SWARM_NATIVE_ROUTE':'1'})=={'active':True,'fallback':False,'reason':None}
with tempfile.TemporaryDirectory() as d:
    p=Path(d)/'build';p.mkdir()
    (p/'libroute.so').write_bytes(b'not a trusted library')
    (p/'manifest.json').write_text(json.dumps({'abi_version':1,'target':'x86_64-unknown-linux-gnu','library_sha256':'0'*64}))
    with patch.object(native_adapter,'BUILD',p):
        try:native_adapter.load()
        except ValueError as e:assert 'digest mismatch' in str(e)
        else:raise AssertionError('untrusted library loaded')
print('5 opt-in/default/missing/digest checks PASS')
