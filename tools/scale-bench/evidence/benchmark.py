#!/usr/bin/env python3
"""Portable serial EvidenceBus synthetic logical actor scale benchmark.

Actual local SQLite/API processing; explicitly no authentication, network
bytes, real model execution or paid usage claim.
"""
import argparse, hashlib, json, math, pathlib, platform, sqlite3, statistics
import subprocess, sys, tempfile, time
from collections import defaultdict
try:import resource
except ImportError:resource=None

HERE=pathlib.Path(__file__).resolve().parent
DEFAULT_BASE=HERE.parents[1]/'staging-v17-prerequisite/skills/swarm-signal/scripts'
SIZES=(4,20,50,100)
REPEATS=3
TOPICS=tuple(f'topic-{i}' for i in range(4))
LIMIT=12
PAGE=31
SUMMARIES=('alpha beta','alpha zeta')
EVIDENCE='proof '+('x'*58)
HYPOTHESIS='independent fixed hypothesis'
QUERY='alpha beta'

def wire(x):return json.dumps(x,ensure_ascii=True,sort_keys=True,separators=(',',':'),allow_nan=False).encode('utf-8')
def sha_bytes(b):return hashlib.sha256(b).hexdigest()
def sha_file(p):return sha_bytes(p.read_bytes())
def check(ok,msg):
    if not ok:raise AssertionError(msg)
def actor(i):return f'actor-{i:03d}'

def build_fixture(n):
    check(n in SIZES,'unsupported size')
    actors=[actor(i) for i in range(n)]
    all_events=[]
    for a in actors:
        all_events.append({'event_id':f'{a}:1','worker':a,'kind':'message','sequence':1,'channel':'hypothesis','text':HYPOTHESIS})
    for a in actors:
        seq=2
        for topic in TOPICS:
            for s in SUMMARIES:
                all_events.append({'event_id':f'{a}:{seq}','worker':a,'kind':'message','sequence':seq,
                  'channel':'evidence','topic':topic,'summary':s,'evidence':EVIDENCE,'units':0,'parents':[]})
                seq+=1
    fixture={'actors':actors,'events':all_events,'topics':list(TOPICS),'search_limit':LIMIT,'poll_page':PAGE,
      'queries':[{'topic':t,'query':QUERY} for t in TOPICS]+[{'topic':TOPICS[0],'query':''},{'topic':TOPICS[0],'query':'zznever'}],
      'duplicate_hypotheses_per_actor':1,'duplicate_publish_per_actor':1,
      'conflicting_hypotheses_per_actor':1,'conflicting_publish_per_actor':1}
    return fixture

def source_hashes(base):
    return {name:sha_file(base/name) for name in ('evidence_bus.py','durable_signal.py','signal_demo.py')}

def host_info():
    value={'os':platform.system(),'release':platform.release(),'machine':platform.machine(),'python':sys.version,
       'sqlite':sqlite3.sqlite_version,'implementation':platform.python_implementation()}
    return {'fields':value,'sha256':sha_bytes(wire(value))}

def rss():
    if resource is None:return {'value':None,'unit':'bytes','scope':'case child process lifetime peak RSS','unknown_reason':'resource module unavailable'}
    v=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    system=platform.system()
    if system not in ('Linux','Darwin'):return {'value':None,'unit':'bytes','scope':'case child process lifetime peak RSS','unknown_reason':'ru_maxrss unit not established for platform','raw':v}
    return {'value':int(v*(1024 if system=='Linux' else 1)),'unit':'bytes','scope':'case child process lifetime peak RSS including fixture/oracle; not sum or system total','unknown_reason':None}

