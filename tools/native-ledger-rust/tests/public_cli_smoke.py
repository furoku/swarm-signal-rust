"""End-to-end Rust-first entry smoke: generated synthetic keys/evidence only."""
import base64,copy,hashlib,json,os,pathlib,shutil,subprocess,sys,tempfile
root=pathlib.Path(__file__).resolve().parents[3];cli=root/'swarm-signal';sys.path.insert(0,str(root/'skills/swarm-signal/scripts'))
from auth_gate import sign_envelope,envelope_digest,_canonical
from test_auth_gate import fixture,ART,KEYS
from transport_gate import Client
from journal_gate import Journal
from certificate_gate import issue_certificate
def run(*args,expect=0):
 p=subprocess.run([str(cli),*map(str,args)],capture_output=True,text=True,timeout=15)
 assert p.returncode==expect,(args,p.returncode,p.stdout,p.stderr)
 return p.stdout
def call(p,q):
 p.stdin.write(json.dumps(q,ensure_ascii=False)+'\n');p.stdin.flush();return json.loads(p.stdout.readline())
def process(*args):
 return subprocess.Popen([str(cli),*map(str,args)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
def finish(p,stop=None):
 if stop is not None:p.stdin.write(stop+'\n');p.stdin.flush()
 p.stdin.close();p.wait(timeout=10);assert p.returncode==0,p.stderr.read()
m,base=fixture();evidence=b'actual synthetic public CLI evidence';X=hashlib.sha256(evidence).hexdigest();vk=hashlib.sha256(b'public test verifier key').digest()
envelopes=[];prior={a:(0,'0'*64) for a in KEYS}
for e in base:
 event=copy.deepcopy(e['event'])
 if 'evidence_sha256' in event:event['evidence_sha256']=X
 a=event['actor'];seq,prev=prior[a];s=sign_envelope(m,event,seq+1,prev,KEYS[a]);envelopes.append(s);prior[a]=(seq+1,envelope_digest(s))
checks={}
checks['doctor_rust']='backend=rust' in run('doctor');assert checks['doctor_rust']
checks['version_rust']='backend=rust' in run('--version');assert checks['version_rust']
demo=json.loads(run('demo','--lanes',4));assert demo['winner']=='candidate-3' and demo['events']==9;checks['demo']=True
legacy=json.loads(run('legacy','demo','--lanes',4));assert {k:v for k,v in demo.items() if k!='elapsed_ms'}=={k:v for k,v in legacy.items() if k!='elapsed_ms'};checks['explicit_legacy_comparison']=True
with tempfile.TemporaryDirectory() as tmp:
 d=pathlib.Path(tmp);db=d/'journal.db';mf=d/'manifest.json';keys=d/'transport-keys.json';certkeys=d/'certificate-keys.json'
 wire={a:base64.b64encode(k).decode() for a,k in KEYS.items()};mf.write_bytes(_canonical(m));keys.write_bytes(_canonical(wire));certkeys.write_bytes(_canonical({a:k.hex() for a,k in KEYS.items()}))
 p=process('serve',db,mf,keys)
 ready=json.loads(p.stdout.readline());assert ready['host']=='127.0.0.1' and ready['status']=='READY'
 clients={}
 for a,k in KEYS.items():
  af=d/(a+'.json');af.write_bytes(_canonical(base64.b64encode(k).decode()));clients[a]=process('client',mf,af,a,ready['port'])
 for env in envelopes:
  a=env['event']['actor'];assert call(clients[a],{'op':'append','envelope':env})=={'status':'ACCEPTED'}
 events=call(clients['V'],{'op':'events','cursor':0,'limit':100});assert events['status']=='OK' and events['events']==envelopes
 feed=call(clients['A'],{'op':'feed','cursor':None,'limit':2});assert feed['status']=='OK' and len(feed['events'])==2
 ref=Client(('127.0.0.1',ready['port']),m,'A',KEYS['A']);assert ref.feed(None,2)==feed
 assert call(clients['B'],{'op':'feed','cursor':feed['cursor'],'limit':2})['status']=='REJECTED'
 assert call(clients['A'],{'op':'append','envelope':envelopes[0]})['status']=='DUPLICATE'
 for q in clients.values():finish(q)
 finish(p,'stop')
 checks['rust_server_client_8_signed_events_feed_cursor_replay']=True
 # Reopen from disk via default Rust user entry, audit actual supplied artifact.
 p=process('ledger',db)
 assert call(p,{'op':'journal_open','manifest':m,'keys':wire})=={'ok':True,'result':{'opened':True}}
 assert call(p,{'op':'journal_events'})=={'ok':True,'result':envelopes}
 a=call(p,{'op':'journal_audit','artifact':base64.b64encode(ART).decode()});assert a['ok'] and a['result']['status']=='PASS',a
 finish(p);checks['rust_durable_reopen_audit']=True
 evdir=d/'evidence';evdir.mkdir();(evdir/X).write_bytes(evidence);artifact=d/'artifact';artifact.write_bytes(ART);verifier=d/'verifier';verifier.write_text(vk.hex());cert=d/'cert.json'
 args=['--journal',db,'--manifest',mf,'--keys',certkeys,'--verifier-key',verifier,'--artifact',artifact,'--evidence-dir',evdir,'--certificate',cert]
 assert json.loads(run('issue',*args))=={'status':'PASS'}
 j=Journal(db,m,KEYS);expected=_canonical(issue_certificate(j,ART,{X:evidence},vk))+b'\n';j.close();assert cert.read_bytes()==expected
 assert json.loads(run('verify',*args,'--expected-run',m['run_id']))=={'status':'PASS'}
 (evdir/X).write_bytes(b'tampered');assert json.loads(run('verify',*args,'--expected-run',m['run_id'],expect=1))=={'status':'BLOCKED'}
 (evdir/X).write_bytes(evidence);assert json.loads(run('verify',*args,'--expected-run',m['run_id']))=={'status':'PASS'}
 checks['native_certificate_exact_python_oracle_evidence_tamper']=True
 # Missing or altered binary must not invoke Python. Use a local disposable copy only.
 isolated=d/'launcher-test';isolated.mkdir();shutil.copy2(cli,isolated/'swarm-signal')
 missing=subprocess.run([str(isolated/'swarm-signal'),'demo','--lanes','4'],capture_output=True);assert missing.returncode==2 and b'No fallback' in missing.stderr
 bundled=root/'bin/swarm-signal-linux-x86_64'
 if bundled.is_file() and sys.platform=='linux':
  bdir=isolated/'bin';bdir.mkdir();b=bdir/bundled.name;shutil.copy2(bundled,b);data=bytearray(b.read_bytes());data[-1]^=1;b.write_bytes(data)
  corrupt=subprocess.run([str(isolated/'swarm-signal'),'demo','--lanes','4'],capture_output=True);assert corrupt.returncode==3 and b'integrity mismatch' in corrupt.stderr
 checks['missing_binary_no_silent_fallback']=True
print(json.dumps({'checks':checks,'all_passed':all(checks.values()),'platform':sys.platform,'synthetic_only':True},indent=2))
