"""Compare the native file CLI to Python issue/verify and reject unsafe aliases."""
import base64,copy,json,pathlib,sys,subprocess,os,tempfile
from hashlib import sha256
here=pathlib.Path(__file__).resolve();roots=[pathlib.Path(os.environ["SWARM_REFERENCE_ROOT"])] if "SWARM_REFERENCE_ROOT" in os.environ else [a/s for a in here.parents for s in ("candidate/skills/swarm-signal/scripts","skills/swarm-signal/scripts")]
root=next(p for p in roots if (p/"certificate_gate.py").is_file());sys.path.insert(0,str(root))
from auth_gate import sign_envelope,envelope_digest,_canonical
from journal_gate import Journal
from test_auth_gate import fixture,ART,KEYS
from certificate_gate import issue_certificate
binary=here.parents[1]/"target/release/swarm-native-ledger-research"
m,base=fixture();evidence=b"actual synthetic evidence bytes";X=sha256(evidence).hexdigest();EV={X:evidence};vk=sha256(b"certificate key").digest()
envelopes=[];prior={a:(0,"0"*64) for a in KEYS}
for e in base:
 event=copy.deepcopy(e["event"])
 if "evidence_sha256" in event:event["evidence_sha256"]=X
 a=event["actor"];seq,prev=prior[a];s=sign_envelope(m,event,seq+1,prev,KEYS[a]);envelopes.append(s);prior[a]=(seq+1,envelope_digest(s))
counts={}
def check(label,c,detail=None):
 if not c:raise AssertionError((label,detail))
 counts[label]=counts.get(label,0)+1
with tempfile.TemporaryDirectory() as d:
 d=pathlib.Path(d);db=d/"j.db";j=Journal(db,m,KEYS)
 for e in envelopes:j.append(e)
 expected=_canonical(issue_certificate(j,ART,EV,vk))+b"\n";j.close()
 mf=d/"manifest.json";mf.write_bytes(_canonical(m));kf=d/"keys.json";kf.write_bytes(_canonical({a:k.hex() for a,k in KEYS.items()}));vf=d/"vk";vf.write_text(vk.hex());af=d/"artifact";af.write_bytes(ART);ev=d/"evidence";ev.mkdir();(ev/X).write_bytes(evidence);cert=d/"cert.json"
 args=["--journal",str(db),"--manifest",str(mf),"--keys",str(kf),"--verifier-key",str(vf),"--artifact",str(af),"--evidence-dir",str(ev)]
 def call(op,out=cert,ok=True,overrides=None):
  a=args[:]
  for k,v in (overrides or {}).items():a[a.index(k)+1]=str(v)
  r=subprocess.run([str(binary),op,*a,"--certificate",str(out),*(["--expected-run","r"] if op=="verify" else [])],capture_output=True,timeout=5)
  check("cli_result",r.returncode==(0 if ok else 1) and json.loads(r.stdout)=={"status":"PASS" if ok else "BLOCKED"},(r.returncode,r.stdout,r.stderr))
 call("issue");check("exact_bytes",cert.read_bytes()==expected);call("verify");call("issue",ok=False);check("preserved",cert.read_bytes()==expected)
 call("issue",out=af,ok=False);check("artifact_preserved",af.read_bytes()==ART)
 alias=d/"alias";os.link(kf,alias);call("issue",out=alias,ok=False)
 dest=d/"dangling";dest.symlink_to(d/"missing");call("issue",out=dest,ok=False);check("dangling_preserved",dest.is_symlink())
 call("issue",out=ev/"cert",ok=False);call("issue",out=pathlib.Path(str(db)+"-wal"),ok=False)
 (ev/X).unlink();(ev/X).symlink_to(af);call("verify",ok=False);(ev/X).unlink();(ev/X).write_bytes(evidence)
 fake=d/"fifo";os.mkfifo(fake);call("verify",ok=False,overrides={"--artifact":fake})
 mf.write_text('{"run_id":"evil",'+mf.read_text()[1:]);call("verify",ok=False);mf.write_bytes(_canonical(m))
 vf.write_text("\u00a0"+vk.hex()+"\u00a0");call("verify",ok=False);vf.write_text(vk.hex())
 af.write_bytes(b"changed");call("verify",ok=False);af.write_bytes(ART)
 (ev/X).write_bytes(b"changed");call("verify",ok=False);(ev/X).write_bytes(evidence);call("verify")
print(counts);(here.parents[1]/"certificate-cli-parity-results.json").write_text(json.dumps({"scope":"Linux native file CLI exact successful cert bytes and rejection of overwrite, aliases, symlink, FIFO, duplicate JSON, evidence tamper","counts":counts,"all_passed":True},indent=2))
