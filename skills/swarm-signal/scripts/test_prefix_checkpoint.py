import hashlib,tempfile,unittest,sqlite3
from pathlib import Path
from contextlib import closing
from unittest.mock import patch
import journal_gate as jg
from auth_gate import sign_envelope,envelope_digest
from transport_gate import _advance_feed_anchor
from test_cached_page import large_fixture,M,KEYS,ART
ZERO="0"*64
class Tests(unittest.TestCase):
 def test_checkpoint_sequential_and_backward(self):
  ev=large_fixture(100);expected=[e for e in ev if e["event"]["id"]!="hB"]
  with tempfile.TemporaryDirectory() as d,closing(jg.Journal(Path(d)/"j",M,KEYS)) as j:
   for e in ev:self.assertEqual(j.append(e)["status"],"ACCEPTED")
   self.assertEqual(j.audit(ART)["status"],"PASS")
   j.feed("A",0,1,ZERO);count=0;original=jg._feed_prefix_bytes
   def instrument(bodies,*a,**kw):
    nonlocal count
    def rows():
     nonlocal count
     for body in bodies:count+=1;yield body
    return original(rows(),*a,**kw)
   anchor=ZERO
   with patch.object(jg,"_feed_prefix_bytes",instrument):
    for i in range(len(expected)):
     self.assertEqual(j.feed("A",i,1,anchor)[1],[expected[i]])
     anchor=_advance_feed_anchor(anchor,[expected[i]])
    self.assertEqual(j.feed("A",len(expected),1,anchor)[1],[])
   self.assertEqual(count,len(expected))
   back=5;prior=_advance_feed_anchor(ZERO,expected[:back]);self.assertEqual(j.feed("A",back,2,prior)[1],expected[back:back+2])
   self.assertEqual(j.feed("A",back,2,prior)[1],expected[back:back+2])
   with self.assertRaises(ValueError):j.feed("A",back,1,"1"*64)
   self.assertEqual(j.feed("A",back,1,prior)[1],expected[back:back+1])
 def test_external_append_and_tamper_invalidate(self):
  ev=large_fixture(100);prefix=ev[:20];expected=[e for e in prefix if e["event"]["id"]!="hB"]
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/"j"
   with closing(jg.Journal(p,M,KEYS)) as j,closing(jg.Journal(p,M,KEYS)) as w:
    for e in prefix:w.append(e)
    anchor=_advance_feed_anchor(ZERO,expected);self.assertEqual(j.feed("A",len(expected),1,anchor)[1],[])
    w.append(ev[20]);self.assertEqual(j.feed("A",len(expected),1,anchor)[1],[ev[20]])
    with sqlite3.connect(p) as db:db.execute("UPDATE records SET body=replace(body,'approach A','tampered') WHERE eid='hA'")
    with self.assertRaises(ValueError):j.feed("A",len(expected),1,anchor)
 def test_bounded_actor_checkpoints(self):
  workers=[f"w{i}" for i in range(20)];m={"run_id":"bound","workers":workers,"verifiers":["V"],"criteria":["q"],"candidate_worker":"w0"};keys={a:hashlib.sha256(a.encode()).digest() for a in workers+["V"]}
  with tempfile.TemporaryDirectory() as d,closing(jg.Journal(Path(d)/"j",m,keys)) as j:
   es={}
   for a in workers:
    e=sign_envelope(m,{"run_id":"bound","id":"h"+a,"actor":a,"kind":"hypothesis","text":"independent"},1,ZERO,keys[a]);es[a]=e;j.append(e)
   for a,e in es.items():self.assertEqual(j.feed(a,1,1,_advance_feed_anchor(ZERO,[e]))[1],[])
   self.assertLessEqual(len(j._prefix_cache[2]),jg._PREFIX_CHECKPOINT_LIMIT)
   self.assertEqual(j.feed("w0",1,1,_advance_feed_anchor(ZERO,[es["w0"]]))[1],[])
if __name__=="__main__":unittest.main()
