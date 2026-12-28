"""Python oracle for native certificate issue/verify; synthetic keys and evidence."""
import base64,copy,json,pathlib,sys,subprocess,os,tempfile
from hashlib import sha256
here=pathlib.Path(__file__).resolve()
roots=[pathlib.Path(os.environ["SWARM_REFERENCE_ROOT"])] if "SWARM_REFERENCE_ROOT" in os.environ else [a/s for a in here.parents for s in ("candidate/skills/swarm-signal/scripts","skills/swarm-signal/scripts")]
root=next(p for p in roots if (p/"certificate_gate.py").is_file());sys.path.insert(0,str(root))
from auth_gate import sign_envelope,envelope_digest
from journal_gate import Journal
from certificate_gate import issue_certificate,verify_certificate
from test_auth_gate import fixture,ART,KEYS
from parity import request
binary=here.parents[1]/"target/release/swarm-native-ledger-research"
counts={}
def check(label,ok,detail=None):
 if not ok:raise AssertionError((label,detail))
 counts[label]=counts.get(label,0)+1
def b64(x):return base64.b64encode(x).decode()
m,base=fixture();evidence=b"actual synthetic evidence bytes";X=sha256(evidence).hexdigest();EV={X:evidence};vk=sha256(b"certificate key").digest()
envelopes=[];prior={a:(0,"0"*64) for a in KEYS}
for e in base:
 event=copy.deepcopy(e["event"])
 if "evidence_sha256" in event:event["evidence_sha256"]=X
 a=event["actor"];seq,prev=prior[a];s=sign_envelope(m,event,seq+1,prev,KEYS[a]);envelopes.append(s);prior[a]=(seq+1,envelope_digest(s))
with tempfile.TemporaryDirectory() as d:
 db=pathlib.Path(d)/"research.db";j=Journal(db,m,KEYS)
 for e in envelopes:check("write",j.append(e)["status"]=="ACCEPTED")
 p=subprocess.Popen([str(binary),str(db)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
 r=request(p,{"op":"journal_open","manifest":m,"keys":{k:b64(v) for k,v in KEYS.items()}});check("open",r["ok"])
 def issue(art=ART,ev=EV,key=vk):
  try:py=issue_certificate(j,art,ev,key);ok=True
  except ValueError:py=None;ok=False
  r=request(p,{"op":"journal_cert_issue","artifact":b64(art),"evidence":{k:b64(v) for k,v in ev.items()},"verifier_key":b64(key)})
  check("issue",r["ok"]==ok and (not ok or r["result"]==py),(r,py));return py
 def verify(cert,art=ART,ev=EV,key=vk,run="r"):
  py=verify_certificate(cert,j,art,ev,key,run)
  r=request(p,{"op":"journal_cert_verify","certificate":cert,"artifact":b64(art),"evidence":{k:b64(v) for k,v in ev.items()},"verifier_key":b64(key),"expected_run_id":run})
  check("verify_exact",r["ok"] and r["result"]==py,(r,py))
 c=issue();verify(c);check("deterministic",issue()==c)
 for ev in ({},{X:b"changed"},{X:b""},{**EV,"f"*64:b"unreferenced"}):issue(ev=ev);verify(c,ev=ev)
 for key in (KEYS["A"],KEYS["A"]+b"\0",b"wrong"*8,b""):verify(c,key=key)
 for key in (KEYS["A"],KEYS["A"]+b"\0"):issue(key=key)
 for a in (b"",b"wrong"):issue(art=a);verify(c,art=a)
 verify(c,run="wrong")
 for k,v in (("event_count",True),("event_count",8.0),("mac","0"*64),("version","1.4.0"),("run_id",[]),("artifact_sha256","f"*64),("extra","")):verify(dict(c,**{k:v}))
 e=sign_envelope(m,dict(id="late",actor="A",run_id="r",kind="hypothesis",text="late gap"),6,"a"*64,KEYS["A"])
 check("gap",j.append(e)["status"]=="GAP");verify(c);issue()
 p.stdin.close();p.wait(timeout=5);check("exit",p.returncode==0);j.close()
print(counts);(here.parents[1]/"certificate-parity-results.json").write_text(json.dumps({"scope":"memory certificate issue/verify exact; file CLI and transport not certified","counts":counts,"all_passed":True},indent=2))
