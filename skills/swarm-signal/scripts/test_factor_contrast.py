import unittest,hashlib
from factor_contrast import classify

def h(s):return hashlib.sha256(s.encode()).hexdigest()
def arm(model='M1',hyp='H1',algo='P1',engine='LLM'):
 return dict(engine=engine,model_sha256=None if model is None else h(model),hypothesis_sha256=h(hyp),algorithm_sha256=h(algo),context_sha256=h('common'),artifact_sha256=h(model.__str__()+hyp+algo))
class Tests(unittest.TestCase):
 def test_each_factor(self):
  a=arm();self.assertEqual(classify(a,arm(hyp='H2'))['axis'],'HYPOTHESIS');self.assertEqual(classify(a,arm(model='M2'))['axis'],'MODEL');self.assertEqual(classify(a,arm(algo='P2'))['axis'],'ALGORITHM')
 def test_confounding(self):
  a=arm();self.assertEqual(classify(a,arm(model='M2',hyp='H2'))['axis'],'MIXED');self.assertEqual(classify(a,arm())['axis'],'NONE')
 def test_unknown_model(self):
  self.assertEqual(classify(arm(None),arm(None,hyp='H2'))['axis'],'UNKNOWN');self.assertEqual(classify(arm(),arm(None,hyp='H2'))['axis'],'UNKNOWN')
 def test_context_drift(self):
  a=arm();b=arm(hyp='H2');b['context_sha256']=h('other');self.assertEqual(classify(a,b)['axis'],'CONTEXT_MISMATCH')
 def test_engine_and_not_applicable(self):
  self.assertEqual(classify(arm(),arm(None,engine='ALGORITHM'))['axis'],'MIXED');self.assertIn('MODEL',classify(arm(),arm('M2',engine='HYBRID'))['changed_factors']);self.assertEqual(classify(arm(None,engine='ALGORITHM'),arm(None,algo='P2',engine='ALGORITHM'))['axis'],'ALGORITHM')
  with self.assertRaises(ValueError):classify(arm(),arm(engine='ALGORITHM'))
 def test_no_causal(self):
  r=classify(arm(),arm(hyp='H2'));self.assertFalse(r['causal_effect_verified']);self.assertFalse(r['model_identity_verified']);self.assertFalse(r['automatic_stop_allowed'])
if __name__=='__main__':unittest.main()