def expected_search(rows,a,t,q):
    # Independent oracle for the fixed vocabulary: rank by literal known term
    # count (2 for alpha beta, 1 for alpha zeta), then decreasing cursor.
    candidates=[r for r in rows if r['event']['channel']=='evidence' and r['event']['topic']==t and r['event']['worker']!=a]
    if q=='zznever':return []
    if q==QUERY:candidates.sort(key=lambda r:(2 if r['event']['summary']=='alpha beta' else 1,r['cursor']),reverse=True)
    elif q=='':candidates.sort(key=lambda r:r['cursor'],reverse=True)
    else:raise AssertionError('unexpected fixture query')
    return candidates[:LIMIT]

def measure_case(base,n,repeat):
    sys.path.insert(0,str(base))
    from evidence_bus import EvidenceBus
    f=build_fixture(n);actors=f['actors'];rows=[{'cursor':i+1,'event':e} for i,e in enumerate(f['events'])]
    stages=defaultdict(lambda:{'calls':0,'cpu_ns':0,'wall_ns':0,'serialized_request_bytes':0,'serialized_response_bytes':0,'returned_rows':0,'expected_rejections':0})
    def call(stage,name,fn,args,*,kwargs=None,reject=False):
        kwargs=kwargs or {}
        st=stages[stage]
        st['calls']+=1
        st['serialized_request_bytes']+=len(wire({'op':name,'args':list(args),'kwargs':kwargs}))
        before_w=time.monotonic_ns();before_c=time.process_time_ns()
        try:
            result=fn(*args,**kwargs)
        except ValueError as exc:
            st['cpu_ns']+=time.process_time_ns()-before_c;st['wall_ns']+=time.monotonic_ns()-before_w
            if not reject:raise
            st['expected_rejections']+=1
            st['serialized_response_bytes']+=len(wire({'error':'ValueError','message':str(exc)}))
            return None
        st['cpu_ns']+=time.process_time_ns()-before_c;st['wall_ns']+=time.monotonic_ns()-before_w
        check(not reject,f'{name}: expected rejection not observed')
        st['serialized_response_bytes']+=len(wire({'value':result}))
        if isinstance(result,list):st['returned_rows']+=len(result)
        elif isinstance(result,dict) and 'events' in result:st['returned_rows']+=len(result['events'])
        return result
    rejected=duplicates=delivery_rows=leaks=0
    case_w=time.monotonic_ns();case_c=time.process_time_ns()
    temp=tempfile.TemporaryDirectory(prefix='ss18-bus-')
    directory=pathlib.Path(temp.name);db=directory/'bus.sqlite'
    live_files={}
    closed_files={}
    expected_deliveries=0
    try:
        with EvidenceBus(db) as bus:
            # All hypotheses locked before any offers are posted.
            for a in actors:
                check(call('ingest','hypothesis',bus.hypothesis,(a,1,HYPOTHESIS)) is True,'hypothesis not accepted')
                check(call('duplicate','hypothesis',bus.hypothesis,(a,1,HYPOTHESIS)) is False,'duplicate hypothesis changed state');duplicates+=1
                call('duplicate','hypothesis',bus.hypothesis,(a,2,'changed'),reject=True);rejected+=1
            for row in rows[n:]:
                e=row['event'];args=(e['worker'],e['sequence'],e['topic'],e['summary'],e['evidence'])
                check(call('ingest','publish',bus.publish,args) is True,'publish not accepted')
                if e['sequence']==2:
                    check(call('duplicate','publish',bus.publish,args) is False,'duplicate publish changed state');duplicates+=1
                    call('duplicate','publish',bus.publish,args[:3]+('altered',args[4]),reject=True);rejected+=1
            call('duplicate','search',bus.search,('no-hypothesis',TOPICS[0],QUERY,LIMIT),reject=True);rejected+=1
            for a in actors:
                for q in f['queries']:
                    t,query=q['topic'],q['query'];expected=expected_search(rows,a,t,query)
                    got=call('search','search',bus.search,(a,t,query,LIMIT))
                    leaks+=sum(row['event']['worker']==a or row['event']['topic']!=t or row['event']['channel']!='evidence' for row in got)
                    delivery_rows+=len(got);expected_deliveries+=len(expected)
                    check(got==expected,'search response differs from independent full expected rows/order')
            # Operator poll is intentionally topic-scoped, not recipient scoped.
            for t in TOPICS:
                expected=[r for r in rows if r['event']['channel']=='evidence' and r['event']['topic']==t]
                got=[];cursor=0
                while True:
                    page=call('audit','poll',bus.poll,(t,cursor,PAGE))
                    if not page['events']:
                        check(page['next_cursor']>=cursor,'poll terminal cursor regressed')
                        break
                    check(page['next_cursor']>cursor,'poll cursor not increasing')
                    got.extend(page['events']);cursor=page['next_cursor']
                check(got==expected,'poll topic exact rows mismatch')
            audit=call('audit','observe',bus.observe,(0,len(rows)+1))
            check(audit=={'events':rows,'next_cursor':len(rows)},'audit count/identity mismatch; duplicate leaked')
            check(leaks==0 and delivery_rows==expected_deliveries,'scope violation')
            live_files={p.name:p.stat().st_size for p in sorted(directory.iterdir()) if p.is_file()}
        # Reopen persisted DB, check actual replay plus one representative query.
        with EvidenceBus(db) as bus:
            audit=call('reopen','observe',bus.observe,(0,len(rows)+1))
            check(audit=={'events':rows,'next_cursor':len(rows)},'persisted audit mismatch')
            actual=call('reopen','search',bus.search,(actors[0],TOPICS[0],QUERY,LIMIT))
            check(actual==expected_search(rows,actors[0],TOPICS[0],QUERY),'persisted query mismatch')
        closed_files={p.name:p.stat().st_size for p in sorted(directory.iterdir()) if p.is_file()}
        # Query stored canonical JSON lengths independently, not physical IO.
        con=sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)
        try:
            stored_rows,stored_bytes=con.execute('SELECT COUNT(*),COALESCE(SUM(length(CAST(wire AS BLOB))),0) FROM events').fetchone()
        finally:con.close()
        check(stored_rows==len(rows),'persisted row count mismatch')
        check(stored_bytes==sum(len(wire(r['event'])) for r in rows),'stored canonical bytes mismatch')
    finally:
        temp.cleanup()
    case_wall=time.monotonic_ns()-case_w;case_cpu=time.process_time_ns()-case_c
    check(not directory.exists(),'temporary case files not cleaned')
    return {'n':n,'repeat':repeat,'status':'PASS','fixture_sha256':sha_bytes(wire(f)),
       'source_sha256':source_hashes(base),'script_sha256':sha_file(HERE/'benchmark.py'),'host':host_info(),
       'logical_actors':n,'actual_case_processes':1,'max_concurrent_workers':1,'hypotheses':n,'events_per_actor':8,
       'evidence_events':8*n,'stored_events':stored_rows,'payload_evidence_bytes_each':len(EVIDENCE.encode()),
       'payload_summary_bytes_each':len(SUMMARIES[0].encode()),'search_calls_per_actor':len(f['queries']),
       'search_expected_rows':expected_deliveries,'search_actual_rows':delivery_rows,
       'topic_self_hypothesis_filter_violations':leaks,'exact_order_and_payload_checks':True,
       'identical_duplicate_rejections':duplicates,'conflicting_or_unregistered_rejections':rejected,
       'case_cpu_ns':case_cpu,'case_wall_ns':case_wall,'rss':rss(),'stages':dict(stages),
       'serialized_application_request_bytes':sum(x['serialized_request_bytes'] for x in stages.values()),
       'serialized_application_response_bytes':sum(x['serialized_response_bytes'] for x in stages.values()),
       'stored_canonical_event_bytes':stored_bytes,'db_files_at_live_snapshot_bytes':live_files,
       'db_files_after_close_bytes':closed_files,'temporary_cleanup_verified':True,'db_closed_and_reopened':True,
       'transport_bytes':None,'transport_bytes_unknown_reason':'direct in-process calls; no transport instrumented',
       'actual_disk_io_bytes':None,'actual_disk_io_bytes_unknown_reason':'snapshot file sizes and canonical bytes are not physical disk IO counters',
       'model_cost':None,'model_cost_unknown_reason':'no actual model calls or provider receipts',
       'recipient_acl':None,'recipient_acl_unknown_reason':'EvidenceBus is local topic/self filtering, not an authenticated recipient ACL'}

