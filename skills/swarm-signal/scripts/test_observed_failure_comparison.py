import unittest,hashlib
from observed_failure_comparison import summarize, plan_digest

def h(s):return hashlib.sha256(s.encode()).hexdigest()
def fixture():
 p={'version':1,'run_id':'local','source':'SYNTHETIC','opportunities':[{'id':f'{c}-{i}','cohort':c,'scope_sha256':h('same-scope'),'card_sha256':h('failure')} for c in ('before','after') for i in range(10)]}
 d=plan_digest(p); rows=[]
 for c,n in [('before',10),('after',2)]:
  for i in range(n):
   rows.append(dict(id=f'{c}-{i}',plan_sha256=d,scope_sha256=h('same-scope'),card_sha256=h('failure'),state='TERMINAL',outcome='REPEAT' if c=='before' and i<5 else 'ALTERNATE',evidence_sha256=h(f'evidence-{c}-{i}'),exposure='UNKNOWN',receipt_evidence_sha256=None,duration_ns=500))
 return p,rows
class Test(unittest.TestCase):
 def test_incomplete_not_improvement(self):
  p,r=fixture();a=summarize(p,r);self.assertEqual(a['cohorts']['before']['repeat_fraction_bounds'],[.5,.5]);self.assertEqual(a['cohorts']['after']['repeat_fraction_bounds'],[0,.8]);self.assertEqual(a['after_minus_before_bounds'],[-.5,.3]);self.assertFalse(a['causal_effect_verified'])
 def test_replay_and_conflict(self):
  p,r=fixture();self.assertEqual(summarize(p,r+[r[0]])['duplicate_rows'],1)
  with self.assertRaises(ValueError):summarize(p,r+[dict(r[0],outcome='ALTERNATE')])
 def test_wrong_scope_or_foreign_id(self):
  p,r=fixture()
  for bad in [dict(r[0],scope_sha256=h('wrong')),dict(r[0],id='unplanned'),dict(r[0],plan_sha256=h('wrong'))]:
   with self.assertRaises(ValueError):summarize(p,[bad])
 def test_missing_evidence_and_receipt_are_unknown(self):
  p,r=fixture();r[0].update(evidence_sha256=None);r[1].update(exposure='BEFORE_ACTION',receipt_evidence_sha256=None);a=summarize(p,r);self.assertEqual(a['cohorts']['before']['unknown'],1);self.assertEqual(a['cohorts']['before']['exposure_unknown'],10)
 def test_clock_bounds(self):
  p,r=fixture()
  for bad in [True,-1,10**30]:
   with self.assertRaises(ValueError):summarize(p,[dict(r[0],duration_ns=bad)])
 def test_no_observations(self):
  p,_=fixture();a=summarize(p,[]);self.assertEqual(a['cohorts']['after']['repeat_fraction_bounds'],[0,1]);self.assertFalse(a['comparison_certified']);self.assertFalse(a['automatic_stop_allowed'])
 def test_exposure_is_declared_not_verified(self):
  p,r=fixture();r[0].update(exposure='BEFORE_ACTION',receipt_evidence_sha256=h('receipt'));a=summarize(p,r);self.assertEqual(a['cohorts']['before']['declared_before_action'],1);self.assertFalse(a['receipt_authentication_verified'])
 def test_unmatched_scope_no_delta(self):
  p,r=fixture()
  for item in p['opportunities']:
   if item['cohort']=='after':item['scope_sha256']=h('other-scope')
  d=plan_digest(p)
  for row in r:
   row['plan_sha256']=d
   if row['id'].startswith('after'):row['scope_sha256']=h('other-scope')
  a=summarize(p,r);self.assertIsNone(a['after_minus_before_bounds']);self.assertEqual(a['comparison_scope_status'],'UNMATCHED_SCOPE_COMPOSITION')
 def test_reused_evidence_and_zero_rejected(self):
  p,r=fixture()
  with self.assertRaises(ValueError):summarize(p,[r[0],dict(r[1],evidence_sha256=r[0]['evidence_sha256'])])
  with self.assertRaises(ValueError):summarize(p,[dict(r[0],evidence_sha256='0'*64)])
 def test_duration_exact_decimal(self):
  p,r=fixture()
  for row in r:row['duration_ns']=10**18
  self.assertEqual(summarize(p,r)['cohorts']['before']['declared_duration_ns_sum'],'10000000000000000000')
if __name__=='__main__':unittest.main()
