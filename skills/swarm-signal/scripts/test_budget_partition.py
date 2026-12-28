import copy,unittest
from test_real_trial_plan import demo as plan_demo
from test_usage_receipts import demo as receipt_demo,expected,receipt
import real_trial_plan as plan
from budget_partition import audit

def fixture(kind='synthetic',axis='fixed_total'):
 p=plan_demo()
 if kind=='synthetic':
  p['kind']='synthetic';p['capacity'].update(verified_real_max=None,evidence_sha256=None)
  for a in ('fixed_total','per_lane'):p['budgets'][a]['resource']='evaluations'
 row=next(x for x in plan.trial_matrix(p) if x['axis']==axis and x['mode']=='shared' and x['lanes']==4)
 u=receipt_demo();u.update(kind=kind,plan_sha256=plan.plan_digest(p))
 u['expected']+=[expected(4,'coordination'),expected(5,'coordination')]
 u['observations']+=[receipt(4,cost=0),receipt(5,inp=None,cached=10,out=20,total=None,cost=None)]
 for o in u['observations']:
  o['plan_sha256']=u['plan_sha256']
  if kind=='real':o['measurement_kind']='provider_receipt' # dummy claim for contract test only
 for a in u['expected']:a['lane']='worker-0'
 caps=dict(exploration=200,verification=200,synthesis=200,retry=100,coordination_other=200)
 roles=dict(a1='exploration',a2='verification',a3='retry',a4='synthesis',a5='coordination_other')
 d=dict(version=1,plan_sha256=u['plan_sha256'],trial_id=row['trial_id'],run_sha256=u['run_sha256'],role_caps=caps,attempt_roles=roles)
 return p,u,d

class T(unittest.TestCase):
 def test_synthetic_evaluations_not_tokens(self):
  p,u,d=fixture();before=copy.deepcopy((p,u,d));r=audit(p,u,d)
  self.assertEqual((p,u,d),before)
  self.assertEqual(r['plan_resource'],'evaluations')
  self.assertEqual(r['roles']['exploration']['receipt_summary']['tokens']['total_tokens']['actual_total'],120)
  self.assertEqual(r['roles']['retry']['receipt_summary']['tokens']['total_tokens']['actual_total'],120)
  self.assertEqual(r['roles']['retry']['cap_state'],'NOT_COMPARABLE_UNIT')
  self.assertIsNone(r['roles']['coordination_other']['receipt_summary']['tokens']['total_tokens']['actual_total'])
  self.assertIsNone(r['overall_receipt_summary']['cost']['actual_totals_by_currency'])
  self.assertFalse(r['spend_verified'])
  self.assertEqual(sum(x['declared_attempt_count'] for x in r['roles'].values()),5)
 def test_dummy_real_contract_overrun_unknown_and_separate_per_lane(self):
  for axis in ('fixed_total','per_lane'):
   p,u,d=fixture('real',axis);r=audit(p,u,d)
   self.assertEqual(r['roles']['retry']['cap_state'],'DECLARED_LOWER_BOUND_EXCEEDS_CAP')
   self.assertEqual(r['roles']['coordination_other']['cap_state'],'UNKNOWN')
   self.assertEqual(r['roles']['exploration']['cap_state'],'DECLARED_WITHIN_CAP_UNVERIFIED')
   self.assertFalse(r['per_lane_compliance_verified'])
 def test_relabel_missing_foreign_binding_and_overalloc(self):
  p,u,d=fixture()
  for k,v in [('plan_sha256','f'*64),('run_sha256','f'*64),('trial_id','f'*64)]:
   x=copy.deepcopy(d);x[k]=v
   with self.assertRaises(ValueError):audit(p,u,x)
  for key,value in [('a1','synthesis'),('a3','exploration'),('a4','verification')]:
   x=copy.deepcopy(d);x['attempt_roles'][key]=value
   with self.assertRaises(ValueError):audit(p,u,x)
  x=copy.deepcopy(d);del x['attempt_roles']['a5']
  with self.assertRaises(ValueError):audit(p,u,x)
  x=copy.deepcopy(d);x['role_caps']['retry']=999999
  with self.assertRaises(ValueError):audit(p,u,x)
  p,u,d=fixture(axis='fixed_time')
  with self.assertRaises(ValueError):audit(p,u,d)
 def test_empty_role_and_pending_unknown(self):
  p,u,d=fixture('real');d['attempt_roles']['a4']='coordination_other'
  u['observations'][2]={'attempt_id':'a3','plan_sha256':u['plan_sha256'],'run_sha256':u['run_sha256'],'state':'pending'}
  r=audit(p,u,d)
  self.assertEqual(r['roles']['synthesis']['cap_state'],'NO_DECLARED_ATTEMPTS')
  self.assertIsNone(r['roles']['synthesis']['receipt_summary'])
  self.assertEqual(r['roles']['retry']['cap_state'],'UNKNOWN')
  self.assertIsNone(r['roles']['retry']['receipt_summary']['tokens']['total_tokens']['actual_total'])
if __name__=='__main__':unittest.main(verbosity=2)
