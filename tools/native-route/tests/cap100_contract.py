"""Explicit worker cap100 candidate, old constraints and metadata preserved."""
import os,sys,tempfile,hashlib,json,zipfile
from pathlib import Path
P=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(P/'skills'/'swarm-signal'/'scripts'))
import receipt_ledger
from route_ledger import RoutedReceiptLedger,config
from competition_run import CompetitionRun,MAX_ARTIFACT
candidate=Path(receipt_ledger.__file__).read_bytes()
assert hashlib.sha256(candidate).hexdigest()=='bc63096b4eba9a74b27adcc62ce97ca3c1c62e85542cfb80abc11f00ce8f1c20'
if os.environ.get('SWARM_BASE_ZIP'):
    ZIP=Path(os.environ['SWARM_BASE_ZIP']).resolve()
    assert hashlib.sha256(ZIP.read_bytes()).hexdigest()=='aac805dfa26c964c962843bfc7a28a6bc000d5a31d2379d13a83b5c8f18f015b'
    with zipfile.ZipFile(ZIP) as z:original=z.read('skills/swarm-signal/scripts/receipt_ledger.py')
    assert candidate==original.replace(b"('workers',2,8)",b"('workers',2,100)",1)
def bad(fn):
    try:fn()
    except ValueError:return 1
    raise AssertionError('accepted invalid input')
def roles(n):return {'workers':[f'w{i}' for i in range(n)],'verifiers':['v']}
def route_spec(n,wide=False):
    s=roles(n)
    s['profiles']={w:{'topics':[f't{i*16+j}' for j in range(16)] if wide else ['x'],'tags':['t']} for i,w in enumerate(s['workers'])}
    return s
checks=0
for n in (0,1,101):checks+=bad(lambda n=n:receipt_ledger._spec(roles(n)))
for n in (2,4,8,9,20,50,100):assert len(receipt_ledger._spec(roles(n))['workers'])==n;checks+=1
checks+=bad(lambda:receipt_ledger._spec({'workers':['a','a'],'verifiers':['v']}))
checks+=bad(lambda:receipt_ledger._spec({'workers':['a','b'],'verifiers':['a']}))
checks+=bad(lambda:receipt_ledger._spec({'workers':['a','b'],'verifiers':['v','v']}))
checks+=bad(lambda:receipt_ledger._spec({'workers':['a','b'],'verifiers':[]}))
checks+=bad(lambda:receipt_ledger._spec({'workers':['a','b'],'verifiers':[f'v{i}' for i in range(1001)]}))
checks+=bad(lambda:receipt_ledger._spec({'workers':['a','x'*101],'verifiers':['v']}))
checks+=bad(lambda:receipt_ledger._spec({'workers':['a',' '],'verifiers':['v']}))
for bad_profile in ({'topics':[],'tags':['t']},{'topics':['x']*2,'tags':['t']},{'topics':[f't{i}' for i in range(17)],'tags':['t']},{'topics':['x'],'tags':[f't{i}' for i in range(17)]},{'topics':['x'],'tags':['a','a']},{'topics':['x'*101],'tags':['t']}):
    s=route_spec(100);s['profiles']['w0']=bad_profile;checks+=bad(lambda s=s:config(s))
s=route_spec(100);del s['profiles']['w0'];checks+=bad(lambda:config(s))
s=route_spec(100);s['profiles']['other']={'topics':['x'],'tags':['t']};checks+=bad(lambda:config(s))
H=hashlib.sha256(b'public synthetic').hexdigest()
os.environ['SWARM_NATIVE_ROUTE']='1'
with tempfile.TemporaryDirectory(prefix='cap100-public-') as d:
    with RoutedReceiptLedger(str(Path(d)/'db'),route_spec(100)) as r:
        r.hypothesis('w0',1,'independent');r.hypothesis('w1',1,'independent')
        before=r.report()
        def offer(**overrides):
            v={'worker':'w0','seq':2,'fact_id':'f','topic':'x','claim':'public claim','evidence_ref':'public ref','evidence_sha256':H,'parents':(), 'tags':['t']}
            v.update(overrides);return r.offer(**v)
        for args in ({'fact_id':'x'*101},{'topic':'x'*101},{'claim':'x'*501},{'evidence_ref':'x'*501},{'evidence_sha256':'x'*64},{'parents':['p']*65},{'tags':[f't{i}' for i in range(17)]},{'seq':0},{'seq':True},{'worker':'w100'}):
            checks+=bad(lambda args=args:offer(**args));assert r.report()==before
        offer()
        for limit in (0,51,True):checks+=bad(lambda limit=limit:r.pull('w1',2,limit));checks+=1
        assert r.pull('w1',2,1)['receipts'][0]['fact']['fact_id']=='f'
        assert r.native_status()['active']
    # 100 distinct 16-topic profiles -> 1600 namespace entries; explicit
    # fallback with full semantics, no truncation or false relevant delivery.
    with RoutedReceiptLedger(str(Path(d)/'wide'),route_spec(100,True)) as r:
        r.hypothesis('w0',1,'independent');r.hypothesis('w1',1,'independent');r.hypothesis('w2',1,'independent')
        r.offer('w0',2,'f','t16','public claim','ref',H,tags=['t'])
        assert r.native_status()=={'active':False,'fallback':True,'reason':'initialization-or-bounds'}
        assert r.pull('w1',2,1)['receipts'][0]['fact']['fact_id']=='f'
        assert r.pull('w2',2,1)['receipts']==[]
        checks+=3
    # Candidate artifact/evidence cap is unchanged in release CompetitionRun;
    # explicit oversized metadata and artifact must never be accepted.
    c=CompetitionRun(str(Path(d)/'competition'),{'goal':'public synthetic','lanes':['worker'],'verifiers':['v'],'criteria':['q'],'budget':100})
    try:
        c.dispatch('worker',1)
        checks+=bad(lambda:c.submit('worker',2,'x'*201,b'x','evidence'))
        checks+=bad(lambda:c.submit('worker',2,'c',b'x'*(MAX_ARTIFACT+1),'evidence'))
        checks+=bad(lambda:c.submit('worker',2,'c',b'x','x'*10001))
        assert c.submit('worker',2,'c',b'x','public evidence')['accepted'];checks+=1
    finally:c.close()
print(json.dumps({'checks':checks,'source_diff':'only worker max 8 -> 100','source_sha256':hashlib.sha256(candidate).hexdigest(),'wide_profile_fallback':'100 workers / 1600 topic namespace exact'},indent=2))
