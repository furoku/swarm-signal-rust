import unittest
from concurrent.futures import ThreadPoolExecutor
from pod_coordinator import Acceptance, Coordinator, Event

class PodTests(unittest.TestCase):
    def e(self,lane,seq,kind="candidate",score=1,**kw):
        return Event(lane,seq,kind,f"fact {lane}:{seq}",f"evidence {lane}:{seq}",score,**kw)
    def decision(self,c,e,verifier="independent"):
        return Acceptance(e.event_id,e.evidence_sha,verifier,c.public_digest(),"host-proof")
    def test_width(self):
        c=Coordinator(100); e=self.e(99,0,score=1)
        for i in range(99): c.ingest(self.e(i,0,score=99999))
        c.ingest(e)
        self.assertEqual(len(c.pods),13)
        self.assertEqual(sum(len(p.archive) for p in c.pods),100)
        self.assertEqual(c.cancellation_intents(range(100)),())
        # Low-score minority wins under valid independent acceptance, not votes.
        self.assertTrue(c.accept(self.decision(c,e),lambda d,e,f:True))
        self.assertEqual(c.winner,"99:0")
        self.assertEqual(c.cancellation_intents(range(100)),tuple(range(99)))
    def test_rare_dissent(self):
        c=Coordinator(20); d=self.e(19,0,"dissent",score=-100)
        routes=c.ingest(d)
        self.assertEqual([r["recipient_pod"] for r in routes],[0,1])
        self.assertEqual(c.global_facts[d.event_id]["sha"],d.evidence_sha)
        self.assertEqual(c.lookup(d.event_id),d)
        self.assertFalse(c.stopped)
    def test_reusable_failure(self):
        c=Coordinator(20)
        ordinary=self.e(0,1,"failure")
        f=self.e(0,2,"failure",reusable=True,targets=(2,))
        self.assertEqual(c.ingest(ordinary),())
        self.assertEqual(c.ingest(f)[0]["recipient_pod"],2)
        self.assertEqual(c.lookup(ordinary.event_id),ordinary)
        self.assertFalse(c.stopped)
    def test_duplicate_and_conflict(self):
        c=Coordinator(4); e=self.e(0,0,"warning")
        c.ingest(e); state=c.public_digest()
        self.assertEqual(c.ingest(e),())
        self.assertEqual(c.public_digest(),state)
        with self.assertRaises(ValueError):
            c.ingest(self.e(0,0,"failure"))
        self.assertEqual(c.public_digest(),state)
    def test_bad_inputs(self):
        c=Coordinator(20)
        for e in (self.e(20,0), self.e(0,-1), self.e(0,1,"warning",targets=(1,)),
                  self.e(0,1,"failure",reusable=True,targets=(999,))):
            with self.assertRaises(ValueError): c.ingest(e)
        self.assertFalse(c.stopped)
    def test_reject_unverified_wrong_hash_self_stale(self):
        c=Coordinator(20); e=self.e(3,0); c.ingest(e)
        d=self.decision(c,e)
        self.assertFalse(c.accept(d,lambda *x:False))
        self.assertFalse(c.accept(Acceptance(d.candidate_id,"bad",d.verifier,d.state_digest,d.proof_ref),lambda *x:True))
        self.assertFalse(c.accept(self.decision(c,e,"lane:3"),lambda *x:True))
        c.ingest(self.e(15,0,"dissent"))
        self.assertFalse(c.accept(d,lambda *x:True))
        self.assertFalse(c.stopped)
    def test_validator_sees_dissent(self):
        c=Coordinator(20); e=self.e(0,0); d=self.e(19,0,"dissent")
        c.ingest(e); c.ingest(d)
        self.assertFalse(c.accept(self.decision(c,e),lambda d,e,f:not f))
        self.assertTrue(c.accept(self.decision(c,e),lambda dec,e,f:d.event_id in f))
        self.assertFalse(c.accept(self.decision(c,e),lambda *x:True))
    def test_no_auto_stop_all_fail(self):
        c=Coordinator(4)
        for i in range(4): c.ingest(self.e(i,0,"failure"))
        self.assertEqual(c.cancellation_intents(range(4)),())
        self.assertFalse(c.controller_stop("budget","bad",lambda *x:False))
        self.assertTrue(c.controller_stop("budget","authorized",lambda *x:True))
        self.assertEqual(c.cancellation_intents(range(4)),tuple(range(4)))
        self.assertIsNone(c.winner)
    def test_post_stop_late_evidence_retained(self):
        c=Coordinator(4); e=self.e(0,0); c.ingest(e)
        c.accept(self.decision(c,e),lambda *x:True)
        d=self.e(3,0,"failure"); c.ingest(d)
        self.assertEqual(c.lookup(d.event_id),d)
        self.assertEqual(c.winner,e.event_id)
    def test_reentrant_stale_state(self):
        c=Coordinator(4); e=self.e(0,0); c.ingest(e)
        def validator(*args):
            c.ingest(self.e(1,1,"dissent"))
            return True
        self.assertFalse(c.accept(self.decision(c,e),validator))
        self.assertFalse(c.stopped)
    def test_saturation_preserves_all_dissent(self):
        c=Coordinator(100)
        for i in range(100):
            e=self.e(i,0,"dissent",score=-100)
            routes=c.ingest(e)
            self.assertEqual(len(routes),12)
            self.assertEqual(len({r["recipient_pod"] for r in routes}),12)
        self.assertEqual(len(c.global_facts),100)
        self.assertTrue(c.verify_archives())
        self.assertEqual(c.cancellation_intents(range(100)),())
    def test_returned_data_is_not_mutable_authority(self):
        c=Coordinator(20); e=self.e(19,0,"dissent")
        routes=c.ingest(e)
        routes[0]["fact"]["fact"]="tampered"
        reported=c.global_facts
        reported[e.event_id]["sha"]="tampered"
        self.assertEqual(c.global_facts[e.event_id]["sha"],e.evidence_sha)
        with self.assertRaises(TypeError):
            c.pods[2].archive[e.event_id]=e
        self.assertTrue(c.verify_archives())
    def test_internal_archive_tamper_blocks_accept(self):
        c=Coordinator(20); e=self.e(0,0); d=self.e(19,0,"dissent")
        c.ingest(e); c.ingest(d)
        c.pods[2]._archive[d.event_id]=Event(19,0,"dissent","wrong","wrong")
        self.assertFalse(c.verify_archives())
        self.assertFalse(c.accept(self.decision(c,e),lambda *x:True))
        self.assertFalse(c.stopped)
    def test_two_accepted_candidates_one_winner(self):
        c=Coordinator(20); e1=self.e(0,0); e2=self.e(19,0)
        c.ingest(e1); c.ingest(e2)
        with ThreadPoolExecutor(max_workers=2) as pool:
            ds=[self.decision(c,e1),self.decision(c,e2)]
            result=list(pool.map(lambda d:c.accept(d,lambda *x:True),ds))
        self.assertEqual(result.count(True),1)
        self.assertIn(c.winner,{e1.event_id,e2.event_id})
        self.assertEqual(len(c.cancellation_intents(range(20))),19)
if __name__=="__main__": unittest.main()
