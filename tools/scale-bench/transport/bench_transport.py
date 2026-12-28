"""Authenticated local loopback transport, fixed synthetic logical ring, no model calls."""
import argparse,collections,concurrent.futures,hashlib,json,math,os,platform,statistics,subprocess,sys,tempfile,threading,time
from pathlib import Path
from unittest.mock import patch
try:import resource
except ImportError:resource=None
NSET=(4,20,50,100)
DEFAULT_SOURCE=Path(__file__).resolve().parents[2]/'staging-v17-prerequisite/skills/swarm-signal/scripts'
ZERO='0'*64
EVIDENCE=hashlib.sha256(b'fixed local synthetic evidence, no user context').hexdigest()
def sha_file(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def pctl(values,q):
    return sorted(values)[max(0,math.ceil(q*len(values))-1)] if values else None
def stats(values):
    return dict(n=len(values),p50=statistics.median(values) if values else None,p95=pctl(values,.95),min=min(values) if values else None,max=max(values) if values else None)
def fixture(n,auth):
    ws=[f'w{i:03}' for i in range(n)]
    m=dict(run_id='v18-local-synthetic',workers=ws,verifiers=['v000'],criteria=['q'],candidate_worker=ws[0])
    keys={a:hashlib.sha256(('fixed-dummy-key-'+a).encode()).digest() for a in ws+['v000']}
    seq={a:(0,ZERO) for a in ws};stages=[];wanted={a:set() for a in ws};all_env={}
    def add(stage,a,kind,eid,visible,**data):
        s,prev=seq[a]
        env=auth.sign_envelope(m,dict(run_id=m['run_id'],actor=a,id=eid,kind=kind,**data),s+1,prev,keys[a])
        seq[a]=s+1,auth.envelope_digest(env);stage.append((a,env));all_env[eid]=env
        for actor in visible:wanted[actor].add(eid)
    stage=[]
    for a in ws:add(stage,a,'hypothesis','h'+a,[a],text='independent fixed synthetic hypothesis '+a)
    stages.append(('append_hypothesis',stage));stage=[]
    for i,a in enumerate(ws):
        b=ws[(i+1)%n];add(stage,a,'offer','o'+a,[a,b],fact='fixed synthetic ring evidence '+a,recipients=[b],evidence_sha256=EVIDENCE)
    stages.append(('append_offer',stage));stage=[]
    for i,a in enumerate(ws):
        b=ws[(i+1)%n];add(stage,b,'receipt','r'+a,[a,b],offer='o'+a)
    stages.append(('append_receipt',stage))
    return ws,m,keys,stages,wanted,all_env
def sample(n,source):
    sys.path.insert(0,str(source))
    import auth_gate as auth
    import transport_gate as transport
    from auth_gate import _canonical
    start_wall=time.monotonic_ns();start_cpu=time.process_time_ns()
    local=threading.local();lock=threading.Lock();records=[];failures=[];active=0;peak_active=0
    real_connect=transport.socket.create_connection
    class CountingSocket:
        def __init__(self,s,r):self.s=s;self.r=r
        def __enter__(self):self.s.__enter__();return self
        def __exit__(self,*a):return self.s.__exit__(*a)
        def __getattr__(self,k):return getattr(self.s,k)
        def sendall(self,data,*args,**kwargs):
            try:result=self.s.sendall(data,*args,**kwargs)
            except BaseException:
                self.r['send_partial_unknown']=True;raise
            self.r['tx_bytes']+=len(data);return result
        def recv(self,*args,**kwargs):
            data=self.s.recv(*args,**kwargs);self.r['rx_bytes']+=len(data);return data
    def connect(*args,**kwargs):
        rec=getattr(local,'record',None)
        if rec is None:raise AssertionError('unscoped client connection')
        try:return CountingSocket(real_connect(*args,**kwargs),rec)
        except BaseException:
            rec['connect_failed']=True;raise
    def operation(label,a,fn):
        nonlocal active,peak_active
        r=dict(operation=label,actor=a,tx_bytes=0,rx_bytes=0,send_partial_unknown=False,connect_failed=False)
        local.record=r;begin=time.monotonic_ns()
        with lock:active+=1;peak_active=max(peak_active,active)
        try:
            response=fn();r['status']=response.get('status')
            events=response.get('events',[]);r['event_count']=len(events);r['serialized_envelope_payload_bytes']=sum(len(_canonical(e)) for e in events)
            return response
        except Exception as exc:
            r['status']='EXCEPTION';r['error_type']=type(exc).__name__;return {'status':'EXCEPTION'}
        finally:
            r['wall_ns']=time.monotonic_ns()-begin
            with lock:active-=1;records.append(r)
            local.record=None
    result=dict(n_logical_workers=n,n_verifiers=1,scope='synthetic logical actors; no LLM',status='FAILED',failures=failures)
    server=None;temp=None;cleanup={}
    try:
        ws,m,keys,stages,wanted,all_env=fixture(n,auth)
        result.update(manifest_sha256=hashlib.sha256(_canonical(m)).hexdigest(),fixture_sha256=hashlib.sha256(_canonical([e for _,stage in stages for _,e in stage])).hexdigest(),
                      expected_appended=3*n,expected_worker_visible_each=5,expected_total_worker_delivered=5*n,
                      serialized_authored_event_bytes=sum(len(_canonical(e['event'])) for e in all_env.values()),
                      serialized_authored_envelope_bytes=sum(len(_canonical(e)) for e in all_env.values()))
        temp=tempfile.TemporaryDirectory(prefix='ss-v18-loopback-');temp_path=Path(temp.name)
        server=transport.Server(temp_path/'journal.db',m,keys)
        addr=server.start();assert addr[0]=='127.0.0.1'
        clients={a:transport.Client(addr,m,a,keys[a]) for a in ws+['v000']}
        if any(c.mh is None for c in clients.values()):raise ValueError('baseline client admission rejected')
        with patch.object(transport.socket,'create_connection',connect),concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            for label,stage in stages:
                def append(item):
                    a,e=item;return a,e['event']['id'],operation(label,a,lambda:clients[a].append(e))
                for a,eid,response in pool.map(append,stage):
                    if response.get('status')!='ACCEPTED':failures.append(dict(stage=label,actor=a,event_id=eid,status=response.get('status')))
            def worker_feed(a):
                first=operation('scoped_initial',a,lambda:clients[a].feed(None,100))
                if first.get('status')!='OK':return a,[],False,None
                end=operation('scoped_resume_empty',a,lambda:clients[a].feed(first['cursor'],100))
                return a,first['events'],end.get('status')=='OK' and end.get('events')==[] and end.get('cursor')==first['cursor'],first['cursor']
            got={};cursors={};resume_ok=True
            for a,events,ok,cursor in pool.map(worker_feed,ws):
                got[a]=events;cursors[a]=cursor;resume_ok &= ok
            def pages(actor,kind):
                cursor=None if kind=='verifier_feed' else 0;events=[]
                for _ in range(math.ceil(3*n/100)+2):
                    call=(lambda:clients[actor].feed(cursor,100)) if kind=='verifier_feed' else (lambda:clients[actor].events(cursor,100))
                    response=operation(kind,actor,call)
                    if response.get('status')!='OK':return events,False
                    if not response['events']:return events,True
                    events+=response['events'];cursor=response['cursor']
                return events,False
            events,verifier_ok=pages('v000','verifier_feed')
            full,full_ok=pages(ws[0],'legacy_full_worker0')
            ids=[e['event']['id'] for e in events]
            no_leaks=True;expected_exact=True;total_delivered=0;unauthorized_count=0
            for a,items in got.items():
                actual=[e['event']['id'] for e in items];expected=[eid for eid in ids if eid in wanted[a]]
                total_delivered+=len(actual);extra=set(actual)-wanted[a];unauthorized_count+=len(extra)
                no_leaks &= not extra
                expected_exact &= actual==expected and set(actual)==wanted[a] and all(e==all_env.get(e['event']['id']) for e in items)
            verifier_exact=verifier_ok and len(ids)==len(set(ids))==3*n and set(ids)==set(all_env) and all(e==all_env.get(e['event']['id']) for e in events)
            full_exact=full_ok and full==events and verifier_exact
            wrong=transport.Client(addr,m,ws[0],b'x'*32)
            wrong_result=operation('denial_wrong_key',ws[0],wrong.feed)
            cross_result=operation('denial_cross_actor_cursor',ws[1],lambda:clients[ws[1]].feed(cursors[ws[0]])) if cursors[ws[0]] else {'status':'UNKNOWN'}
            denied=wrong_result=={'status':'REJECTED'} and cross_result=={'status':'REJECTED'}
            result.update(accepted_appends=sum(r['operation'].startswith('append_') and r['status']=='ACCEPTED' for r in records),
                          worker_delivered=total_delivered,unauthorized_scoped_event_count=unauthorized_count,
                          no_unauthorized_scoped_leak=no_leaks,expected_worker_delivery_exact=expected_exact,
                          scoped_resume_exact=resume_ok,verifier_full_exact=verifier_exact,legacy_full_same_actor_exact=full_exact,
                          wrong_key_denied=wrong_result=={'status':'REJECTED'},cross_actor_cursor_denied=cross_result=={'status':'REJECTED'})
            if not all((no_leaks,expected_exact,resume_ok,verifier_exact,full_exact,denied)):failures.append(dict(stage='semantic_validation',status='FAILED'))
            if not failures:result['status']='PASS'
    except Exception as exc:
        failures.append(dict(stage='setup_or_execution',error_type=type(exc).__name__,reason=str(exc)[:300]))
    finally:
        if server is not None:
            try:
                server.stop()
                cleanup.update(server_listener_stopped=not server._thread.is_alive() if server._thread else True,active_sockets_after=len(server._active),readers_after=len(server._readers),pool_threads_alive_after=sum(t.is_alive() for t in server._pool._threads) if server._pool else 0)
            except Exception as exc:failures.append(dict(stage='shutdown',error_type=type(exc).__name__))
        if temp is not None:
            try:temp.cleanup();cleanup['temp_removed']=not temp_path.exists()
            except Exception as exc:failures.append(dict(stage='cleanup',error_type=type(exc).__name__))
    if not (cleanup.get('server_listener_stopped') is True and cleanup.get('active_sockets_after')==0 and cleanup.get('pool_threads_alive_after')==0 and cleanup.get('readers_after')==0 and cleanup.get('temp_removed') is True):
        result['status']='FAILED';failures.append(dict(stage='cleanup_verification',status='UNKNOWN_OR_FAILED'))
    if failures:result['status']='FAILED'
    grouped={}
    for label in sorted({r['operation'] for r in records}):
        rows=[r for r in records if r['operation']==label]
        grouped[label]=dict(operations=len(rows),tx_bytes=sum(r['tx_bytes'] for r in rows),rx_bytes=sum(r['rx_bytes'] for r in rows),
                            tx_partial_unknown=sum(r['send_partial_unknown'] for r in rows),status_counts=dict(collections.Counter(r['status'] for r in rows)),
                            serialized_envelope_payload_bytes=sum(r.get('serialized_envelope_payload_bytes',0) for r in rows),latency_ns=stats([r['wall_ns'] for r in rows]))
    # Like authorization, different operation semantics: full history intentionally includes all.
    first=next((r for r in records if r['operation']=='scoped_initial' and r['actor']=='w000'),None)
    resume=next((r for r in records if r['operation']=='scoped_resume_empty' and r['actor']=='w000'),None)
    legacy=grouped.get('legacy_full_worker0')
    same_actor=None
    if first and resume and legacy and result.get('legacy_full_same_actor_exact') and result.get('expected_worker_delivery_exact'):
        same_actor=dict(actor='w000',scoped_tx_bytes=first['tx_bytes']+resume['tx_bytes'],scoped_rx_bytes=first['rx_bytes']+resume['rx_bytes'],
                        legacy_full_tx_bytes=legacy['tx_bytes'],legacy_full_rx_bytes=legacy['rx_bytes'],semantics='same manifest/actor/key; scoped intended visibility vs legacy explicitly full history, not equivalent authorization')
    rss=None
    if resource is not None:
        raw=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        if sys.platform.startswith('linux'):rss=dict(value=raw,unit='KiB',scope='fresh process self peak, all server and client threads')
        elif sys.platform=='darwin':rss=dict(value=raw,unit='bytes',scope='fresh process self peak, all server and client threads')
    result.update(wall_ns=time.monotonic_ns()-start_wall,cpu_process_ns=time.process_time_ns()-start_cpu,peak_rss=rss,
                  peak_rss_unknown_reason=None if rss else 'resource/platform unit unavailable',peak_active_client_operations=peak_active,
                  application_boundary='client socket.sendall successful request bytes and socket.recv actual bytes including challenge/response NDJSON framing; not TCP/IP bytes; send error partial unknown',
                  bytes_tx_known=sum(r['tx_bytes'] for r in records),bytes_rx=sum(r['rx_bytes'] for r in records),
                  bytes_tx_complete=not any(r['send_partial_unknown'] for r in records),operation_groups=grouped,
                  same_actor_full_vs_scoped=same_actor,operations=records,cleanup=cleanup)
    return result
def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--source-dir',type=Path,default=DEFAULT_SOURCE)
    ap.add_argument('--sample',type=int,choices=NSET)
    ap.add_argument('--repeats',type=int,default=3)
    ap.add_argument('--n',type=int,choices=NSET,nargs='+',default=NSET)
    args=ap.parse_args();source=args.source_dir.resolve()
    hashes={f:sha_file(source/f) for f in ('auth_gate.py','transport_gate.py','journal_gate.py','receipt_ledger.py','completion_gate.py')}
    if args.sample is not None:
        result=sample(args.sample,source);result['source_sha256']=hashes
        print(json.dumps(result,sort_keys=True,separators=(',',':')));return
    if not 3<=args.repeats<=10:ap.error('repeats must be 3..10')
    samples=[];aggregates={}
    for n in args.n:
        for repeat in range(args.repeats):
            try:
                proc=subprocess.run([sys.executable,'-B',str(Path(__file__).resolve()),'--source-dir',str(source),'--sample',str(n)],capture_output=True,text=True,timeout=600)
            except subprocess.TimeoutExpired:
                samples.append(dict(n_logical_workers=n,repeat=repeat+1,status='FAILED',reason='benchmark child deadline; subprocess.run killed/reaped, metrics unknown',cpu_process_ns=None,wall_ns=None,peak_rss=None,bytes_tx_known=None,bytes_rx=None));continue
            if proc.returncode!=0:
                out=dict(n_logical_workers=n,status='FAILED',reason='child process failed',returncode=proc.returncode,stderr=proc.stderr[-2000:],cpu_process_ns=None,wall_ns=None,peak_rss=None,bytes_tx_known=None,bytes_rx=None)
            else:out=json.loads(proc.stdout)
            out['repeat']=repeat+1;samples.append(out)
        vals=[x for x in samples if x['n_logical_workers']==n and x['status']=='PASS']
        aggregates[str(n)]=dict(samples_passed=len(vals),samples_failed=args.repeats-len(vals),wall_ns=stats([x['wall_ns'] for x in vals]),cpu_process_ns=stats([x['cpu_process_ns'] for x in vals]),bytes_tx=stats([x['bytes_tx_known'] for x in vals if x['bytes_tx_complete']]),bytes_rx=stats([x['bytes_rx'] for x in vals]))
    print(json.dumps(dict(scope='local synthetic logical actors, not LLM agents',source_sha256=hashes,benchmark_sha256=sha_file(__file__),host=dict(system=platform.system(),machine=platform.machine(),python=sys.version,logical_cpu_count=os.cpu_count()),concurrency_limit=4,repeats=args.repeats,summary=aggregates,samples=samples),sort_keys=True,indent=2))
if __name__=='__main__':main()
