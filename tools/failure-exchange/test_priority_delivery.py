import unittest
from tests import setup, report
from failure import sha, canonical
from priority_delivery import plan

class PriorityDeliveryTests(unittest.TestCase):
    def routes(self,n=20):
        source=setup(n); dest={a:setup(n,lane=a) for a in source.workers}; rows=[]
        for index in range(12):
            r,d=report(method='m'+str(index%4),obs='FAIL: '+str(index),warning=index==11)
            m=source.report('L0',r,d); w=source.witness('V',m,d)
            for lane,wire in source.accept(m,d,w,d):
                rows.append((lane,wire,0,5 if index==11 else 100))
        return dest,rows
    def test_rare_warning_first_100(self):
        dest,rows=self.routes(100); result=plan(rows,dest,capacity=20)
        warning=[e for e in result['scheduled'] if e['warning']]
        self.assertEqual(len(warning),99); self.assertTrue(all(e['tick']<=5 for e in warning))
        self.assertEqual(len(result['scheduled']),len(rows)); self.assertEqual(result['total_wire_bytes'],sum(len(x[1]) for x in rows)); self.assertFalse(result['delivery_verified']); self.assertFalse(result['automatic_stop_allowed'])
    def test_partial_coverage_not_certified(self):
        dest,rows=self.routes(100); result=plan(rows[-1:],dest,capacity=20)
        self.assertEqual(result['counts_scope'],'SUPPLIED_AUTHENTICATED_WIRES_ONLY'); self.assertFalse(result['route_coverage_verified']);self.assertFalse(result['delivery_verified'])
    def test_duplicates_exact_only(self):
        dest,rows=self.routes(); result=plan(rows+[rows[0]],dest,capacity=5)
        self.assertEqual(result['exact_duplicates'],1); self.assertEqual(len(result['scheduled']),len(rows))
    def test_overload_pending_never_receipt(self):
        dest,rows=self.routes(); rows=[(a,b,c,1) for a,b,c,d in rows]; result=plan(rows,dest,capacity=1,horizon=1)
        self.assertGreater(result['pending_count'],0); self.assertGreater(result['unknown_warning_count'],0); self.assertEqual(len(result['scheduled'])+result['pending_count'],len(rows)); self.assertFalse(result['delivery_verified'])
    def test_bad_wire_and_mismatched_recipient(self):
        dest,rows=self.routes(); a,b,c,d=rows[0]
        with self.assertRaises(ValueError): plan([(a,b[:-1],c,d)],dest,capacity=2)
        with self.assertRaises(ValueError): plan([('L0',b,c,d)],dest,capacity=2)
    def test_noninteger_and_conflicting_duplicate(self):
        dest,rows=self.routes(); a,b,c,d=rows[0]
        with self.assertRaises(ValueError): plan(rows,dest,capacity=True)
        with self.assertRaises(ValueError): plan(rows+[(a,b,c,d+1)],dest,capacity=5)
    def test_determinism_and_no_mutation(self):
        dest,rows=self.routes(); snapshot=[len(x.records) for x in dest.values()]
        self.assertEqual(plan(rows,dest,capacity=5),plan(list(reversed(rows)),dest,capacity=5)); self.assertEqual(snapshot,[len(x.records) for x in dest.values()])
    def test_later_warning_and_idle_ticks(self):
        dest,rows=self.routes(); out=plan([(a,b,5,9) for a,b,c,d in rows],dest,capacity=5,horizon=4)
        self.assertEqual(len(out['scheduled']),0); self.assertEqual(out['pending_count'],len(rows))
if __name__=='__main__': unittest.main()
