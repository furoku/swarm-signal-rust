import copy,hashlib,json,subprocess,sys,tempfile,unittest
from pathlib import Path
from auth_gate import sign_envelope,envelope_digest
import failure_card_v2 as v2
from failure_link_audit import audit,parse_json,digest
def h(x):return hashlib.sha256(x if type(x) is bytes else x.encode()).hexdigest()
M=dict(run_id='local-synthetic',workers=['A','B','C'],verifiers=['V'],criteria=['q'],candidate_worker='B')
KEYS={a:hashlib.sha256(('dummy-'+a).encode()).digest() for a in M['workers']+M['verifiers']}
class Builder:
 def __init__(self):
  self.data=dict(version=1,manifest=copy.deepcopy(M),envelopes=[],cards=[],decisions=[],blobs={});self.state={}
  for a in M['workers']:self.emit(a,'hypothesis','h'+a,text='independent '+a)
 def emit(self,actor,kind,eid,**fields):
  seq,prev=self.state.get(actor,(0,'0'*64));e=sign_envelope(M,dict(actor=actor,kind=kind,id=eid,run_id=M['run_id'],**fields),seq+1,prev,KEYS[actor])
  self.state[actor]=(seq+1,envelope_digest(e));self.data['envelopes'].append(e);return e
 def blob(self,body):
  d=h(body);self.data['blobs'][d]=body.hex();return d
 def offer(self,c,eid='o1',actor='A',recipient='B'):
  if c not in self.data['cards']:self.data['cards'].append(c)
  cid=v2.digest(c);self.emit(actor,'offer',eid,fact='failure-card:'+cid+':'+eid,evidence_sha256=cid,recipients=[recipient]);return cid
 def chain(self,c,eid='o1',actor='A',recipient='B',passed=True,outcome='adopted',decision=True,action='AVOID_REPEAT_ADVISORY',artifact=None):
  cid=self.offer(c,eid,actor,recipient);r='r'+eid;d='d'+eid
  self.emit(recipient,'receipt',r,offer=eid)
  artifact=artifact or self.blob(('artifact-'+eid).encode())
  reason='literal disposition'
  if decision:
   dec=dict(version=1,disposition_id=d,actor=recipient,card_id=cid,scope_sha256=v2.digest(c['scope']),before_artifact_sha256=None,after_artifact_sha256=artifact,next_action=action,change_evidence_sha256=None,reason='fixed synthetic decision')
   self.data['decisions'].append(dec);reason='decision:'+digest(dec)
  self.emit(recipient,'disposition',d,receipt=r,artifact_sha256=artifact,outcome=outcome,reason=reason)
  self.emit('V','verdict','v'+eid,disposition=d,artifact_sha256=artifact,passed=passed,evidence_sha256=self.blob(('verdict-'+eid).encode()))
  return cid
def public_card():return v2.public_card('python-structural-equality','nested-bool-number')
def generic():
 c=public_card();c['reproduction']=dict(kind='DECLARED',method=None,fixture=None,criterion=None,evidence_hex=None,steps_sha256=h('steps'));c['evidence_sha256']=h(b'generic asserted text');return c
