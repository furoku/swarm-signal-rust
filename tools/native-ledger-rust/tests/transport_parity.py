"""Run real loopback authenticated connections from the original Python client."""
import base64,copy,json,pathlib,sys,subprocess,os,tempfile,socket,time,concurrent.futures
here=pathlib.Path(__file__).resolve();roots=[pathlib.Path(os.environ["SWARM_REFERENCE_ROOT"])] if "SWARM_REFERENCE_ROOT" in os.environ else [a/s for a in here.parents for s in ("candidate/skills/swarm-signal/scripts","skills/swarm-signal/scripts")]
root=next(p for p in roots if (p/"transport_gate.py").is_file());sys.path.insert(0,str(root))
from auth_gate import _canonical
from test_auth_gate import fixture,ART,KEYS,X
from transport_gate import Client,Server,_recv,_frame,_mac
from hashlib import sha256
binary=here.parents[1]/"target/release/swarm-native-ledger-research";counts={}
def check(label,ok,detail=None):
 if not ok:raise AssertionError((label,detail))
 counts[label]=counts.get(label,0)+1
def b64(x):return base64.b64encode(x).decode()
m,env=fixture();mh=sha256(_canonical(m)).hexdigest()
with tempfile.TemporaryDirectory() as d:
 d=pathlib.Path(d);mfile=d/"manifest";kfile=d/"keys";mfile.write_bytes(_canonical(m));kfile.write_bytes(_canonical({a:b64(k) for a,k in KEYS.items()}))
 p=subprocess.Popen([str(binary),"serve",str(d/"native.db"),str(mfile),str(kfile)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
 try:
  cfg=json.loads(p.stdout.readline());check("ready",cfg["status"]=="READY" and cfg["host"]=="127.0.0.1");addr=(cfg["host"],cfg["port"])
  clients={a:Client(addr,m,a,k) for a,k in KEYS.items()}
  py=Server(d/"py.db",m,KEYS);paddr=py.start();refs={a:Client(paddr,m,a,k) for a,k in KEYS.items()}
  try:
   for e in [env[4],*env[:4],env[3],*env[4:]]:
    a=e["event"]["actor"];x=clients[a].append(e);y=refs[a].append(e);check("append",x==y and x["status"]!="REJECTED",(x,y))
   for a in clients:
    for cur in range(9):
     x=clients[a].events(cur,3);y=refs[a].events(cur,3);check("page",x==y,(x,y))
    c=None
    while True:
     x=clients[a].feed(c,2);y=refs[a].feed(c,2);check("feed",x==y,(x,y))
     if not x["events"]:break
     c=x["cursor"]
   a="A";x=Client(addr,m,a,b"x"*32).events();check("wrong_key",x["status"]=="REJECTED")
   check("foreign_append",clients[a].append(env[1])["status"]=="REJECTED")
   cursor=clients["A"].feed(None,1)["cursor"];check("foreign_cursor",clients["B"].feed(cursor,1)["status"]=="REJECTED")
   check("bad_anchor",clients["A"].feed(cursor[:-64]+"f"*64,1)["status"]=="REJECTED")
   # Captured request on a different connection must not authorize.
   with socket.create_connection(addr,timeout=2) as s:
    ch=_recv(s,2)["challenge"];req={"op":"events","cursor":0,"limit":1};msg={"actor":"A","challenge":ch,"request":req,"mac":_mac(KEYS["A"],mh,"A",ch,"request",req)}
    s.sendall(_frame(msg));check("valid_wire",_recv(s,2)["response"]["status"]=="OK")
   with socket.create_connection(addr,timeout=2) as s:
    _recv(s,2);s.sendall(_frame(msg));check("replay",s.recv(64)==b"")
   # Unknown requests with a valid HMAC are signed rejects.
   with socket.create_connection(addr,timeout=2) as s:
    ch=_recv(s,2)["challenge"];req={"op":"unknown"};s.sendall(_frame({"actor":"A","challenge":ch,"request":req,"mac":_mac(KEYS["A"],mh,"A",ch,"request",req)}));check("signed_reject",_recv(s,2)["response"]["status"]=="REJECTED")
   with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
    futures=[pool.submit(clients["V"].events,0,8) for _ in range(12)]
    for f in futures:check("concurrent",f.result()["status"]=="OK")
  finally:py.stop()
 finally:
  p.stdin.write("stop\n");p.stdin.flush();p.wait(timeout=5);check("shutdown",p.returncode==0,p.stderr.read())
print(counts);(here.parents[1]/"transport-parity-results.json").write_text(json.dumps({"scope":"native loopback server with original Python client, Python server oracle, synthetic signed events; no remote trust or actual model agents","counts":counts,"all_passed":True},indent=2))
