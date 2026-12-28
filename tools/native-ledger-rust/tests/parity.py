import json,sys,pathlib,subprocess,tempfile,time,resource,statistics,hashlib,os,sqlite3
HERE=pathlib.Path(__file__).resolve().parent;ROOT=HERE.parent;BIN=ROOT/'target/release/swarm-native-ledger-research';PYTHON=HERE/'reference_cli.py'
def canonical(x):return json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)
def request(p,q):
 p.stdin.write(canonical(q)+'\n');p.stdin.flush();line=p.stdout.readline()
 if not line:raise RuntimeError('process terminated')
 return json.loads(line)
def hashval(s):return hashlib.sha256(s.encode()).hexdigest()
def fixture(n):
 ws=[f'w{i:03d}' for i in range(n)];profiles={w:{'topics':[f't{i%4}',f't{(i+1)%4}'],'tags':['common',f'tag{i%3}']} for i,w in enumerate(ws)}
 spec={'workers':ws,'verifiers':['v'],'profiles':profiles}
 ops=[{'op':'open','spec':spec,'routed':True}]
 ops += [{'op':'hypothesis','worker':w,'seq':1,'text':'synthetic independent'} for w in ws]
 for i,w in enumerate(ws):
  for j in range(3):ops.append({'op':'offer','worker':w,'seq':j+2,'fact_id':f'f{i:03d}-{j}','topic':f't{(i+j)%4}','claim':f'synthetic claim {i:03d}-{j}','evidence_ref':f'synthetic ref {i:03d}-{j}','evidence_sha256':hashval(f'{i}:{j}'),'tags':['common',f'tag{(i+j)%3}'],'priority':'warning' if j==0 else 'normal'})
 for rnd in range(2):
  for w in ws:ops.append({'op':'pull','worker':w,'seq_start':100+10*rnd,'limit':5,'request_id':f'round-{rnd}'})
 for w in ws:ops.append({'op':'pull','worker':w,'seq_start':100,'limit':5,'request_id':'round-0'})
 ops.extend([{'op':'report'},
 {'op':'pull','worker':ws[0],'seq_start':200,'limit':True},
 {'op':'pull','worker':ws[0],'seq_start':200,'limit':51},
 {**ops[n+1],'priority':'unapproved'},
 {'op':'report'},{'op':'close'},{'op':'open','routed':True},{'op':'report'},{'op':'close'}])
 return ops
def general(routed):
 roles={'workers':['日本','B','C'],'verifiers':['V']};spec={**roles,'profiles':{'日本':{'topics':['T','別'],'tags':['x','y']},'B':{'topics':['T'],'tags':['x']},'C':{'topics':['別'],'tags':['y']}}} if routed else roles
 ops=[{'op':'open','spec':spec,'routed':routed}]
 ops += [{'op':'hypothesis','worker':'日本','seq':10**30,'text':'公開仮説'},{'op':'hypothesis','worker':'B','seq':1,'text':'independent B'},{'op':'hypothesis','worker':'C','seq':1,'text':'independent C'}]
 def of(w,seq,f,claim,topic,tags,priority='normal',parents=[]):
  o={'op':'offer','worker':w,'seq':seq,'fact_id':f,'topic':topic,'claim':claim,'evidence_ref':'証拠A','evidence_sha256':hashval(f),'parents':parents}
  if routed:o.update(tags=tags,priority=priority)
  return o
 o=of('日本',10**30+1,'事実','日本語 "\\ quote', 'T',['x','y'],'warning');ops += [o,o,{**o,'claim':'conflict'},of('日本',10**30+2,'other','normal','別',['y'])]
 if routed:ops += [{'op':'pull','worker':'B','seq_start':100,'limit':5,'request_id':'a'},{'op':'pull','worker':'B','seq_start':100,'limit':5,'request_id':'a'},{'op':'pull','worker':'B','seq_start':100,'limit':1,'request_id':'a'},{'op':'pull','worker':'C','seq_start':100,'limit':3,'request_id':'b'}]
 else:ops += [{'op':'receive','worker':'B','seq':100,'fact_id':'事実'},{'op':'receive','worker':'B','seq':100,'fact_id':'事実'},{'op':'receive','worker':'C','seq':100,'fact_id':'other'}]
 ad={'op':'adopt','worker':'B','seq':200,'fact_id':'事実','receipt_event_id':'B:100','artifact_sha256':hashval('new artifact'),'change_ref':'実装','outcome':'adopted'}
 ver={'op':'verify_adoption','verifier':'V','seq':1,'adoption_id':'B:200','artifact_sha256':ad['artifact_sha256'],'passed':True,'evidence_ref':'目視'}
 ops += [ad,ad,{**ad,'worker':'C'},ver,ver,{**ver,'passed':False},of('B',2,'derived','new','T',['x'],parents=['事実','B:100']),of('C',2,'bad','bad','T',['x'],parents=['missing']),{'op':'report'},{'op':'close'},{'op':'open','routed':routed},{'op':'report'},{'op':'close'}]
 return ops