def summarize(rows,field):
    vals=[r[field] for r in rows if r.get('status')=='PASS' and r.get(field) is not None]
    return {'samples':len(vals),'p50':statistics.median(vals) if vals else None,
      'p95_nearest_rank':sorted(vals)[math.ceil(.95*len(vals))-1] if vals else None,
      'unknown_reason':None if len(vals)==len(rows) else 'one or more case measurements unavailable; inspect samples'}

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--base',type=pathlib.Path,default=DEFAULT_BASE)
    p.add_argument('--case',type=int,choices=SIZES)
    p.add_argument('--repeat',type=int,choices=range(1,REPEATS+1),default=1)
    args=p.parse_args(argv);base=args.base.resolve()
    if args.case is not None:
        print(wire(measure_case(base,args.case,args.repeat)).decode());return 0
    samples=[]
    for n in SIZES:
        for rep in range(1,REPEATS+1):
            fixture_sha=sha_bytes(wire(build_fixture(n)))
            try:
                proc=subprocess.run([sys.executable,'-B',str(HERE/'benchmark.py'),'--base',str(base),'--case',str(n),'--repeat',str(rep)],capture_output=True,text=True,timeout=120)
                if proc.returncode!=0:
                    samples.append({'n':n,'repeat':rep,'status':'FAIL','fixture_sha256':fixture_sha,'child_exit_code':proc.returncode,'child_reaped':True,'error':proc.stderr[-4000:],
                      'metrics_unknown_reason':'child did not produce verified measurement'});continue
                r=json.loads(proc.stdout)
                check(r['n']==n and r['repeat']==rep and r['fixture_sha256']==fixture_sha,'child identity mismatch')
                r['child_exit_code']=proc.returncode;r['child_reaped']=True;samples.append(r)
            except (subprocess.TimeoutExpired,ValueError,AssertionError,OSError) as e:
                samples.append({'n':n,'repeat':rep,'status':'FAIL','fixture_sha256':fixture_sha,'metrics_unknown_reason':str(e),'child_reaped':True if isinstance(e,subprocess.TimeoutExpired) else None})
    metrics=('case_cpu_ns','case_wall_ns','serialized_application_request_bytes','serialized_application_response_bytes','stored_canonical_event_bytes')
    summary={str(n):{**{k:summarize([r for r in samples if r['n']==n],k) for k in metrics},
      'rss_bytes':summarize([dict(r,rss_bytes=r.get('rss',{}).get('value')) for r in samples if r['n']==n],'rss_bytes')} for n in SIZES}
    output={'version':1,'scope':'actual local SQLite/API processing; deterministic synthetic logical actors only; no speedup comparison',
      'source_sha256':source_hashes(base),'script_sha256':sha_file(HERE/'benchmark.py'),'host':host_info(),
      'fixed_sizes':list(SIZES),'repeats':REPEATS,'samples':samples,'summary':summary,
      'canonical_byte_definition':'UTF-8 compact sorted-key ASCII JSON, benchmark request/response wrapper at direct API boundary; not network payload',
      'p95_definition':'nearest rank; with n=3 equals maximum','status':'PASS' if all(r['status']=='PASS' for r in samples) else 'FAIL'}
    print(json.dumps(output,sort_keys=True,indent=2,allow_nan=False))
    return 0 if output['status']=='PASS' else 1
if __name__=='__main__':raise SystemExit(main())
