import copy,json,pathlib,subprocess,sys,unittest
from adversarial_minority import run_case,SCENARIOS,forged_public_negative
class Tests(unittest.TestCase):
 def test_wrong_dominant_failure(self):
  r=run_case("false_counterexample_majority",9)
  self.assertEqual(r["naive_majority_classification"],"COUNTEREXAMPLE")
  self.assertEqual(r["minority_actual_replay"],"independently-reproduced-pass")
  self.assertEqual(r["v2_advice"],"CONFLICT_RETEST")
  self.assertEqual(r["matching_claims"],10);self.assertEqual(r["typed_against_minority"]["EXACT_DECLARED_SIGNATURE"],9)
  self.assertTrue(r["minority_preserved"]);self.assertFalse(r["automatic_stop_allowed"])
 def test_stale_scope(self):
  r=run_case("stale_counterexample_majority",9)
  self.assertEqual(r["naive_majority_classification"],"COUNTEREXAMPLE")
  self.assertEqual(r["v2_advice"],"EXPLORE");self.assertEqual(r["matching_claims"],1)
  self.assertEqual(r["typed_against_minority"]["DISTINCT_DECLARED_SIGNATURE"],9)
  self.assertTrue(r["minority_preserved"])
 def test_actual_failure_vs_false_pass_majority(self):
  r=run_case("false_pass_majority",9)
  self.assertEqual(r["naive_majority_classification"],"PASS")
  self.assertEqual(r["minority_actual_replay"],"independently-reproduced-failure");self.assertEqual(r["v2_advice"],"CONFLICT_RETEST")
  self.assertEqual(r["confirmed_failures"],1);self.assertEqual(r["asserted_unverified"],9)
  self.assertFalse(r["automatic_pruning_allowed"])
 def test_consistent_exact_failure_only_advisory(self):
  r=run_case("consistent_failure_claims",9)
  self.assertEqual(r["confirmed_failures"],1);self.assertEqual(r["v2_advice"],"AVOID_EXACT_REPEAT_ADVISORY")
  self.assertFalse(r["automatic_stop_allowed"]);self.assertFalse(r["automatic_pruning_allowed"])
 def test_scale_99_retains_every_claim(self):
  r=run_case("false_counterexample_majority",99)
  self.assertEqual(r["unique_cards"],100);self.assertEqual(r["typed_pair_count"],4950)
  self.assertEqual(len(r["unique_card_ids"]),100)
  self.assertTrue(r["minority_preserved"]);self.assertEqual(r["v2_advice"],"CONFLICT_RETEST")
  self.assertEqual(r,run_case("false_counterexample_majority",99))
 def test_forged_public_replay(self):
  self.assertTrue(forged_public_negative())
 def test_bounds(self):
  for x in (0,100,True):
   with self.assertRaises(ValueError):run_case("false_counterexample_majority",x)
  with self.assertRaises(ValueError):run_case("unknown",1)
if __name__=="__main__":unittest.main()
