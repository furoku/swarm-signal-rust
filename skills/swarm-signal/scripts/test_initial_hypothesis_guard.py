import hashlib,tempfile,unittest
from pathlib import Path
from contextlib import closing
from auth_gate import sign_envelope,envelope_digest
from journal_gate import Journal
from transport_gate import Client
from initial_hypothesis_probe import fixture
from initial_hypothesis_guard import GuardedServer, inspect_prefix
class Tests(unittest.TestCase):
 def test_live_barrier_and_compatibility(self):
  m,k,h,o=fixture()
  with tempfile.TemporaryDirectory() as d:
   server=GuardedServer(Path(d)/"j.db",m,k)
   try:
    addr=server.start();a=Client(addr,m,"A",k["A"]);b=Client(addr,m,"B",k["B"]);v=Client(addr,m,"V",k["V"])
    self.assertEqual(a.append(h)["status"],"ACCEPTED")
    self.assertEqual(b.events()["status"],"REJECTED")
    self.assertEqual(v.feed()["status"],"REJECTED")
    self.assertEqual(b.feed()["events"],[])
    own=a.feed();self.assertEqual(own["events"],[h])
    self.assertEqual(a.feed(own["cursor"])["events"],[])
    self.assertEqual(b.feed(own["cursor"])["status"],"REJECTED")
    self.assertEqual(a.append(o)["status"],"REJECTED")
    self.assertEqual(a.append(h)["status"],"DUPLICATE")
    second=sign_envelope(m,dict(id="hA2",run_id=m["run_id"],actor="A",kind="hypothesis",text="changed"),2,envelope_digest(h),k["A"])
    self.assertEqual(a.append(second)["status"],"REJECTED")
    hb=sign_envelope(m,dict(id="hB",run_id=m["run_id"],actor="B",kind="hypothesis",text="independent"),1,"0"*64,k["B"])
    self.assertEqual(b.append(hb)["status"],"ACCEPTED")
    self.assertEqual(a.append(o)["status"],"ACCEPTED")
    self.assertEqual(b.events()["events"],[h,hb,o])
    self.assertEqual(b.feed()["events"],[hb,o])
    self.assertEqual(a.feed(own["cursor"])["events"],[o])
    self.assertEqual(a.append(second)["status"],"REJECTED")
   finally:server.stop()
 def test_tainted_existing_prefix_fail_closed(self):
  m,k,h,o=fixture()
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/"j.db"
   with closing(Journal(p,m,k)) as j:
    self.assertEqual(j.append(h)["status"],"ACCEPTED");self.assertEqual(j.append(o)["status"],"ACCEPTED")
    self.assertEqual(inspect_prefix(m,j.events())["status"],"TAINTED")
   server=GuardedServer(p,m,k)
   try:
    addr=server.start();b=Client(addr,m,"B",k["B"]);self.assertEqual(b.feed()["status"],"REJECTED");self.assertEqual(b.events()["status"],"REJECTED")
   finally:server.stop()
if __name__=="__main__":unittest.main()
