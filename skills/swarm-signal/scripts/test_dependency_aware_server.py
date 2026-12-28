import tempfile,threading,unittest
from pathlib import Path
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from auth_gate import sign_envelope,envelope_digest
from journal_gate import Journal
from transport_gate import Client
from test_journal_gate import fixture,M,KEYS,ART
from dependency_aware_server import DependencyAwareServer,inspect_prefix
def clients(server):
    addr=server.start();return {a:Client(addr,M,a,KEYS[a]) for a in KEYS}
class Tests(unittest.TestCase):
 def test_delayed_cross_actor_restart_concurrent_retry(self):
  e=fixture()
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/"j.db";s=DependencyAwareServer(p,M,KEYS);c=clients(s)
   try:
    self.assertEqual([c[x["event"]["actor"]].append(x)["status"] for x in e[:4]],["ACCEPTED"]*4)
    before=c["A"].feed()
    self.assertEqual(c["V"].append(e[5])["status"],"REJECTED")
    self.assertEqual(c["A"].feed(before["cursor"])["events"],[])
    with closing(Journal(p,M,KEYS)) as j:self.assertEqual(j.events(),e[:4])
   finally:s.stop()
   s=DependencyAwareServer(p,M,KEYS);c=clients(s)
   try:
    self.assertEqual(c["A"].append(e[4])["status"],"ACCEPTED")
    barrier=threading.Barrier(2)
    def retry(_):
     v=Client(s.start(),M,"V",KEYS["V"]);barrier.wait(timeout=2);return v.append(e[5])["status"]
    with ThreadPoolExecutor(max_workers=2) as pool:self.assertEqual(sorted(pool.map(retry,range(2))),["ACCEPTED","DUPLICATE"])
    self.assertEqual([c[x["event"]["actor"]].append(x)["status"] for x in e[6:]],["ACCEPTED"]*2)
    self.assertEqual(c["A"].feed(before["cursor"])["events"],e[4:])
    with closing(Journal(p,M,KEYS)) as j:self.assertEqual(j.events(),e);self.assertEqual(j.audit(ART)["status"],"PASS")
   finally:s.stop()
 def test_wrong_artifact_wrong_recipient_and_missing_ref(self):
  e=fixture()
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/"j.db";s=DependencyAwareServer(p,M,KEYS);c=clients(s)
   try:
    for x in e[:3]:self.assertEqual(c[x["event"]["actor"]].append(x)["status"],"ACCEPTED")
    wrong=sign_envelope(M,dict(e[3]["event"],id="wrong",actor="B"),3,envelope_digest(e[2]),KEYS["B"])
    self.assertEqual(c["B"].append(wrong)["status"],"REJECTED")
    self.assertEqual(c["A"].append(e[4])["status"],"REJECTED") # missing receipt, not persisted GAP
    self.assertEqual(c["A"].append(e[3])["status"],"ACCEPTED")
    self.assertEqual(c["A"].append(e[4])["status"],"ACCEPTED")
    bad=sign_envelope(M,dict(e[5]["event"],artifact_sha256="1"*64),1,"0"*64,KEYS["V"])
    self.assertEqual(c["V"].append(bad)["status"],"REJECTED")
    self.assertEqual(c["V"].append(e[5])["status"],"ACCEPTED")
   finally:s.stop()
 def test_tainted_legacy_not_repaired(self):
  e=fixture()
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/"j.db"
   with closing(Journal(p,M,KEYS)) as j:
    for x in e[:4]+[e[5]]:self.assertEqual(j.append(x)["status"],"ACCEPTED")
    self.assertEqual(inspect_prefix(M,j.events())["status"],"TAINTED")
   s=DependencyAwareServer(p,M,KEYS);c=clients(s)
   try:
    self.assertEqual(c["A"].append(e[4])["status"],"REJECTED")
    self.assertEqual(c["A"].feed()["status"],"REJECTED")
   finally:s.stop()
   with closing(Journal(p,M,KEYS)) as j:self.assertEqual(j.events(),e[:4]+[e[5]]);self.assertEqual(j.audit(ART)["status"],"BLOCKED")
 def test_same_actor_gap_with_known_dependency(self):
  e=fixture()
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/"j.db";s=DependencyAwareServer(p,M,KEYS);c=clients(s)
   try:
    for x in e[:3]:self.assertEqual(c[x["event"]["actor"]].append(x)["status"],"ACCEPTED")
    o2=sign_envelope(M,dict(e[2]["event"],id="offer2",fact="fact2"),3,envelope_digest(e[2]),KEYS["B"])
    r2=sign_envelope(M,dict(e[3]["event"],id="receipt2",offer="offer2"),3,envelope_digest(e[3]),KEYS["A"])
    self.assertEqual(c["B"].append(o2)["status"],"ACCEPTED")
    self.assertEqual(c["A"].append(r2)["status"],"GAP")
    self.assertEqual(c["A"].append(e[3])["status"],"ACCEPTED")
    self.assertEqual(c["A"].append(r2)["status"],"ACCEPTED")
    self.assertEqual(c["A"].append(r2)["status"],"DUPLICATE")
   finally:s.stop()
if __name__=="__main__":unittest.main()
