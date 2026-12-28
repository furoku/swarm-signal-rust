import unittest
from unittest.mock import patch
from tests import setup,report
from priority_delivery import plan
class Experimental(unittest.TestCase):
 def fixture(self):
  src=setup(4); dest={a:setup(4,lane=a) for a in src.workers};rows=[]
  for idx,(arr,dl) in enumerate([(0,0),(1,1),(2,2)]):
   r,d=report(method='m'+str(idx),obs='FAIL: '+str(idx),warning=True)
   m=src.report('L0',r,d);w=src.witness('V',m,d)
   rows.extend((lane,wire,arr,dl) for lane,wire in src.accept(m,d,w,d))
  return dest,rows
 def test_correctness(self):
  dest,rows=self.fixture()
  old=plan(rows,dest,capacity=1)
  new=plan(rows,dest,capacity=1,strategy='warning_deadline_fast')
  self.assertEqual(len(new['scheduled']),len(rows))
  self.assertGreater(sum(x['deadline_met_planned'] and x['warning'] for x in new['scheduled']),sum(x['deadline_met_planned'] and x['warning'] for x in old['scheduled']))
  self.assertFalse(new['delivery_verified']);self.assertFalse(new['route_coverage_verified']);self.assertFalse(new['automatic_stop_allowed'])
  self.assertEqual(new['total_wire_bytes'],old['total_wire_bytes'])
  self.assertEqual(old,plan(rows,dest,capacity=1,strategy='legacy'))
 def test_horizon(self):
  d,r=self.fixture();a=plan(r,d,capacity=1,horizon=2,strategy='warning_deadline_fast');self.assertEqual(len(a['scheduled']),3);self.assertEqual(len(a['pending'])+3,len(r));self.assertTrue(all(x['receipt_state']=='UNKNOWN' for x in a['scheduled']+a['pending']))
 def test_untrusted_candidate_no_silent_drop(self):
  d,r=self.fixture()
  with patch('warning_deadline_fast.schedule',return_value=[]):
   with self.assertRaises(ValueError):plan(r,d,capacity=1,strategy='warning_deadline_fast')
 def test_wire_failure_before_candidate(self):
  d,r=self.fixture();lane,wire,a,b=r[0]
  with patch('warning_deadline_fast.schedule') as sched:
   with self.assertRaises(ValueError):plan([(lane,wire[:-1],a,b)],d,capacity=1,strategy='warning_deadline_fast')
   sched.assert_not_called()
 def test_duplicate(self):
  d,r=self.fixture();a=plan(r+[r[0]],d,capacity=1,strategy='warning_deadline_fast');self.assertEqual(a['exact_duplicates'],1);self.assertEqual(len(a['scheduled']),len(r))
 def test_warning_fast_preserves_warning_priority(self):
  from warning_deadline_fast import schedule
  rows=[dict(wire_sha256='expired',arrival=0,deadline=0,warning=True),dict(wire_sha256='a',arrival=0,deadline=0,warning=True),dict(wire_sha256='fresh',arrival=1,deadline=1,warning=True),dict(wire_sha256='ordinary',arrival=0,deadline=2,warning=False)]
  r=schedule(rows,1)
  self.assertEqual(r,[('a',0),('fresh',1),('expired',2),('ordinary',3)])
  d,rr=self.fixture();x=plan(rr,d,capacity=1,strategy='warning_deadline_fast')
  self.assertEqual(sum(s['deadline_met_planned'] for s in x['scheduled']),3)
  self.assertFalse(x['delivery_verified']);self.assertFalse(x['automatic_stop_allowed'])
if __name__=='__main__':unittest.main()
