"""Check native authenticated journal against Python on synthetic signed events."""
import base64,copy,json,pathlib,sys,subprocess,os,tempfile,sqlite3
here=pathlib.Path(__file__).resolve()
roots=[pathlib.Path(os.environ["SWARM_REFERENCE_ROOT"])] if "SWARM_REFERENCE_ROOT" in os.environ else [a/s for a in here.parents for s in ("candidate/skills/swarm-signal/scripts","skills/swarm-signal/scripts")]
root=next(p for p in roots if (p/"journal_gate.py").is_file());sys.path.insert(0,str(root))
from test_auth_gate import fixture,ART,KEYS,X
from journal_gate import Journal
from parity import request
binary=here.parents[1]/"target/release/swarm-native-ledger-research"
counts={}
def check(label,c,detail=None):
 if not c:raise AssertionError((label,detail))
 counts[label]=counts.get(label,0)+1
def b64(x):return base64.b64encode(x).decode()
m,env=fixture();wirekeys={a:b64(k) for a,k in KEYS.items()}
def start(path):return subprocess.Popen([str(binary),str(path)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
def close(p):p.stdin.close();p.wait(timeout=5);check("exit",p.returncode==0)
def exact(p,op,expected,**kwargs):
 r=request(p,{"op":"journal_"+op,**kwargs});check("operation",r["ok"] and r["result"]==json.loads(json.dumps(expected)),(op,r,expected))
def raw(path):
 with sqlite3.connect(path) as d:
  return [d.execute("SELECT * FROM "+table+" ORDER BY "+order).fetchall() for table,order in (("config","manifest_hash"),("key_proofs","actor"),("records","eid"))]
with tempfile.TemporaryDirectory() as d:
 d=pathlib.Path(d);py=d/"py.db";rs=d/"rs.db";j=Journal(py,m,KEYS);p=start(rs)
 exact(p,"open",{"opened":True},manifest=m,keys=wirekeys)
 # Delayed actor sequence, duplicate, then chronological replay and materialized candidate.
 sequence=[env[4],env[0],env[1],env[2],env[3],env[3],env[4],env[5],env[6],env[7],env[7]]
 invalid=copy.deepcopy(env[0]);invalid["mac"]=X;sequence.insert(2,invalid)
 for e in sequence:exact(p,"append",j.append(e),envelope=e)
 exact(p,"events",j.events())
 for i in range(9):
  exact(p,"page",j.page(i,2),cursor=i,limit=2)
 from journal_gate import _feed_prefix_envelopes
 for actor in ("A","B","V"):
  total,events=j.feed(actor,0,100)
  for i in range(total+1):
   anchor=_feed_prefix_envelopes(events[:i])
   exact(p,"feed",j.feed(actor,i,2,anchor),actor=actor,cursor=i,limit=2,anchor=anchor)
  r=request(p,{"op":"journal_feed","actor":actor,"cursor":1,"limit":2,"anchor":X});check("bad_anchor",not r["ok"])
 exact(p,"audit",j.audit(ART),artifact=b64(ART))
 check("raw_equal",raw(py)==raw(rs))
 exact(p,"close",{"closed":True});close(p);j.close()
 # Cross-language reopen of the other's actual database.
 p=start(py);j=Journal(rs,m,KEYS);exact(p,"open",{"opened":True},manifest=m,keys=wirekeys)
 exact(p,"events",j.events());exact(p,"audit",j.audit(ART),artifact=b64(ART));exact(p,"close",{"closed":True});close(p);j.close()
 # Wrong key, mutated row digest and broken order must fail closed.
 p=start(rs);wrong=dict(wirekeys,A=b64(b"z"*32));r=request(p,{"op":"journal_open","manifest":m,"keys":wrong});check("wrong_key",not r["ok"]);close(p)
 with sqlite3.connect(rs) as db:db.execute("UPDATE records SET digest=? WHERE eid='hA'",(X,));db.commit()
 p=start(rs);exact(p,"open",{"opened":True},manifest=m,keys=wirekeys);r=request(p,{"op":"journal_events"});check("tampered_row",not r["ok"]);r=request(p,{"op":"journal_audit","artifact":b64(ART)});check("tampered_audit",r["ok"] and r["result"]["status"]=="BLOCKED");close(p)
with tempfile.TemporaryDirectory() as d:
 d=pathlib.Path(d);db=d/"concurrent.db";p=start(db);q=start(db)
 for proc in (p,q):exact(proc,"open",{"opened":True},manifest=m,keys=wirekeys)
 exact(p,"append",{"status":"ACCEPTED"},envelope=env[0]);exact(q,"append",{"status":"ACCEPTED"},envelope=env[1])
 exact(q,"append",{"status":"GAP"},envelope=env[4]);r=request(p,{"op":"journal_audit","artifact":b64(ART)});check("pending_audit",r["ok"] and r["result"]["status"]=="BLOCKED")
 for i in (2,3,4,5,6,7):exact(p if i%2 else q,"append",{"status":"ACCEPTED"},envelope=env[i])
 exact(q,"audit",audit_expected:={"status":"PASS","blockers":[],"candidate_sha256":env[-1]["event"]["artifact_sha256"]},artifact=b64(ART))
 os.rename(db,d/"moved.db")
 r=request(q,{"op":"journal_events"});check("path_replacement",not r["ok"])
 close(q);close(p)
with tempfile.TemporaryDirectory() as d:
 db=pathlib.Path(d)/"order.db";j=Journal(db,m,KEYS)
 for e in env:j.append(e)
 j.close()
 with sqlite3.connect(db) as con:
  # Swap two different actor ordinals without updating the authenticated global chain.
  con.execute("UPDATE records SET commit_no=99 WHERE commit_no=1")
  con.execute("UPDATE records SET commit_no=1 WHERE commit_no=2")
  con.execute("UPDATE records SET commit_no=2 WHERE commit_no=99")
 p=start(db);exact(p,"open",{"opened":True},manifest=m,keys=wirekeys)
 r=request(p,{"op":"journal_events"});check("global_order_tamper",not r["ok"])
 close(p)
with tempfile.TemporaryDirectory() as d:
 db=pathlib.Path(d)/"cache.db";j=Journal(db,m,KEYS)
 for e in env:j.append(e)
 p=start(db);exact(p,"open",{"opened":True},manifest=m,keys=wirekeys)
 exact(p,"feed",j.feed("A",0,2),actor="A",cursor=0,limit=2)
 exact(p,"feed",j.feed("A",0,2),actor="A",cursor=0,limit=2)
 with sqlite3.connect(db) as con:con.execute("UPDATE records SET digest=? WHERE eid='hA'",(X,));con.commit()
 check("cache_external_tamper",not request(p,{"op":"journal_feed","actor":"A","cursor":0,"limit":2})["ok"]);close(p);j.close()
with tempfile.TemporaryDirectory() as d:
 db=pathlib.Path(d)/"refresh.db";p=start(db);q=start(db)
 for proc in (p,q):exact(proc,"open",{"opened":True},manifest=m,keys=wirekeys)
 exact(p,"append",{"status":"ACCEPTED"},envelope=env[0]);exact(q,"page",[1,[env[0]]],cursor=0,limit=10)
 exact(p,"append",{"status":"ACCEPTED"},envelope=env[1]);exact(q,"page",[2,env[:2]],cursor=0,limit=10)
 with sqlite3.connect(db) as con:con.execute("CREATE TABLE rogue (x TEXT)");con.commit()
 check("cache_schema_change",not request(q,{"op":"journal_page","cursor":0,"limit":10})["ok"])
 close(p);close(q)
print(counts);(here.parents[1]/"journal-parity-results.json").write_text(json.dumps({"scope":"authenticated durable append, exact SQLite records, interoperability, restart, tamper; page/feed/anchor; no full security certification","counts":counts,"all_passed":True},indent=2))
