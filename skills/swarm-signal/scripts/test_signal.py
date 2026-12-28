import unittest
from signal_demo import Ledger, event, simulate

class SignalTests(unittest.TestCase):
    def test_duplicate_events_are_idempotent_and_conflict_fails(self):
        ledger = Ledger()
        e = event("a","started",1)
        self.assertTrue(ledger.append(e))
        self.assertFalse(ledger.append(e))
        with self.assertRaises(ValueError):
            ledger.append({**e,"kind":"failed"})
        self.assertEqual(len(ledger.events),1)

    def test_failed_lane_evidence_retained_and_late_submission_no_win(self):
        l=Ledger()
        l.append(event("a","failed",1,evidence="failure-a"))
        l.append(event("b","candidate",1,candidate="B",evidence="artifact-B"))
        l.append(event("v","verified",1,candidate="B",passed=True,evidence="test-B"))
        l.append(event("c","candidate",1,candidate="C",evidence="late"))
        l.append(event("w","verified",1,candidate="C",passed=True,evidence="test-C"))
        self.assertEqual(l.winner,"B")
        self.assertEqual(l.failures["a"],"failure-a")
        self.assertTrue(l.stop_requested)

    def test_self_verification_or_unsubmitted_candidate_cannot_win(self):
        l=Ledger()
        l.append(event("a","candidate",1,candidate="A",evidence="artifact-A"))
        l.append(event("a","verified",2,candidate="A",passed=True,evidence="self"))
        l.append(event("b","verified",1,candidate="unknown",passed=True,evidence="test"))
        self.assertIsNone(l.winner)
        self.assertFalse(l.stop_requested)

    def test_unverified_or_failed_run_not_success(self):
        l=Ledger()
        l.append(event("a","candidate",1,candidate="X",evidence="artifact-X"))
        l.append(event("v","verified",1,candidate="X",passed=False,evidence="failure"))
        self.assertIsNone(l.winner)

    def test_budget_exhaustion_never_leaves_success_false_positive(self):
        l=Ledger(budget=3)
        l.append(event("a","started",1))
        l.append(event("a","progress",2,units=3))
        self.assertTrue(l.stop_requested)
        l.append(event("a","candidate",3,candidate="A",evidence="late"))
        l.append(event("v","verified",1,candidate="A",passed=True,evidence="test"))
        self.assertIsNone(l.winner)

    def test_1000_virtual_lanes_replay_and_failures(self):
        result=simulate(1000)
        self.assertEqual(result["simulated_lanes"],1000)
        self.assertEqual(result["winner"],"candidate-999")
        self.assertEqual(result["failed_lanes"],999)
        self.assertEqual(result["replay_winner"],result["winner"])
        self.assertEqual(result["peer_delivery_all_to_all"],999000)
        self.assertEqual(result["peer_delivery_one_log"],1000)
        self.assertTrue(result["stop_requested"])

if __name__=="__main__":
    unittest.main()
