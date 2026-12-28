"""Compare pure and signature-authenticated completion results against Python."""
import base64,copy,json,pathlib,sys,subprocess,os
here=pathlib.Path(__file__).resolve()
roots=[pathlib.Path(os.environ["SWARM_REFERENCE_ROOT"])] if "SWARM_REFERENCE_ROOT" in os.environ else [a/s for a in here.parents for s in ("candidate/skills/swarm-signal/scripts","skills/swarm-signal/scripts")]
root=next(p for p in roots if (p/"test_auth_gate.py").is_file());sys.path.insert(0,str(root))
from test_auth_gate import fixture,ART,KEYS,X
from auth_gate import audit_authenticated
from completion_gate import audit_completion
from parity import request
binary=here.parents[1]/"target/release/swarm-native-ledger-research"
p=subprocess.Popen([str(binary),":memory:"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
counts={}
def test(label,condition,detail=""):
 if not condition:raise AssertionError((label,detail))
 counts[label]=counts.get(label,0)+1
def b64(x):return base64.b64encode(x).decode()
def pure(m,es,art=ART):
 py=audit_completion(m,es,art);r=request(p,{"op":"completion_audit","manifest":m,"events":es,"artifact":b64(art)})
 test("pure_exact",r["ok"] and r["result"]==py,(py,r))
def auth(m,es,art=ART,keys=KEYS):
 py=audit_authenticated(m,es,art,keys);r=request(p,{"op":"auth_audit","manifest":m,"envelopes":es,"artifact":b64(art),"keys":{k:b64(v) for k,v in keys.items()}})
 test("auth_decision",r["ok"] and r["result"]["status"]==py["status"],(py,r))
 if py["status"]=="PASS":test("auth_exact_success",r["result"]==py)
m,env=fixture();events=[e["event"] for e in env]
pure(m,events);auth(m,env)
for i in range(len(events)):
 for transform in ("remove","duplicate","wrongrun","forged_actor","unknown_kind","extra","missing","bad_id"):
  a=copy.deepcopy(events)
  if transform=="remove":a.pop(i)
  elif transform=="duplicate":a.insert(i,a[i])
  elif transform=="missing":a[i].pop("id")
  else:
   k,v={"wrongrun":("run_id","other"),"forged_actor":("actor","Z"),"unknown_kind":("kind","invalid"),"extra":("extra",True),"bad_id":("id","")}[transform];a[i][k]=v
  pure(m,a)
 for transform in ("remove","duplicate","tamper"):
  a=copy.deepcopy(env)
  if transform=="remove":a.pop(i)
  elif transform=="duplicate":a.insert(i,a[i])
  else:a[i]["mac"]=X
  auth(m,a)
for i,k,vals in [(2,"recipients",[[],["B"],["A","A"],["Z"],True]),(2,"fact",["",True]),(3,"offer",["none",True]),(4,"receipt",["none",True]),(4,"outcome",["unknown",False]),(4,"artifact_sha256",[X,"bad"]),(4,"reason",[""]), (5,"passed",[False,1,"true"]),(5,"artifact_sha256",[X]),(6,"artifact_sha256",[X]),(7,"candidate",["none"]), (7,"checks",[{},{"q":1},{"q":True,"other":True}])]:
 for v in vals:
  a=copy.deepcopy(events);a[i][k]=v;pure(m,a)
for bad in ({},None,{**m,"workers":["A"]},{**m,"verifiers":["A"]},{**m,"criteria":["q","q"]},{**m,"candidate_worker":"Z"}):pure(bad,events);auth(bad,env)
for bad in (b"",b"changed",b"x"*(1024*1024+1)):pure(m,events,bad);auth(m,env,bad)
pure(m,[]);pure(m,list(reversed(events)))
for text in ("\u001c","\u001d","\u001e","\u001f","\u0085","\u2000","\u001c valid"):
 a=copy.deepcopy(events);a[0]["text"]=text;pure(m,a)
auth(m,env,keys={**KEYS,"A":KEYS["V"]})
p.stdin.close();p.wait(timeout=5);test("exit",p.returncode==0)
print(counts);(here.parents[1]/"completion-parity-results.json").write_text(json.dumps({"scope":"pure completion audit exact results + authenticated completion decision and exact pass","counts":counts,"all_passed":True},indent=2))
