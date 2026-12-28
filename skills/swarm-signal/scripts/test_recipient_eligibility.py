import copy,unittest
from test_failure_link_audit import Builder,generic,KEYS
from evidence_scope_gate import scope_digest,digest
from recipient_eligibility import review_recipient

def fixture():
 b=Builder();card=generic();b.chain(card,'oB',recipient='B',action='CONTINUE_EXPLORATION');b.chain(card,'oC',recipient='C',action='CONTINUE_EXPLORATION')
 payload=b'generic asserted text';ev=b.blob(payload);m=b.data['manifest']
 s=dict(version=1,manifest_sha256=digest(m),evidence_sha256=ev,owner='A',classification='RECIPIENT_LIMITED',recipients=['B'])
 return b.data,s,scope_digest(m,s),payload.hex()

class Tests(unittest.TestCase):
 def test_recipient_bound_and_unrelated_continues(self):
  data,s,pin,payload=fixture();before=copy.deepcopy(data)
  b=review_recipient(data,KEYS,'oB','B',s,pin,payload)
  c=review_recipient(data,KEYS,'oC','C',s,pin,payload)
  self.assertEqual(b['evidence_state'],'READ_PREFLIGHT_PASSED_UNVERIFIED')
  self.assertEqual(c['evidence_state'],'UNKNOWN')
  self.assertTrue(c['retest_if_authorized']);self.assertFalse(b['retest_if_authorized'])
  self.assertEqual(data,before)
  for r in (b,c):
   self.assertTrue(r['continue_exploration']);self.assertFalse(r['automatic_stop_allowed'])
   self.assertFalse(r['recipient_read_verified']);self.assertEqual(r['causal_credit'],0)
 def test_missing_scope_bytes_or_wrong_binding_unknown(self):
  data,s,pin,payload=fixture()
  cases=[('oB','B',None,pin,payload),('oB','B',s,None,payload),('oB','B',s,pin,None),('oB','B',s,pin,'00'),('oB','C',s,pin,payload),('bogus','B',s,pin,payload)]
  altered=dict(s,evidence_sha256='1'*64);cases.append(('oB','B',altered,scope_digest(data['manifest'],altered),payload))
  altered=dict(s,owner='V');cases.append(('oB','B',altered,scope_digest(data['manifest'],altered),payload))
  for args in cases:
   r=review_recipient(data,KEYS,*args)
   self.assertEqual(r['evidence_state'],'UNKNOWN');self.assertTrue(r['continue_exploration'])
   self.assertEqual(set(r),{'version','evidence_state','continue_exploration','retest_if_authorized','recipient_read_verified','recipient_identity_attested','automatic_stop_allowed','automatic_broadcast_allowed','causal_credit'})
 def test_bad_signed_prefix_rejected(self):
  data,s,pin,payload=fixture();data['envelopes'][-1]['event']['passed']=False
  with self.assertRaises(ValueError):review_recipient(data,KEYS,'oB','B',s,pin,payload)
if __name__=='__main__':unittest.main(verbosity=2)
