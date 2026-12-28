"""Integration parity/authorization tests for opt-in recipient batch, synthetic fixtures."""
import copy
import unittest
from unittest.mock import patch
from test_recipient_eligibility import fixture
import recipient_eligibility as baseline
import recipient_batch as batch
import failure_link_audit as linkage
import evidence_scope_gate as sg
from test_failure_link_audit import KEYS

class TestBatch(unittest.TestCase):
    def test_same_signed_snapshot_and_no_alias(self):
        data,scope,pin,payload=fixture()
        qs=[('oB','B',scope,pin,payload),('oC','C',scope,pin,payload),('oB','B',scope,pin,'00'),('oB','B',scope,None,payload),([],{},scope,pin,payload)]
        qs += qs[:2]
        before=copy.deepcopy((data,KEYS,qs))
        expected=[baseline.review_recipient(data,KEYS,*q) for q in qs]
        with patch.object(linkage,'audit',wraps=linkage.audit) as aud, patch.object(sg,'authorize',wraps=sg.authorize) as auth:
            actual=batch.review_batch(data,KEYS,qs)
            self.assertEqual(aud.call_count,1)
            self.assertEqual(auth.call_count,6)
        self.assertEqual(actual,expected)
        self.assertEqual(len(set(map(id,actual))),len(actual))
        self.assertEqual((data,KEYS,qs),before)
        actual[0]['evidence_state']='modified'
        self.assertEqual(actual[5],expected[5])
    def test_empty_and_invalid(self):
        data,scope,pin,payload=fixture()
        self.assertEqual(batch.review_batch(data,KEYS,[]),[])
        for bad in (None,(),[()],[[None]*5]*1001):
            with self.subTest(bad=type(bad)),self.assertRaises(ValueError):batch.review_batch(data,KEYS,bad)
        broken=copy.deepcopy(data);broken['envelopes'][-1]['event']['passed']=False
        for qs in ([],[('oB','B',scope,pin,payload)]):
            with self.assertRaises(ValueError):batch.review_batch(broken,KEYS,qs)
    def test_no_state_across_calls(self):
        data,scope,pin,payload=fixture();q=[('oB','B',scope,pin,payload)]
        self.assertEqual(batch.review_batch(data,KEYS,q)[0]['evidence_state'],'READ_PREFLIGHT_PASSED_UNVERIFIED')
        bad=dict(scope,recipients=['C'])
        self.assertEqual(batch.review_batch(data,KEYS,[('oB','B',bad,sg.scope_digest(data['manifest'],bad),payload)])[0]['evidence_state'],'UNKNOWN')
        self.assertEqual(batch.review_batch(data,KEYS,q)[0]['evidence_state'],'READ_PREFLIGHT_PASSED_UNVERIFIED')
        keymap=dict(KEYS);keymap['A']=keymap['B']
        with self.assertRaises(ValueError):batch.review_batch(data,keymap,q)
    def test_1000_batch(self):
        data,scope,pin,payload=fixture();q=[('oB','B',scope,pin,payload),('oC','C',scope,pin,payload)]*500
        expected=[baseline.review_recipient(data,KEYS,*v) for v in q[:2]]*500
        self.assertEqual(batch.review_batch(data,KEYS,q),expected)
if __name__=='__main__':unittest.main()
