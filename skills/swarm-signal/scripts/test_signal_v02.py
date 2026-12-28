"""Behavioral tests for the v0.2 transactional ledger, before implementation."""
import unittest
from signal_demo import Ledger, event, simulate


def view(l):
    return (l.events, l.failures, l.candidates, l.winner, l.stop_requested, l.units)


class EvolutionTests(unittest.TestCase):
    def test_invalid_events_are_atomic(self):
        invalid = [
            event("x", "mystery", 1),
            event("x", "started", 0),
            event("x", "started", True),
            event("x", "progress", 1, units=-1),
            event("x", "progress", 1, units=1.5),
            event("x", "progress", 1, units=True),
            {**event("x", "started", 1), "event_id": "forged:1"},
            event("x", "failed", 1),
            event("x", "candidate", 1, candidate="C"),
            event("x", "candidate", 1, evidence="artifact"),
            event("x", "verified", 1, candidate="C", passed=True),
            event("x", "verified", 1, candidate="C", evidence="test", passed=1),
        ]
        for e in invalid:
            with self.subTest(e=e):
                l = Ledger()
                before = view(l)
                with self.assertRaises(ValueError):
                    l.append(e)
                self.assertEqual(view(l), before)

    def test_candidate_conflict_does_not_spend_budget_or_add_event(self):
        l = Ledger(budget=20)
        l.append(event("a", "candidate", 1, candidate="C", evidence="artifact", units=2))
        before = view(l)
        with self.assertRaises(ValueError):
            l.append(event("b", "candidate", 1, candidate="C", evidence="other", units=19))
        self.assertEqual(view(l), before)

    def test_defensive_copy_input_event_and_readback(self):
        l = Ledger()
        e = event("a", "candidate", 1, candidate="C", evidence={"refs": ["x"]})
        l.append(e)
        e["evidence"]["refs"].append("mutated")
        exposed = l.events
        exposed["a:1"]["evidence"]["refs"].append("also mutated")
        candidates = l.candidates
        candidates["C"][1]["refs"].append("third mutation")
        self.assertEqual(l.events["a:1"]["evidence"], {"refs": ["x"]})
        self.assertEqual(l.candidates["C"][1], {"refs": ["x"]})

    def test_sequence_gaps_out_of_order_and_duplicate(self):
        l = Ledger()
        l.append(event("a", "progress", 4))
        self.assertEqual(l.status()["gaps"]["a"], [1, 2, 3])
        e = event("a", "heartbeat", 2)
        self.assertTrue(l.append(e))
        self.assertFalse(l.append(e))
        self.assertEqual(l.status()["gaps"]["a"], [1, 3])
        self.assertEqual(l.status()["highest_sequence"]["a"], 4)
        self.assertEqual(l.status()["event_count"], 2)

    def test_terminal_and_pending_stop_no_implicit_cancellation(self):
        l = Ledger()
        for worker in ("a", "b", "c"):
            l.append(event(worker, "started", 1))
        l.append(event("c", "failed", 2, evidence="failure"))
        l.append(event("a", "candidate", 2, candidate="C", evidence="artifact"))
        l.append(event("v", "verified", 1, candidate="C", passed=True, evidence="test"))
        s = l.status()
        self.assertEqual(s["stop_reason"], "winner")
        self.assertEqual(s["pending_stop"], ["a", "b"])
        self.assertEqual(s["workers"]["c"], "failed")
        l.append(event("b", "stop_ack", 2))
        l.append(event("a", "finished", 3))
        s = l.status()
        self.assertEqual(s["pending_stop"], [])
        self.assertEqual(s["workers"], {"a": "finished", "b": "stopped", "c": "failed"})

    def test_late_work_accounted_no_new_running_worker_no_winner_rewrite(self):
        l = Ledger(budget=1)
        l.append(event("a", "started", 1))
        l.append(event("a", "progress", 2, units=1))
        l.append(event("a", "progress", 3, units=2))
        l.append(event("b", "started", 1))
        l.append(event("b", "candidate", 2, candidate="C", evidence="late", units=1))
        l.append(event("v", "verified", 1, candidate="C", passed=True, evidence="test"))
        self.assertEqual(l.units, 4)
        self.assertIsNone(l.winner)
        self.assertNotEqual(l.status()["workers"].get("b"), "running")
        self.assertEqual(l.status()["stop_reason"], "budget")
        self.assertEqual(l.status()["pending_stop"], ["a"])

    def test_snapshot_roundtrip_and_pure_status(self):
        l = Ledger(budget=5)
        l.append(event("a", "started", 2))
        l.append(event("a", "progress", 3, units=5))
        original = l.status()
        s = l.snapshot()
        copy = Ledger.replay(s)
        self.assertEqual(copy.status(), original)
        self.assertEqual(copy.units, l.units)
        s["events"][0]["worker"] = "changed"
        original["workers"]["a"] = "false"
        self.assertEqual(l.status()["workers"]["a"], "running")
        self.assertEqual(l.events["a:2"]["worker"], "a")

    def test_terminal_worker_does_not_resurrect_on_late_start(self):
        l = Ledger()
        l.append(event("a", "failed", 3, evidence="failure"))
        l.append(event("a", "started", 1))
        self.assertEqual(l.status()["workers"]["a"], "failed")
        self.assertEqual(l.status()["gaps"]["a"], [2])

    def test_late_candidate_identity_is_still_immutable(self):
        l = Ledger(budget=1)
        l.append(event("a", "progress", 1, units=1))
        l.append(event("a", "candidate", 2, candidate="C", evidence="late"))
        before = view(l)
        with self.assertRaises(ValueError):
            l.append(event("b", "candidate", 1, candidate="C", evidence="other"))
        self.assertEqual(view(l), before)

    def test_ack_that_exhausts_budget_is_not_a_receipt_of_prior_stop(self):
        l = Ledger(budget=1)
        l.append(event("a", "started", 1))
        l.append(event("a", "stop_ack", 2, units=1))
        self.assertEqual(l.status()["pending_stop"], ["a"])
        self.assertEqual(l.status()["stop_reason"], "budget")

    def test_sparse_sequence_gap_preview_bounded_and_count_exact(self):
        l = Ledger()
        l.append(event("a", "heartbeat", 20000))
        l.append(event("a", "heartbeat", 2))
        s = l.status()
        self.assertLessEqual(len(s["gaps"]["a"]), 1024)
        self.assertEqual(s["gaps"]["a"][:3], [1, 3, 4])
        self.assertEqual(s["gap_counts"]["a"], 19998)
        self.assertTrue(s["gaps_truncated"]["a"])

    def test_sparse_sequences_global_preview_budget_deterministic(self):
        l = Ledger()
        for w in ("z", "e", "d", "c", "b", "a"):
            l.append(event(w, "heartbeat", 2000))
        s = l.status()
        self.assertLessEqual(sum(map(len, s["gaps"].values())), 4096)
        self.assertEqual(s["gap_counts"], {w: 1999 for w in "abcdez"})
        self.assertEqual(s["gaps"]["a"][:3], [1, 2, 3])
        self.assertTrue(s["gaps_truncated"]["z"])
        self.assertEqual(s, Ledger.replay(l.snapshot()).status())

    def test_scale_1000_offline(self):
        self.assertEqual(simulate(1000)["winner"], "candidate-999")


if __name__ == "__main__":
    unittest.main()
