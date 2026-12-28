import copy,unittest
from unittest.mock import patch
from test_real_trial_plan import demo
import real_trial_plan as plan
from host_capability import classify,observe_current_runtime

def fixture(kind="UNKNOWN",auth="UNKNOWN"):
    p=demo()
    p['trust']['host_id']="Cloud-API-misleading-name"
    d={"version":1,"plan_sha256":plan.plan_digest(p),"host_id":p['trust']['host_id'],"host_kind":kind,"authorization_status":auth,"authorization_evidence_sha256":None if auth=="UNKNOWN" else p['trust']['approval_sha256']}
    return p,d

class Tests(unittest.TestCase):
    def test_kind_explicit_not_inferred(self):
        for k in ("LOCAL","CLOUD","API","UNKNOWN"):
            p,d=fixture(k);before=copy.deepcopy((p,d))
            r=classify(p,d)
            self.assertEqual(r['declared_host_kind'],k)
            self.assertEqual(r['actual_authorization'],"UNKNOWN")
            self.assertIsNone(r['actual_concurrency_max'])
            self.assertFalse(r['host_kind_attested'])
            self.assertFalse(r['execution_authorized'])
            self.assertEqual((p,d),before)
    def test_claimed_authorization_and_capacity_are_not_proof(self):
        p,d=fixture("API","DECLARED_APPROVED")
        p['kind']="real";p['capacity'].update(verified_real_max=20,evidence_sha256="1"*64)
        d['plan_sha256']=plan.plan_digest(p)
        r=classify(p,d)
        self.assertEqual(r['declared_authorization'],"DECLARED_APPROVED")
        self.assertEqual(r['declared_real_concurrency_max'],20)
        self.assertEqual(r['actual_authorization'],"UNKNOWN")
        self.assertIsNone(r['actual_concurrency_max'])
        self.assertFalse(r['execution_authorized'])
    def test_declared_denied_and_binding_rejected(self):
        p,d=fixture("CLOUD","DECLARED_DENIED")
        self.assertEqual(classify(p,d)['declared_authorization'],"DECLARED_DENIED")
        for field,value in [('host_id','different'),('plan_sha256','2'*64),('authorization_evidence_sha256','3'*64),('host_kind','remote'),('version',True),('authorization_status','VERIFIED')]:
            x=copy.deepcopy(d);x[field]=value
            with self.assertRaises(ValueError):classify(p,x)
        x=copy.deepcopy(d);x['credentials']='never'
        with self.assertRaises(ValueError):classify(p,x)
        del x['credentials'];del x['host_kind']
        with self.assertRaises(ValueError):classify(p,x)
    def test_current_runtime_local_only_and_not_bound(self):
        with patch('socket.create_connection',side_effect=AssertionError('network forbidden')) as n:
            r=observe_current_runtime()
            n.assert_not_called()
        self.assertEqual(r['local_python_calculation'],"OBSERVED")
        self.assertEqual(r['local_in_memory_sqlite_read'],"OBSERVED")
        self.assertFalse(r['host_binding_verified'])
        self.assertIsNone(r['actual_concurrency_max'])
        self.assertEqual(r['actual_authorization'],"UNKNOWN")
        self.assertFalse(r['execution_authorized'])
if __name__=='__main__':unittest.main(verbosity=2)
