"""Hold SQLite lock longer than request deadline; no delayed commit; explicit UNKNOWN for transport."""
import base64,json,pathlib,sys,subprocess,tempfile,sqlite3,time,os
here=pathlib.Path(__file__).resolve();roots=[pathlib.Path(os.environ["SWARM_REFERENCE_ROOT"])] if "SWARM_REFERENCE_ROOT" in os.environ else [a/s for a in here.parents for s in ("candidate/skills/swarm-signal/scripts","skills/swarm-signal/scripts")]
root=next(p for p in roots if (p/"transport_gate.py").is_file());sys.path.insert(0,str(root))
from test_auth_gate import fixture,KEYS
from auth_gate import _canonical
from transport_gate import Client
binary=here.parents[1]/"target/release/swarm-native-ledger-research";m,env=fixture()
with tempfile.TemporaryDirectory() as d:
 d=pathlib.Path(d);mf=d/"manifest";kf=d/"keys";af=d/"actor-key";db=d/"db"
 b64=lambda k:base64.b64encode(k).decode()
 mf.write_bytes(_canonical(m));kf.write_bytes(_canonical({a:b64(k) for a,k in KEYS.items()}));af.write_bytes(_canonical(b64(KEYS["A"])))
 p=subprocess.Popen([str(binary),"serve",str(db),str(mf),str(kf)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
 try:
  v=json.loads(p.stdout.readline());addr=("127.0.0.1",v["port"]);c=subprocess.Popen([str(binary),"client",str(mf),str(af),"A",str(addr[1])],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
  lock=sqlite3.connect(db,isolation_level=None);lock.execute("BEGIN IMMEDIATE")
  q={"op":"append","envelope":env[0]};t=time.monotonic();c.stdin.write(json.dumps(q)+"\n");c.stdin.flush();r=json.loads(c.stdout.readline());elapsed=time.monotonic()-t
  assert r["status"] in ("UNKNOWN","REJECTED") and elapsed<2.8,(r,elapsed)
  if elapsed<3:time.sleep(3-elapsed)
  lock.execute("COMMIT");lock.close();time.sleep(.15)
  with sqlite3.connect(db) as con:count=con.execute("SELECT COUNT(*) FROM records").fetchone()[0]
  assert count==0,count
  c.stdin.write(json.dumps(q)+"\n");c.stdin.flush();retry=json.loads(c.stdout.readline());assert retry["status"]=="ACCEPTED",retry
  c.stdin.close();c.wait(timeout=5);assert c.returncode==0
  result={"first_result":r,"elapsed_seconds":elapsed,"late_commit_count":count,"idempotent_retry":retry,"all_passed":True}
  print(result);(here.parents[1]/"transport-lock-results.json").write_text(json.dumps(result,indent=2))
 finally:p.stdin.write("stop\n");p.stdin.flush();p.wait(timeout=5)
