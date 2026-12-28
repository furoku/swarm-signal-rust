"""Same Python clients to Python vs Rust server; actual loopback, synthetic actors."""
import base64,json,pathlib,sys,subprocess,tempfile,time,statistics,sqlite3,os
from journal_bench import fixture
here=pathlib.Path(__file__).resolve()
roots=[pathlib.Path(os.environ["SWARM_REFERENCE_ROOT"])] if "SWARM_REFERENCE_ROOT" in os.environ else [a/s for a in here.parents for s in ("candidate/skills/swarm-signal/scripts","skills/swarm-signal/scripts")]
root=next(p for p in roots if (p/"transport_gate.py").is_file());sys.path.insert(0,str(root))
from transport_gate import Server,Client
from auth_gate import _canonical
binary=here.parents[1]/"target/release/swarm-native-ledger-research"
def execute(kind,d,ops):
 m=ops[0]["manifest"];keys={a:base64.b64decode(v) for a,v in ops[0]["keys"].items()};db=d/(kind+".db")
 if kind=="py":
  server=Server(db,m,keys)
  with sqlite3.connect(db) as setup:setup.execute("PRAGMA journal_mode=WAL");setup.execute("PRAGMA synchronous=FULL")
  address=server.start();p=None
 else:
  mf=d/"manifest";kf=d/"keys";mf.write_bytes(_canonical(m));kf.write_bytes(_canonical(ops[0]["keys"]))
  p=subprocess.Popen([str(binary),"serve",str(db),str(mf),str(kf)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True);r=json.loads(p.stdout.readline());address=("127.0.0.1",r["port"])
 clients={a:Client(address,m,a,k,timeout=2) for a,k in keys.items()};results=[];start=time.monotonic_ns()
 try:
  mid=None;seq={}
  for q in ops[1:]:
   op=q["op"]
   if op=="journal_append":r=clients[q["envelope"]["event"]["actor"]].append(q["envelope"])
   elif op=="journal_feed":
    if mid is None:mid=time.monotonic_ns()
    actor=q["actor"];cursor=seq.get(actor);r=clients[actor].feed(cursor,q["limit"]);seq[actor]=r.get("cursor")
   elif op=="journal_page":
    actor=m["verifiers"][0];r=clients[actor].events(q["cursor"],q["limit"])
   else:continue
   assert r["status"]!="REJECTED",(kind,q,r);results.append(r)
  end=time.monotonic_ns();assert mid
  rss=None
  if p:rss=int(next(x for x in pathlib.Path(f"/proc/{p.pid}/status").read_text().splitlines() if x.startswith("VmHWM:")).split()[1])*1024
 finally:
  if p:p.stdin.write("stop\n");p.stdin.flush();p.wait(timeout=5);assert p.returncode==0
  else:server.stop()
 with sqlite3.connect(db) as c:rows=c.execute("SELECT * FROM records ORDER BY eid").fetchall()
 return {"result":results,"rows":rows,"write_ns":mid-start,"read_ns":end-mid,"total_ns":end-start,"rss":rss}
rows=[]
for n in (4,20,100):
 ops,_=fixture(n);samples=[]
 for i in range(3):
  with tempfile.TemporaryDirectory() as d:
   d=pathlib.Path(d);r={}
   for k in ("py","rust") if i%2==0 else ("rust","py"):r[k]=execute(k,d,ops)
   assert r["py"]["result"]==r["rust"]["result"],"wire result mismatch"
   assert r["py"]["rows"]==r["rust"]["rows"],"durable row mismatch"
   samples.append({k:{f:v[f] for f in ("write_ns","read_ns","total_ns","rss")} for k,v in r.items()})
 med=lambda k,f:statistics.median(s[k][f] for s in samples)
 row={"n":n,"operations":len(r["py"]["result"]),"py_ms":med("py","total_ns")/1e6,"rust_ms":med("rust","total_ns")/1e6,"total_speedup":med("py","total_ns")/med("rust","total_ns"),"write_speedup":med("py","write_ns")/med("rust","write_ns"),"read_speedup":med("py","read_ns")/med("rust","read_ns"),"samples":samples};rows.append(row);print({k:v for k,v in row.items() if k!="samples"},flush=True)
(here.parents[1]/"transport-bench-results.json").write_text(json.dumps({"scope":"same original Python clients, actual localhost sockets, Python vs Rust servers; sequential synthetic actors; three alternating runs; exact wire and durable rows; both SQLite WAL FULL; not a real agent benchmark","results":rows},indent=2))
