import unittest,hashlib
from reexploration_budget import audit

def h(x):return hashlib.sha256(x.encode()).hexdigest()
def attempt(i,lane,budget,used,state='TERMINAL',retry=None,kind='INITIAL',outcome='FAILURE',from_floor=0):
 return dict(id=i,lane=lane,reserved=budget,used=used,state=state,retry_of=retry,method_sha256=h(i),model_sha256=h('m1'),reason=kind,outcome=outcome,receipt_sha256=None if used is None else h('receipt'+i),floor_units=from_floor)
def fixture():
 p=dict(version=1,total=1000,resource='evaluations',allowed_models=[h('m1'),h('m2')],floors={'rare':200,'common':0})
 rows=[attempt('a','common',400,400),attempt('b','common',300,None,'PENDING',outcome='UNKNOWN')]
 return p,rows
class Tests(unittest.TestCase):
 def test_floor_protected_and_unknown_cancel(self):
  p,r=fixture();self.assertEqual(audit(p,r)['discretionary_remaining'],100);r[1]['state']='CANCELLED_UNKNOWN';self.assertEqual(audit(p,r)['discretionary_remaining'],100)
 def test_terminal_settlement_and_floor_conversion(self):
  p,r=fixture();r[1].update(state='TERMINAL',used=120,receipt_sha256=h('rB'),outcome='FAILURE');self.assertEqual(audit(p,r)['discretionary_remaining'],280);r.append(attempt('c','rare',80,None,'PENDING',outcome='UNKNOWN',from_floor=80));self.assertEqual(audit(p,r)['discretionary_remaining'],280)
 def test_retry_charge_and_reason(self):
  p,r=fixture();r.append(attempt('c','common',200,None,'PENDING','a','SWITCH_METHOD',outcome='UNKNOWN'));self.assertEqual(audit(p,r)['status'],'HOLD_BUDGET');r[-1]['reason']='LOW_SCORE';self.assertRaises(ValueError,audit,p,r)
 def test_duplicate_receipt_and_parent(self):
  p,r=fixture();r.append(attempt('c','rare',20,10));r[2]['receipt_sha256']=r[0]['receipt_sha256'];self.assertRaises(ValueError,audit,p,r);r.pop();r.append(attempt('c','rare',20,None,'PENDING','a','SWITCH_METHOD',outcome='UNKNOWN'));self.assertRaises(ValueError,audit,p,r)
 def test_exact_duplicate_and_conflict(self):
  p,r=fixture();self.assertEqual(audit(p,r+[r[0]])['duplicate_attempts'],1);self.assertRaises(ValueError,audit,p,r+[dict(r[0],used=1)])
 def test_overrun_not_hidden(self):
  p,r=fixture();r[0]['used']=450;self.assertEqual(audit(p,r)['status'],'HOLD_OVERRUN');self.assertFalse(audit(p,r)['actual_spend_verified'])
 def test_floor_reservation_over_pool_even_if_settled_small(self):
  p,r=fixture();r.append(attempt('c','rare',300,1,from_floor=300));self.assertRaises(ValueError,audit,p,r)
if __name__=='__main__':unittest.main()
