"""Python reference command process for identical native journal workload."""
import base64,json,os,pathlib,sys
here=pathlib.Path(__file__).resolve();roots=[pathlib.Path(os.environ["SWARM_REFERENCE_ROOT"])] if "SWARM_REFERENCE_ROOT" in os.environ else [a/s for a in here.parents for s in ("candidate/skills/swarm-signal/scripts","skills/swarm-signal/scripts")];root=next(p for p in roots if (p/"journal_gate.py").is_file());sys.path.insert(0,str(root))
from journal_gate import Journal
from certificate_gate import issue_certificate,verify_certificate
def decode(x):return base64.b64decode(x,validate=True)
j=None
for line in sys.stdin:
 try:
  q=json.loads(line);op=q["op"]
  if op=="journal_open":
   j=Journal(sys.argv[1],q["manifest"],{a:decode(x) for a,x in q["keys"].items()});j.db.execute("PRAGMA journal_mode=WAL");j.db.execute("PRAGMA synchronous=FULL");v={"opened":True}
  elif op=="journal_close":j.close();j=None;v={"closed":True}
  elif op=="journal_append":v=j.append(q["envelope"])
  elif op=="journal_events":v=j.events()
  elif op=="journal_page":v=j.page(q["cursor"],q["limit"])
  elif op=="journal_feed":v=j.feed(q["actor"],q["cursor"],q["limit"],q.get("anchor"))
  elif op=="journal_audit":v=j.audit(decode(q["artifact"]))
  elif op=="journal_cert_issue":v=issue_certificate(j,decode(q["artifact"]),{k:decode(x) for k,x in q["evidence"].items()},decode(q["verifier_key"]))
  else:raise ValueError("unknown op")
  r={"ok":True,"result":v}
 except Exception:r={"ok":False,"error":"invalid"}
 print(json.dumps(r,sort_keys=True,separators=(",",":"),ensure_ascii=False),flush=True)
