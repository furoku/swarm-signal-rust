from test_warning_reconciliation import fixture,add
from warning_requirement_summary import label_digest,summarize
import copy,unittest
class RequirementTests(unittest.TestCase):
 def setUp(self):
  self.q,self.k=fixture();add(self.q,self.k,0,t=100);add(self.q,self.k,1,t=101);add(self.q,self.k,2,t=None,clock=None,tp='UNKNOWN')
  self.labels=dict(version=1,plan_sha256=self.q['plan_sha256'],required_stage='RECEIPT',labels=[dict(warning_id=x['warning_id'],recipient=x['recipient'],mandatory=True) for x in self.q['plan']['expected']])
  self.pin=label_digest(self.labels)
 def run_report(self,labels=None,pin=None):
  return summarize(self.q,self.k,expected_plan_sha256=self.q['plan_sha256'],labels=self.labels if labels is None else labels,expected_label_sha256=self.pin if pin is None else pin)
 def test_expected_status_and_conflict(self):
  r=self.run_report();self.assertEqual(r['strata']['mandatory']['RECEIPT'],dict(MISSING=1,UNKNOWN=1,TIMELY_DECLARED=1,LATE_DECLARED=1,CONFLICT=0));self.assertTrue(r['mandatory_hold']);self.assertEqual(len(r['mandatory_unresolved']),3)
  add(self.q,self.k,0,t=101);r=self.run_report();self.assertEqual(r['strata']['mandatory']['RECEIPT']['CONFLICT'],1);self.assertEqual(len(r['mandatory_unresolved']),4)
 def test_malformed_or_unpinned_labels(self):
  for mutate,repin in [(lambda x:x['labels'].pop(),True),(lambda x:x['labels'].append(x['labels'][0]),False),(lambda x:x['labels'][0].update(mandatory=False),False),(lambda x:x.update(plan_sha256='f'*64),True),(lambda x:x['labels'][0].update(mandatory=1),False),(lambda x:x.update(required_stage='BOTH'),False)]:
   z=copy.deepcopy(self.labels);mutate(z)
   with self.assertRaises(ValueError):self.run_report(z,label_digest(z) if repin else self.pin)
 def test_order_and_stage_bound(self):
  z=copy.deepcopy(self.labels);z['labels'].reverse();self.assertEqual(self.run_report(z),self.run_report())
  self.q,self.k=fixture()
  for i in range(4):add(self.q,self.k,i,t=90)
  r=self.run_report();self.assertFalse(r['mandatory_hold'])
  z=copy.deepcopy(self.labels);z['required_stage']='BOTH';r=self.run_report(z,label_digest(z));self.assertTrue(r['mandatory_hold']);self.assertEqual(len(r['mandatory_unresolved']),4)
  for k in ('actual_delivery_verified','actual_receipt_verified','actual_time_attested','caller_label_authority_verified','comparison_certified','automatic_stop_allowed','automatic_broadcast_allowed'):self.assertFalse(r[k])
