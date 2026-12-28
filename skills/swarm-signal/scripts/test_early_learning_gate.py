import unittest,hashlib
from early_learning_gate import assess

def h(x):return hashlib.sha256(x.encode()).hexdigest()
def fixture():
 p={'version':1,'opportunities':[f'o{i}' for i in range(100)],'warnings':[{'id':f'w{i}','required':i==99} for i in range(100)],'exclusions':[f'e{i}' for i in range(20)]}
 d={'baseline':{f'o{i}':'REPEAT' if i<50 else 'OTHER' for i in range(100)},'candidate':{f'o{i}':'REPEAT' if i<20 else 'OTHER' for i in range(80)},'warnings':{f'w{i}':'ON_TIME' for i in range(95)},'exclusions':{f'e{i}':'CORRECT' for i in range(20)}}
 return p,d
class Tests(unittest.TestCase):
 def test_missing_warning_and_repeat_bound_hold(self):
  p,d=fixture();r=assess(p,d);self.assertEqual(r['warnings']['on_time_fraction'],.95);self.assertEqual(r['warnings']['required_unknown_or_late'],1);self.assertAlmostEqual(r['repeat']['conservative_reduction'],.2);self.assertFalse(r['eligible_for_independent_review']);self.assertFalse(r['release_certified'])
 def test_fully_declared_good_still_not_certified(self):
  p,d=fixture();d['candidate'].update({f'o{i}':'OTHER' for i in range(80,100)});d['warnings'].update({f'w{i}':'ON_TIME' for i in range(95,100)});r=assess(p,d);self.assertAlmostEqual(r['repeat']['conservative_reduction'],.6);self.assertTrue(r['eligible_for_independent_review']);self.assertFalse(r['release_certified'])
 def test_unknown_exclusion_and_lost_correct_lineage(self):
  p,d=fixture();d['exclusions'].pop('e0');d['exclusions']['e1']='FALSE';r=assess(p,d);self.assertEqual(r['exclusions']['false_or_unknown_upper'],.1);self.assertFalse(r['eligible_for_independent_review'])
 def test_zero_baseline_or_no_exclusions_unscorable(self):
  p,d=fixture();d['baseline']={k:'OTHER' for k in d['baseline']};p['exclusions']=[];d['exclusions']={};r=assess(p,d);self.assertIsNone(r['repeat']['conservative_reduction']);self.assertIsNone(r['exclusions']['false_or_unknown_upper']);self.assertFalse(r['eligible_for_independent_review'])
 def test_reject_unplanned_and_duplicate_ids(self):
  p,d=fixture();d['warnings']['unknown']='ON_TIME'
  with self.assertRaises(ValueError):assess(p,d)
  p,d=fixture();p['opportunities'].append('o1')
  with self.assertRaises(ValueError):assess(p,d)
 def test_required_warning_bool_strict(self):
  p,d=fixture();p['warnings'][0]['required']=1
  with self.assertRaises(ValueError):assess(p,d)
if __name__=='__main__':unittest.main()
