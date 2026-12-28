"""Narrow v44 exact changed-path regression; no repeated performance benchmark."""
import argparse,hashlib,json,os,sys,tempfile
from pathlib import Path
from contextlib import ExitStack,closing
DEFAULT=Path(__file__).resolve().parent
NSET=(4,20,50,100);ZERO='0'*64
FILES=('auth_gate.py','journal_gate.py','route_ledger.py','native_adapter.py','receipt_ledger.py','test_prepared_signing.py','test_prefix_checkpoint.py','test_fixtures/baseline_auth_gate.py','test_fixtures/baseline_journal_gate.py')
def sha(b):return hashlib.sha256(b).hexdigest()
def denied(fn):
    try:fn()
    except ValueError:return True
    return False
def signing(n):
    import auth_gate as a
    from test_prepared_signing import fixture,chain,events
    from test_fixtures import baseline_auth_gate as b
    m,k=fixture(n);expected=chain(m,k);prepared=chain(m,k,True)
    state={};default=[]
    for actor,e in events(m):
        seq,prev=state.get(actor,(0,ZERO));env=a.sign_envelope(m,e,seq+1,prev,k[actor]);state[actor]=seq+1,a.envelope_digest(env);default.append(env)
    raw=b._canonical(expected);assert raw==a._canonical(prepared)==a._canonical(default)
    mh=sha(a._canonical(m));assert b._authenticate(mh,expected,k)==a._authenticate(mh,prepared,k)
    p=a.prepare_manifest(m);event=next(events(m))[1];key=k[event['actor']]
    wrong=dict(event,actor='foreign');old_signed=b.sign_envelope(m,wrong,1,ZERO,key)
    checks=dict(invalid_seq=denied(lambda:a.sign_prepared(p,event,True,ZERO,key)),bad_prev=denied(lambda:a.sign_prepared(p,event,2,ZERO,key)),
        short_key=denied(lambda:a.sign_prepared(p,event,1,ZERO,b'bad')),unknown_actor_prepared=denied(lambda:a.sign_prepared(p,wrong,1,ZERO,key)),
        unknown_actor_baseline_downstream=denied(lambda:b._authenticate(mh,[old_signed],k)))
    m['workers'][0]='changed';m['candidate_worker']='changed'
    checks['immutable_original_scope']=a.sign_prepared(p,event,1,ZERO,key)==expected[0]
    assert all(checks.values())
    return dict(axis='sign',n=n,status='PASS',envelopes=5*n,exact_sha256=sha(raw),serialized_bytes=len(raw),default_prepared_activated=False,opt_in_prepared_activated=True,negative_checks=checks)
def ring(n,a):
    ws=[f'w{i:03}' for i in range(n)];m=dict(run_id='v49-synthetic',workers=ws,verifiers=['v000'],criteria=['q'],candidate_worker=ws[0])
    keys={x:hashlib.sha256(('dummy-'+x).encode()).digest() for x in ws+['v000']}
    state={};envs=[];visible={x:set() for x in ws}
    def emit(actor,kind,eid,targets,**fields):
        seq,prev=state.get(actor,(0,ZERO));e=a.sign_envelope(m,dict(run_id=m['run_id'],actor=actor,kind=kind,id=eid,**fields),seq+1,prev,keys[actor])
        state[actor]=(seq+1,a.envelope_digest(e));envs.append(e)
        for x in targets:visible[x].add(eid)
    H=sha(b'fixed evidence')
    for w in ws:emit(w,'hypothesis','h'+w,[w],text='independent '+w)
    for i,w in enumerate(ws):
        q=ws[(i+1)%n];emit(w,'offer','o'+w,[w,q],fact='fixed '+w,evidence_sha256=H,recipients=[q])
    for i,w in enumerate(ws):
        q=ws[(i+1)%n];emit(q,'receipt','r'+w,[w,q],offer='o'+w)
    return ws,m,keys,envs,visible
