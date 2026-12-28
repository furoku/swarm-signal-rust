import hashlib,unittest
from diversity_gate import assess

def h(x):return hashlib.sha256(x.encode()).hexdigest()
def fixture():
 p=dict(version=1,pairs=[f'p{i}' for i in range(20)],protected_lineages=['rare'],quality_loss_tolerance_pp=5,source='SYNTHETIC')
 r=[]
 for i in range(20):
  b=i<10;c=i!=0 and i<14
  r.append(dict(id=f'p{i}',baseline='SUCCESS' if b else 'FAIL',candidate='SUCCESS' if c else 'FAIL',baseline_cost=100,candidate_cost=70,evidence_sha256=h(str(i))))
 return p,r,{'rare':'RETAINED'}
class T(unittest.TestCase):
 def test_numerical_improvement_but_lost_lineage_holds(self):
  p,r,l=fixture();l['rare']='LOST';o=assess(p,r,l);self.assertAlmostEqual(o['success_difference_bounds'][0],.15);self.assertIn('PROTECTED_LINEAGE_LOST',o['holds']);self.assertFalse(o['release_certified'])
 def test_missing_cost_unknown(self):
  p,r,l=fixture();r[-1]['candidate_cost']=None;o=assess(p,r,l);self.assertIsNone(o['cost_savings_fraction']);self.assertFalse(o['release_certified'])
 def test_missing_observation_retained(self):
  p,r,l=fixture();o=assess(p,r[:10],l);self.assertEqual(o['missing_pairs'],10);self.assertIn('MISSING_OUTCOME',o['holds'])
 def test_all_good_declared_not_release(self):
  p,r,l=fixture();a=assess(p,r,l);self.assertTrue(a['quality_point_screen']);self.assertFalse(a['real_v20_gate_verified']);self.assertFalse(a['release_certified']);self.assertIn('REAL_COMPARISON_AND_INDEPENDENT_VERIFICATION_REQUIRED',a['holds'])
 def test_wrong_id_duplicate_evidence(self):
  p,r,l=fixture();r[1]['evidence_sha256']=r[0]['evidence_sha256'];self.assertRaises(ValueError,assess,p,r,l)
  p,r,l=fixture();l['unknown']='RETAINED';self.assertRaises(ValueError,assess,p,r,l)
 def test_cost_cannot_buy_quality_loss_even_large_margin(self):
  p,r,l=fixture();p['quality_loss_tolerance_pp']=100
  for row in r:row['candidate']='FAIL'
  self.assertFalse(assess(p,r,l)['quality_point_screen'])
if __name__=='__main__':unittest.main()