class Tests(unittest.TestCase):
 def test_actual_complete_bound_link(self):
  b=Builder();b.chain(public_card());before=copy.deepcopy(b.data)
  r=audit(b.data,KEYS);self.assertEqual(before,b.data);self.assertEqual(r['links'][0]['status'],'COMPLETE_LINK_UNVERIFIED')
  self.assertEqual(r['unique_semantic_credit_count'],1);self.assertEqual(r['causal_credit'],0);self.assertFalse(r['automatic_stop_allowed']);self.assertFalse(r['comparison_certified'])
 def test_missing_and_rejected_and_false_verdict(self):
  b=Builder();c=public_card();b.offer(c);r=audit(b.data,KEYS);self.assertEqual(r['links'][0]['status'],'MISSING_RECEIPT')
  b.emit('B','receipt','r1',offer='o1');self.assertEqual(audit(b.data,KEYS)['links'][0]['status'],'MISSING_DISPOSITION')
  art=b.blob(b'a');b.emit('B','disposition','d1',receipt='r1',artifact_sha256=art,outcome='adopted',reason='literal')
  self.assertEqual(audit(b.data,KEYS)['links'][0]['status'],'MISSING_VERDICT')
  b.emit('V','verdict','v1',disposition='d1',artifact_sha256=art,passed=False,evidence_sha256=b.blob(b'false'))
  r=audit(b.data,KEYS);self.assertEqual(r['links'][0]['status'],'VERDICT_FALSE');self.assertEqual(r['unique_semantic_credit_count'],0)
  b=Builder();b.chain(c,outcome='rejected',action='CONTINUE_EXPLORATION');self.assertEqual(audit(b.data,KEYS)['links'][0]['status'],'REJECTED')
 def test_wrong_actor_and_chronology_and_tamper(self):
  b=Builder();b.offer(public_card());b.emit('C','receipt','bad',offer='o1')
  with self.assertRaises(ValueError):audit(b.data,KEYS)
  b=Builder();b.chain(public_card());b.data['envelopes'][-1]['event']['passed']=False
  with self.assertRaises(ValueError):audit(b.data,KEYS)
  b=Builder();b.chain(public_card());b.data['envelopes'][0],b.data['envelopes'][3]=b.data['envelopes'][3],b.data['envelopes'][0]
  with self.assertRaises(ValueError):audit(b.data,KEYS)
 def test_false_decision_foreign_and_unbound_reject(self):
  b=Builder();b.chain(public_card());b.data['decisions'][0]['actor']='C'
  with self.assertRaises(ValueError):audit(b.data,KEYS)
  b=Builder();b.chain(public_card());q=copy.deepcopy(b.data['decisions'][0]);q['reason']='unbound';b.data['decisions'].append(q)
  with self.assertRaises(ValueError):audit(b.data,KEYS)
 def test_generic_no_advisory_and_blob_validation(self):
  b=Builder();b.chain(generic(),action='CONTINUE_EXPLORATION');b.blob(b'generic asserted text');r=audit(b.data,KEYS)
  self.assertEqual(r['links'][0]['status'],'COMPLETE_LINK_UNVERIFIED');self.assertEqual(r['unique_semantic_credit_count'],0)
  b=Builder();b.chain(generic());b.blob(b'generic asserted text')
  with self.assertRaises(ValueError):audit(b.data,KEYS)
  b=Builder();b.chain(public_card());b.data['blobs'][h('unused')]='00'
  with self.assertRaises(ValueError):audit(b.data,KEYS)
 def test_actual_artifact_blob_missing_no_credit(self):
  b=Builder();b.chain(public_card(),artifact=h('missing artifact'))
  r=audit(b.data,KEYS);self.assertIn('artifact_blob_missing',r['links'][0]['gaps']);self.assertEqual(r['unique_semantic_credit_count'],0)
 def test_semantic_duplicate_variants_zero_new_credit(self):
  b=Builder();c=public_card();b.chain(c,'o1');variant=copy.deepcopy(c);variant['reason']='distinct explanation only';b.chain(variant,'o2',actor='C')
  r=audit(b.data,KEYS);self.assertEqual(r['unique_semantic_credit_count'],1);self.assertEqual(r['duplicate_semantic_link_count'],1);self.assertEqual(sum(x['semantic_credit'] for x in r['links']),1)
 def test_raw_cli_strict_and_keys_private(self):
  b=Builder();b.chain(public_card());v=b.data
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/'input.json';k=Path(td)/'keys.json';p.write_text(json.dumps(v));k.write_text(json.dumps({a:x.hex() for a,x in KEYS.items()}));before=p.read_bytes()
   cmd=[sys.executable,'-B',str(Path(__file__).with_name('failure_link_audit.py')),str(p),'--keys',str(k)]
   z=subprocess.run(cmd,capture_output=True,text=True);self.assertEqual(z.returncode,0,z.stderr);self.assertEqual(json.loads(z.stdout),audit(v,KEYS));self.assertEqual(p.read_bytes(),before);self.assertNotIn(KEYS['A'].hex(),z.stdout)
   p.write_text('{"version":1,"version":1}');z=subprocess.run(cmd,capture_output=True,text=True);self.assertEqual(z.returncode,2);self.assertEqual(z.stdout,'')
  for s in ('{"nested":{"a":1,"a":2}}','{"x":NaN}','{"x":1e1000}'):
   with self.assertRaises(ValueError):parse_json(s)
 def test_missing_decision_and_card_never_credit(self):
  b=Builder();c=public_card();b.chain(c);b.data['decisions']=[]
  r=audit(b.data,KEYS);self.assertIn('signed_decision_missing',r['links'][0]['gaps']);self.assertEqual(r['unique_semantic_credit_count'],0)
  b=Builder();b.offer(c);b.data['cards']=[]
  r=audit(b.data,KEYS);self.assertIn('card_missing',r['links'][0]['gaps']);self.assertEqual(r['unique_semantic_credit_count'],0)
 def test_repeated_semantic_content_across_recipients_not_new_global_credit(self):
  b=Builder();c=public_card();b.chain(c,'o1',recipient='B');b.chain(c,'o2',recipient='C')
  r=audit(b.data,KEYS);self.assertEqual(r['unique_semantic_credit_count'],1);self.assertEqual(r['duplicate_semantic_link_count'],1)
  self.assertEqual(r['distinct_recipient_semantic_link_count'],2)
 def test_unauthenticated_and_unsupported_actor_keys(self):
  b=Builder();b.chain(public_card())
  wrong=dict(KEYS);wrong['A']=b'x'*32
  with self.assertRaises(ValueError):audit(b.data,wrong)
  wrong=dict(KEYS);wrong['A']=KEYS['B']
  with self.assertRaises(ValueError):audit(b.data,wrong)
 def test_offer_fact_scope_and_wrong_verdict_artifact(self):
  b=Builder();c=public_card();b.data['cards']=[c];cid=v2.digest(c);b.emit('A','offer','o1',fact='failure-card:bad',evidence_sha256=cid,recipients=['B'])
  with self.assertRaises(ValueError):audit(b.data,KEYS)
  b=Builder();b.offer(c);b.emit('B','receipt','r1',offer='o1');art=b.blob(b'a');b.emit('B','disposition','d1',receipt='r1',artifact_sha256=art,outcome='adopted',reason='literal')
  b.emit('V','verdict','v1',disposition='d1',artifact_sha256=h('other'),passed=True,evidence_sha256=b.blob(b'verdict'))
  with self.assertRaises(ValueError):audit(b.data,KEYS)
 def test_normal_offers_allowed_counted_separately(self):
  b=Builder();b.emit('A','offer','ordinary',fact='ordinary learning',evidence_sha256=h('ordinary source'),recipients=['B'])
  b.emit('B','receipt','ordinary-receipt',offer='ordinary')
  r=audit(b.data,KEYS);self.assertEqual(r['nonfailure_offer_count'],1);self.assertEqual(r['nonfailure_recipient_obligations'],1);self.assertEqual(r['links'],[])
 def test_empty_blob_and_oversized_key_and_exact_replay_rejected(self):
  b=Builder();b.chain(public_card());b.data['blobs'][h(b'')]=''
  with self.assertRaises(ValueError):audit(b.data,KEYS)
  b=Builder();b.chain(public_card());k=dict(KEYS);k['A']=b'X'*129
  with self.assertRaises(ValueError):audit(b.data,k)
  b=Builder();b.chain(public_card());b.data['envelopes'].append(copy.deepcopy(b.data['envelopes'][0]))
  with self.assertRaisesRegex(ValueError,'duplicate signed envelope'):audit(b.data,KEYS)
if __name__=='__main__':unittest.main()
