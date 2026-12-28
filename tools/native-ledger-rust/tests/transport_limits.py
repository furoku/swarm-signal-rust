"""Bounded admission, invalid frames and absolute timeout against local research server."""
import base64,json,pathlib,sys,subprocess,tempfile,socket,time
here=pathlib.Path(__file__).resolve()
import os
roots=[pathlib.Path(os.environ["SWARM_REFERENCE_ROOT"])] if "SWARM_REFERENCE_ROOT" in os.environ else [a/s for a in here.parents for s in ("candidate/skills/swarm-signal/scripts","skills/swarm-signal/scripts")]
root=next(p for p in roots if (p/"transport_gate.py").is_file());sys.path.insert(0,str(root))
from transport_gate import Client,_recv
from auth_gate import _canonical
from test_auth_gate import fixture,KEYS
binary=here.parents[1]/"target/release/swarm-native-ledger-research";m,_=fixture()
counts={}
def check(l,ok,x=None):
 if not ok:raise AssertionError((l,x))
 counts[l]=counts.get(l,0)+1
with tempfile.TemporaryDirectory() as d:
 d=pathlib.Path(d);mf=d/"manifest";kf=d/"keys";mf.write_bytes(_canonical(m));kf.write_bytes(_canonical({a:base64.b64encode(k).decode() for a,k in KEYS.items()}))
 p=subprocess.Popen([str(binary),"serve",str(d/"db"),str(mf),str(kf)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
 sockets=[]
 try:
  v=json.loads(p.stdout.readline());addr=("127.0.0.1",v["port"])
  for i in range(8):
   s=socket.create_connection(addr,timeout=1);sockets.append(s);check("admitted",len(_recv(s,1)["challenge"])==64)
  with socket.create_connection(addr,timeout=1) as extra:
   extra.settimeout(1)
   try:closed=extra.recv(2048)==b""
   except ConnectionResetError:closed=True
   check("ninth_rejected",closed)
  for s in sockets:s.close()
  sockets.clear();time.sleep(.15)
  check("recover",Client(addr,m,"A",KEYS["A"]).events()["status"]=="OK")
  with socket.create_connection(addr,timeout=2) as s:
   _recv(s,1);s.sendall(b'{"actor":"A","actor":"B"}\n');s.settimeout(2);check("duplicate_json",s.recv(64)==b"")
  with socket.create_connection(addr,timeout=2) as s:
   _recv(s,1);s.sendall(b"{}\n{}\n");s.settimeout(2);check("multiple_frames",s.recv(64)==b"")
  with socket.create_connection(addr,timeout=2) as s:
   _recv(s,1);t=time.monotonic();s.sendall(b"{")
   time.sleep(1.0);s.sendall(b' "actor"')
   s.settimeout(2);closed=s.recv(64)==b"";elapsed=time.monotonic()-t
   check("absolute_deadline",closed and elapsed<2.8,elapsed)
 finally:
  for s in sockets:s.close()
  p.stdin.write("stop\n");p.stdin.flush();p.wait(timeout=5);check("shutdown",p.returncode==0)
print(counts);(here.parents[1]/"transport-limits-results.json").write_text(json.dumps({"scope":"synthetic localhost admission, bounded frames and absolute deadline","counts":counts,"all_passed":True},indent=2))
