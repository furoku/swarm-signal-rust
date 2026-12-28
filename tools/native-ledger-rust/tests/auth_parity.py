"""Independent Python oracle for Rust auth primitives; keys are synthetic."""
import base64,copy,json,pathlib,random,struct,sys,math,os,subprocess
here=pathlib.Path(__file__).resolve()
candidates=[pathlib.Path(os.environ["SWARM_REFERENCE_ROOT"])] if "SWARM_REFERENCE_ROOT" in os.environ else [a/s for a in here.parents for s in ("candidate/skills/swarm-signal/scripts","skills/swarm-signal/scripts")]
root=next(p for p in candidates if (p/"auth_gate.py").is_file());sys.path.insert(0,str(root))
import auth_gate as auth
from parity import request
from hashlib import sha256
binary=here.parents[1]/"target/release/swarm-native-ledger-research"
p=subprocess.Popen([str(binary),":memory:"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
counts={}
def check(label,condition):
 if not condition:raise AssertionError(label)
 counts[label]=counts.get(label,0)+1
def call(q):return request(p,q)
def canonical(x):
 r=call({"op":"auth_canonical","value":x}); check("canonical",r["ok"] and r["result"]==auth._canonical(x).decode())
manifest={"run_id":"研究","workers":["A","日本"],"verifiers":["V"],"criteria":["正しさ"],"candidate_worker":"A"}
keys={actor:sha256(("synthetic-"+actor).encode()).digest() for actor in ["A","日本","V"]};wirekeys={a:base64.b64encode(k).decode() for a,k in keys.items()}
rng=random.Random(20261228)
values=[None,True,False,0,-1,10**30,-0.0,1.0,1e-4,1e-5,1e15,1e16,1e20,1.23e-100,"A😀\u0000\n日本",{"a":1,"é":[3,None]},2**4096-1,-(2**4096-1)]
for x in values:canonical(x)
for _ in range(5000):
 x=struct.unpack(">d",rng.randbytes(8))[0]
 if math.isfinite(x):canonical(x)
envelopes=[];previous={a:"0"*64 for a in keys};seqs={a:0 for a in keys}
for i in range(100):
 a=list(keys)[i%3];seqs[a]+=1
 event={"actor":a,"kind":"synthetic","value":values[i%len(values)],"seq":i}
 q={"op":"auth_sign","manifest":manifest,"event":event,"sequence":seqs[a],"previous":previous[a],"key":wirekeys[a],"prepared":bool(i%2)}
 e=auth.sign_prepared(auth.prepare_manifest(manifest),event,seqs[a],previous[a],keys[a]) if i%2 else auth.sign_envelope(manifest,event,seqs[a],previous[a],keys[a])
 r=call(q);check("sign",r["ok"] and r["result"]==e)
 d=auth.envelope_digest(e);check("digest",call({"op":"auth_digest","envelope":e})["result"]==d);previous[a]=d;envelopes.append(e)
def verify(m,envs,k,expected):
 q={"op":"auth_check","manifest":m,"envelopes":envs,"keys":{a:base64.b64encode(b).decode() for a,b in k.items()}}
 r=call(q)
 try: mh=auth._shape(m,envs,b"fixture",k);events=auth._authenticate(mh,envs,k); py=True
 except Exception:py=False
 check("chain",py==expected and r["ok"]==expected)
 if expected:check("events",r["result"]["events"]==events)
verify(manifest,envelopes,keys,True)
for index in (0,1,15,99):
 for field in ("mac","previous","sequence","event"):
  env=copy.deepcopy(envelopes)
  env[index][field]= {"mac":"f"*64,"previous":"f"*64,"sequence":1001,"event":{"actor":"A","changed":True}}[field]
  verify(manifest,env,keys,False)
verify(manifest,envelopes[:20]+envelopes[21:],keys,False)
verify(manifest,[envelopes[0]]+envelopes,keys,False)
verify({**manifest,"run_id":"other"},envelopes,keys,False)
verify(manifest,envelopes,{**keys,"V":keys["A"]+b"\0"},False)
verify(manifest,envelopes,{**keys,"V":b"short"},False)
verify(manifest,envelopes,{**keys,"V":b"x"*32},False)
check("reject-bound",not call({"op":"auth_canonical","value":2**4096})["ok"])
check("reject-depth",not call({"op":"auth_canonical","value":json.loads("["*33+"0"+"]"*33)})["ok"])
p.stdin.close();p.wait(timeout=5);check("exit",p.returncode==0)
print(counts);(here.parents[1]/"auth-parity-results.json").write_text(json.dumps({"scope":"signing, hash, per-actor chain authentication only; no completion certificate or product deployment","counts":counts,"all_passed":True},indent=2))