def normalized_db(path):
 with sqlite3.connect(path) as db:
  assert db.execute('pragma integrity_check').fetchone()[0]=='ok'
  raw=db.execute('select cursor,wire from receipt_journal order by cursor').fetchall();norm=[];total=0
  for c,w in raw:
   v=json.loads(w);assert canonical(v)==w,(v,w);v['e'][3]=0;s=canonical(v);norm.append((c,s));total+=len(w.encode())-len(s.encode())
  route=db.execute('select cursor,wire from route_journal order by cursor').fetchall() if db.execute("select name from sqlite_master where name='route_journal'").fetchone() else []
  return norm,route,total
def run_one(cmd,path,ops):
 p=subprocess.Popen([*cmd,str(path)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,bufsize=1,encoding='utf-8')
 start=time.monotonic_ns()
 try:
  replies=[request(p,q) for q in ops]
  elapsed=time.monotonic_ns()-start
  rss=int(next(s for s in pathlib.Path(f'/proc/{p.pid}/status').read_text().splitlines() if s.startswith('VmHWM:')).split()[1])*1024
 finally:
  p.stdin.close();p.wait(timeout=10)
 assert p.returncode==0
 return {'replies':replies,'wall_ns':elapsed,'rss':rss,'db':normalized_db(path)}
def normal_report(value,offset):
 d=json.loads(json.dumps(value));d['latency'].pop('p50_seconds')
 for k in ('wire_bytes','ledger_wire_bytes','total_communication_bytes'):
  if k in d:d[k]-=offset
 # density depends on timestamp bytes, renormalize
 den=d.get('total_communication_bytes',d['wire_bytes']);d['density_per_kib']=1024*d['verified_adoptions']/den if den else 0
 return d
def compare(a,b,ops):
 assert a['db'][:2]==b['db'][:2],('journal mismatch',a['db'][:2],b['db'][:2])
 for i,(x,y,q) in enumerate(zip(a['replies'],b['replies'],ops)):
  assert x['ok']==y['ok'],(i,q,x,y)
  if x['ok']:
   if q['op']=='report':
    # All report operations are after writes end, so final journal offset applies.
    xx=normal_report(x['result'],a['db'][2]);yy=normal_report(y['result'],b['db'][2]);assert xx==yy,(i,q,xx,yy)
   else:assert x['result']==y['result'],(i,q,x,y)
def experiment(name,ops,reps):
 samples=[]
 for i in range(reps):
  with tempfile.TemporaryDirectory() as d:
   p=pathlib.Path(d);out={}
   for k in ('py','rust') if i%2==0 else ('rust','py'):
    out[k]=run_one([sys.executable,'-B',str(PYTHON)] if k=='py' else [str(BIN)],p/(k+'.db'),ops)
   compare(out['py'],out['rust'],ops)
   samples.append({k:{'wall_ns':v['wall_ns'],'rss':v['rss'],'journal_rows':len(v['db'][0]),'route_rows':len(v['db'][1]),'receipt_journal_sha':hashval(canonical(v['db'][0])),'route_journal_sha':hashval(canonical(v['db'][1])),'operations':len(v['replies']),'rejected':sum(not r['ok'] for r in v['replies'])}for k,v in out.items()})
 med=lambda k,f:statistics.median(s[k][f] for s in samples)
 row={'name':name,'python_ms':med('py','wall_ns')/1e6,'rust_ms':med('rust','wall_ns')/1e6,'speedup':med('py','wall_ns')/med('rust','wall_ns'),'python_rss':med('py','rss'),'rust_rss':med('rust','rss'),'all_parity':True,'samples':samples};print({k:v for k,v in row.items() if k!='samples'},flush=True);return row
if __name__=='__main__':
 assert sqlite3.sqlite_version=='3.46.1'
 tests=[experiment('base-general',general(False),1),experiment('routed-general',general(True),1)]
 for n in (4,20,100):tests.append(experiment(str(n),fixture(n),5))
 (ROOT/'parity-results.json').write_text(json.dumps({'sqlite':sqlite3.sqlite_version,'scope':'same JSON request, Python and Rust child process, SQLite WAL FULL, exact canonical journals and results except timing, no external/real LLM','tests':tests},ensure_ascii=False,indent=2))
