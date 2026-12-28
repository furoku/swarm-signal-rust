"""Paired synthetic native/Python authenticated journal benchmark."""
import base64,json,os,pathlib,sys,subprocess,tempfile,time,statistics,sqlite3
from hashlib import sha256
from parity import request,canonical
here=pathlib.Path(__file__).resolve();roots=[pathlib.Path(os.environ["SWARM_REFERENCE_ROOT"])] if "SWARM_REFERENCE_ROOT" in os.environ else [a/s for a in here.parents for s in ("candidate/skills/swarm-signal/scripts","skills/swarm-signal/scripts")];root=next(p for p in roots if (p/"journal_gate.py").is_file());sys.path.insert(0,str(root))
from auth_gate import sign_envelope,envelope_digest
from journal_gate import _feed_prefix_envelopes,_feed_positions,Manifest
def b64(x):return base64.b64encode(x).decode()
def fixture(n):
 workers=[f"w{i:03}" for i in range(n)];v="verifier";m={"run_id":"bench","workers":workers,"verifiers":[v],"criteria":["q"],"candidate_worker":workers[0]}
 keys={a:sha256(("test-"+a).encode()).digest() for a in workers+[v]};state={a:(0,"0"*64) for a in keys};art=b"synthetic artifact";h=sha256(art).hexdigest();evidence=b"synthetic evidence";x=sha256(evidence).hexdigest();env=[]
 def event(i,a,k,**kwargs):
  seq,prev=state[a];e=sign_envelope(m,dict(id=i,actor=a,kind=k,run_id=m["run_id"],**kwargs),seq+1,prev,keys[a]);state[a]=(seq+1,envelope_digest(e));env.append(e)
 for i,a in enumerate(workers):event(f"h{i}",a,"hypothesis",text=f"hypothesis {i}")
 for i,a in enumerate(workers):
  b=workers[(i+1)%n];event(f"o{i}",a,"offer",fact=f"fact{i}",recipients=[b],evidence_sha256=x);event(f"r{i}",b,"receipt",offer=f"o{i}");event(f"d{i}",b,"disposition",receipt=f"r{i}",artifact_sha256=h,outcome="adopted",reason="synthetic");event(f"v{i}",v,"verdict",disposition=f"d{i}",artifact_sha256=h,passed=True,evidence_sha256=x)
 event("c",workers[0],"candidate",artifact_sha256=h);event("f",v,"final_verify",candidate="c",artifact_sha256=h,checks={"q":True},evidence_sha256=x)
 ops=[{"op":"journal_open","manifest":m,"keys":{a:b64(k) for a,k in keys.items()}}]+[{"op":"journal_append","envelope":e} for e in env]
 write_end=len(ops)
 scoped=_feed_positions(env,Manifest.parse(m))
 for rep in range(3):
  for a,indices in scoped.items():
   visible=[env[i] for i in indices];cursor=min(rep,len(visible));ops.append({"op":"journal_feed","actor":a,"cursor":cursor,"limit":3,"anchor":_feed_prefix_envelopes(visible[:cursor])})
 ops.extend([{"op":"journal_page","cursor":0,"limit":100},{"op":"journal_events"},{"op":"journal_cert_issue","artifact":b64(art),"evidence":{x:b64(evidence)},"verifier_key":b64(sha256(b"cert key").digest())},{"op":"journal_close"}])
 return ops,write_end
def run(cmd,path,ops,write_end):
 p=subprocess.Popen([*cmd,str(path)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
 start=time.monotonic_ns();a=[]
 for i,op in enumerate(ops):
  a.append(request(p,op))
  if i+1==write_end:mid=time.monotonic_ns()
 end=time.monotonic_ns()
 rss=int(next(x for x in pathlib.Path(f"/proc/{p.pid}/status").read_text().splitlines() if x.startswith("VmHWM:")).split()[1])*1024
 p.stdin.close();p.wait(timeout=10);assert p.returncode==0
 with sqlite3.connect(path) as d:rows=[d.execute("SELECT * FROM "+t+" ORDER BY "+c).fetchall() for t,c in (("config","manifest_hash"),("key_proofs","actor"),("records","eid"))]
 return {"replies":a,"write_ns":mid-start,"read_ns":end-mid,"total_ns":end-start,"rss":rss,"rows":rows}
if __name__=="__main__":
 assert sqlite3.sqlite_version=="3.46.1"
 bin=here.parents[1]/"target/release/swarm-native-ledger-research";py=[sys.executable,"-B",str(here.parent/"journal_reference_cli.py")];out=[]
 for n in (4,20,100):
  ops,write_end=fixture(n);samples=[]
  for i in range(3):
   with tempfile.TemporaryDirectory() as d:
    d=pathlib.Path(d);r={}
    for k in ("py","rust") if i%2==0 else ("rust","py"):r[k]=run(py if k=="py" else [str(bin)],d/(k+".db"),ops,write_end)
    assert r["py"]["replies"]==r["rust"]["replies"],"reply mismatch"
    assert r["py"]["rows"]==r["rust"]["rows"],"row mismatch"
    assert all(x["ok"] for x in r["rust"]["replies"])
    samples.append({k:{f:v[f] for f in ("write_ns","read_ns","total_ns","rss")} for k,v in r.items()})
  med=lambda k,f:statistics.median(x[k][f] for x in samples)
  row={"n":n,"operations":len(ops),"write_speedup":med("py","write_ns")/med("rust","write_ns"),"read_speedup":med("py","read_ns")/med("rust","read_ns"),"total_speedup":med("py","total_ns")/med("rust","total_ns"),"py_ms":med("py","total_ns")/1e6,"rust_ms":med("rust","total_ns")/1e6,"samples":samples}
  out.append(row);print({k:v for k,v in row.items() if k!="samples"},flush=True)
 (here.parents[1]/"journal-bench-results.json").write_text(json.dumps({"scope":"synthetic signed actions including scoped anchored reads and certificate; same SQLite WAL FULL, exact row and reply parity","results":out},indent=2))