def journal(n):
    import auth_gate as a
    import journal_gate as jg
    from test_fixtures import baseline_journal_gate as base
    from transport_gate import _advance_feed_anchor
    ws,m,keys,envs,visible=ring(n,a);results=[];checks={}
    with tempfile.TemporaryDirectory(prefix='ss-v49-') as td,ExitStack() as ctx:
        js=[ctx.enter_context(closing(mod.Journal(Path(td)/str(i),m,keys))) for i,mod in enumerate((base,jg))]
        for j in js:
            for e in envs:assert j.append(e)['status']=='ACCEPTED'
        for j in js:
            got={}
            for actor in ws+['v000']:
                expected=envs if actor=='v000' else [e for e in envs if e['event']['id'] in visible[actor]]
                cursor=0;anchor=ZERO;items=[]
                while True:
                    total,page=j.feed(actor,cursor,2,anchor);assert total==len(expected)
                    items+=page
                    if not page:break
                    cursor+=len(page);anchor=_advance_feed_anchor(anchor,page)
                assert items==expected and anchor==_advance_feed_anchor(ZERO,expected)
                got[actor]=items
            results.append(got)
        assert a._canonical(results[0])==a._canonical(results[1])
        candidate=js[1];pc=candidate._prefix_cache
        assert pc is not None and len(pc[2])<=jg._PREFIX_CHECKPOINT_LIMIT
        checks['bounded_checkpoint_capacity']=len(pc[2])<=16
        checks['wrong_anchor_both']=all(denied(lambda j=j:j.feed(ws[0],1,1,'1'*64)) for j in js)
        # Zero-cursor anchor tightening is intentional v44 behavior.
        checks['zero_anchor_candidate_rejects']=denied(lambda:candidate.feed(ws[0],0,1,'1'*64))
        baseline_zero=denied(lambda:js[0].feed(ws[0],0,1,'1'*64))
        checks['foreign_actor_prefix_rejected']=denied(lambda:candidate.feed(ws[1],1,1,_advance_feed_anchor(ZERO,results[1][ws[0]][:1])))
        for j in js:
            expected=results[1][ws[0]];assert j.feed(ws[0],1,2,_advance_feed_anchor(ZERO,expected[:1]))[1]==expected[1:3]
        checks['backward_valid_cursor_exact']=True
        assert all(checks.values())
        return dict(axis='anchored_feed',n=n,status='PASS',events=3*n,scoped_worker_events=5*n,verifier_events=3*n,exact_sha256=sha(a._canonical(results[1])),
            checkpoint_activated=True,checkpoint_capacity_observed=len(pc[2]),baseline_zero_bad_anchor_rejected=baseline_zero,negative_checks=checks)
def route_fallback(n):
    from route_ledger import RoutedReceiptLedger
    from receipt_ledger import _wire
    ws=[f'w{i:03}' for i in range(n)];spec=dict(workers=ws,verifiers=['v000'],profiles={a:dict(topics=['x'],tags=['red']) for a in ws})
    old=os.environ.get('SWARM_NATIVE_ROUTE');results=[];states=[]
    try:
        with tempfile.TemporaryDirectory(prefix='ss-v49-route-') as td:
            for opt in ('0','1'):
                os.environ['SWARM_NATIVE_ROUTE']=opt
                with closing(RoutedReceiptLedger(Path(td)/opt,spec)) as r:
                    for w in ws:r.hypothesis(w,1,'independent '+w)
                    for i,w in enumerate(ws):r.offer(w,2,'f'+w,'x','fixed','ref',sha(b'evidence'),tags=['red'],priority='warning' if i==0 else 'normal')
                    out=[r.pull(w,3,3,request_id='pull-'+w) for w in ws]
                    assert all(len(x['receipts'])==min(3,n-1) for x in out)
                    for w,x in zip(ws,out):assert all(e['fact']['worker']!=w for e in x['receipts'])
                    assert denied(lambda:r.pull(ws[0],3,0))
                    results.append(out);states.append(r.native_status())
        assert _wire(results[0])==_wire(results[1])
        return dict(axis='route_fallback',n=n,status='PASS',exact_response_sha256=sha(_wire(results[0]).encode()),opt_out=states[0],opt_in=states[1],
                    native_activation='ACTIVE' if states[1]['active'] else 'UNAVAILABLE_FALLBACK',native_performance_claim=False)
        # Report only response equality; actual ledger timestamps differ.
    finally:
        if old is None:os.environ.pop('SWARM_NATIVE_ROUTE',None)
        else:os.environ['SWARM_NATIVE_ROUTE']=old
def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--source-dir',type=Path,default=DEFAULT);args=ap.parse_args()
    source=args.source_dir.resolve();sys.path.insert(0,str(source))
    rows=[]
    for axis,fn,widths in [('sign',signing,NSET),('anchored_feed',journal,NSET),('route_fallback',route_fallback,(4,100))]:
        for n in widths:
            try:rows.append(fn(n))
            except Exception as e:rows.append(dict(axis=axis,n=n,status='FAILED',error_type=type(e).__name__,reason=str(e)[:300]))
    build=source.parents[2]/'tools/native-route/build'
    print(json.dumps(dict(scope='local synthetic narrow regression; no performance repetition, no actual LLM',source_sha256={f:sha((source/f).read_bytes()) for f in FILES},
          source_dir=source.name,script_sha256=sha(Path(__file__).read_bytes()),native_build_files={f:(build/f).is_file() for f in ('libroute.so','manifest.json')},
          v48='REJECTED_FOR_ADOPTION_USE_V44_BASELINE',passed=sum(x['status']=='PASS' for x in rows),rows=rows),sort_keys=True,indent=2))
if __name__=='__main__':main()
