import unittest
from authorized_routes import (PodRoute, group_authorized_recipients, flatten_plan,
                               verify_plan_membership, compare_coverage)
class Routes(unittest.TestCase):
    def test_exact_ring(self):
        for n in (4,20,50,100):
            actor_pods={f"A{i}":i//8 for i in range(n)}
            for i in range(n):
                authorized=[f"A{(i+1)%n}",f"A{(i+2)%n}"]
                plan=group_authorized_recipients(actor_pods,authorized)
                self.assertEqual(set(flatten_plan(plan)),set(authorized))
                self.assertEqual(len(flatten_plan(plan)),2)
                self.assertTrue(verify_plan_membership(actor_pods,authorized,plan))
                self.assertTrue(compare_coverage(authorized,flatten_plan(plan))["complete"])
    def test_global_dissent_no_widen(self):
        mapping={f"A{i}":i//8 for i in range(100)}
        authorized=[f"A{i}" for i in range(99) if i%3!=0]
        plan=group_authorized_recipients(mapping,authorized)
        self.assertEqual(set(flatten_plan(plan)),set(authorized))
        tampered=list(plan)
        tampered[0]=PodRoute(tampered[0].pod,tampered[0].actor_ids+("A0",))
        self.assertFalse(verify_plan_membership(mapping,authorized,tampered))
    def test_fail_closed_input(self):
        for recipients in (["A0","A0"],["unknown"],[""]):
            with self.assertRaises(ValueError):group_authorized_recipients({"A0":0},recipients)
    def test_pod_ack_not_lane_ack(self):
        r=compare_coverage(("A0","A1"),("pod0",))
        self.assertFalse(r["complete"])
        self.assertEqual(r["missing"],("A0","A1"))
        self.assertEqual(r["unexpected"],("pod0",))
        with self.assertRaises(ValueError):compare_coverage(("A0","A1"),("A0","A0"))
if __name__=="__main__":unittest.main()
