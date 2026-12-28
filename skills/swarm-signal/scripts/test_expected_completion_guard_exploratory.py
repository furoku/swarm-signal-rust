"""Regression for independently observed same-warning conflicting ordinary evidence."""
import unittest
import warning_reconciliation as w
from warning_requirement_summary import label_digest,summarize
from certificate_gate import verify_certificate
from test_expected_completion_guard import create,plan,observe,ART,X,Y,OTHER,VK,OBS_KEYS
from expected_completion_guard import review
class MixedWarningEvidence(unittest.TestCase):
 def test_conflicting_evidence_same_warning_even_ordinary(self):
  j,e,c=create([('w1',['A','B'],X),('w2',['C','D'],X)])
  try:
   q,l=plan(ordinary=('B',))
   next(x for x in q['plan']['expected'] if x['warning_id']=='w1' and x['recipient']=='B')['evidence_sha256']=Y
   q['plan_sha256']=w.digest(q['plan']);l['plan_sha256']=q['plan_sha256'];q['observations']=[];q['blobs'][Y]=OTHER.hex()
   for i,x in enumerate(q['plan']['expected']):
    if x['recipient']!='B':observe(q,i)
   pin=label_digest(l)
   self.assertEqual(verify_certificate(c,j,ART,e,VK,'trial')['status'],'PASS')
   self.assertFalse(summarize(q,OBS_KEYS,expected_plan_sha256=q['plan_sha256'],labels=l,expected_label_sha256=pin)['mandatory_hold'])
   r=review(c,j,ART,e,VK,'trial',q,OBS_KEYS,expected_plan_sha256=q['plan_sha256'],labels=l,expected_label_sha256=pin)
   self.assertEqual(r['status'],'HOLD');self.assertFalse(r['release_certified'])
  finally:j.close()
