import copy,hashlib,json,subprocess,sys,tempfile,unittest
from pathlib import Path
import public_failure_card as public
from failure_card_v2 import audit,parse_json,public_scope,public_card,digest
def h(n):return f'{n:064x}'
def declared(scope,classification='COUNTEREXAMPLE',obs=None,expected=None,reason=None):
 return dict(version=2,scope=copy.deepcopy(scope),classification=classification,observation_sha256=obs or h(10),expected_sha256=expected or h(11),evidence_sha256=h(12),reproduction=dict(kind='DECLARED',method=None,fixture=None,criterion=None,evidence_hex=None,steps_sha256=h(13)),confidence='ASSERTED',reason=reason)
def unknown(scope):
 return dict(version=2,scope=copy.deepcopy(scope),classification='UNKNOWN',observation_sha256=None,expected_sha256=None,evidence_sha256=None,reproduction=dict(kind='NONE',method=None,fixture=None,criterion=None,evidence_hex=None,steps_sha256=None),confidence='UNKNOWN',reason='not observed')
def report(cards,target=None):return audit(dict(version=2,cards=cards,target=target))
def fixture(method='python-structural-equality',name='nested-bool-number'):return public_card(method,name,public.CRITERION)
class Tests(unittest.TestCase):
 def test_six_actual_builtin_replays(self):
  cards=[]
  for method in public.METHODS:
   for name in public.FIXTURES:
    card=fixture(method,name);cards.append(card)
    d,b=public.observe(method,name)
    self.assertEqual(card['evidence_sha256'],d);self.assertEqual(card['reproduction']['evidence_hex'],b.hex())
    result=report([card],card['scope']);self.assertEqual(result['confirmed_count'],1)
    self.assertEqual(result['advice'],'AVOID_EXACT_REPEAT_ADVISORY' if method=='python-structural-equality' else 'EXPLORE')
    self.assertFalse(result['automatic_stop_allowed'])
  result=report(cards);self.assertEqual((result['confirmed_failure_count'],result['confirmed_pass_count']),(3,3))
  self.assertEqual(result['advice'],'NO_TARGET');self.assertFalse(result['comparison_certified'])
 def test_exact_scope_binding_all_fields(self):
  original=fixture()
  for field in ('task_sha256','input_sha256','method_sha256','criterion_sha256','environment_sha256','method_id','conditions'):
   c=copy.deepcopy(original);c['scope'][field]={'fixture':'nested-bool-number','extra':'different'} if field=='conditions' else 'other-method' if field=='method_id' else h(999)
   with self.subTest(field=field),self.assertRaises(ValueError):report([c])
   # Valid source card must not advise on another valid target scope.
   r=report([original],c['scope']);self.assertEqual(r['matching_count'],0);self.assertEqual(r['advice'],'EXPLORE')
 def test_forged_bytes_and_mismatched_reclassification(self):
  for mutate in (
   lambda c:c['reproduction'].update(evidence_hex='00'),
   lambda c:c.update(evidence_sha256=h(99)),
   lambda c:c.update(classification='PASS'),
   lambda c:c.update(observation_sha256=h(99)),
   lambda c:c.update(expected_sha256=h(99)),
   lambda c:c['reproduction'].update(steps_sha256=h(99)),
   lambda c:c['reproduction'].update(method='arbitrary-command'),
   lambda c:c['reproduction'].update(criterion='other'),
   lambda c:c['reproduction'].update(fixture='nested-int-float')):
   c=fixture();mutate(c)
   with self.assertRaises(ValueError):report([c])
  c=fixture();v=json.loads(bytes.fromhex(c['reproduction']['evidence_hex']));v['observed_equal']=False;body=public.canonical(v)
  c['reproduction']['evidence_hex']=body.hex();c['evidence_sha256']=hashlib.sha256(body).hexdigest()
  with self.assertRaises(ValueError):report([c])
 def test_generic_no_auto_exclusion(self):
  scope=fixture()['scope']
  for cls in ('COUNTEREXAMPLE','CONDITIONAL_FAILURE','SLOW','PASS'):
   c=declared(scope,cls)
   r=report([c],scope)
   self.assertIn(r['advice'],('EXPLORE','RETEST'));self.assertEqual(r['confirmed_count'],0)
   self.assertEqual(r['cards'][0]['proof_basis'],'ASSERTED_UNVERIFIED')
  r=report([unknown(scope)],scope);self.assertIn(r['advice'],('EXPLORE','RETEST'));self.assertEqual(r['confirmed_count'],0)
 def test_conflict_preserve_all_exact_evidence(self):
  c=fixture();d=declared(c['scope'],'PASS',obs=c['expected_sha256'],expected=c['expected_sha256'])
  result=report([c,d],c['scope']);self.assertEqual(result['advice'],'CONFLICT_RETEST');self.assertEqual(result['unique_count'],2);self.assertEqual(result['confirmed_count'],1)
  result=report([c,declared(c['scope'],'COUNTEREXAMPLE')],c['scope']);self.assertEqual(result['advice'],'CONFLICT_RETEST')
  same=declared(c['scope'],obs=c['observation_sha256'],expected=c['expected_sha256'])
  result=report([c,same],c['scope']);self.assertEqual(result['advice'],'AVOID_EXACT_REPEAT_ADVISORY')
 def test_dedup_canonical_and_variants(self):
  c=fixture();d=copy.deepcopy(c);d['reason']='another observer explanation'
  key_order=dict(reversed(list(c.items())))
  r=report([c,key_order,d],c['scope'])
  self.assertEqual((r['submitted_count'],r['unique_count'],r['duplicate_count'],r['matching_count']),(3,2,1,2))
  self.assertEqual(len(set(r['unique_card_ids'])),2);self.assertEqual(r['confirmed_count'],2)
 def test_unknown_and_declared_shape_rejected(self):
  scope=fixture()['scope']
  for mutate in (lambda c:c.update(observation_sha256=h(1)),lambda c:c.update(confidence='ASSERTED'),lambda c:c.update(reason=None),lambda c:c['reproduction'].update(steps_sha256=h(5))):
   c=unknown(scope);mutate(c)
   with self.assertRaises(ValueError):report([c])
  for mutate in (lambda c:c.update(expected_sha256=c['observation_sha256']),lambda c:c['reproduction'].update(method='shell'),lambda c:c['reproduction'].update(evidence_hex='00'),lambda c:c['reproduction'].update(steps_sha256=None),lambda c:c.update(evidence_sha256='0'*64),lambda c:c.update(version=True)):
   c=declared(scope);mutate(c)
   with self.assertRaises(ValueError):report([c])
 def test_duplicate_raw_bounds_and_exact_fields(self):
  for raw in ('{"version":2,"version":2}','{"a":{"b":1,"b":2}}','{"x":NaN}','{"x":1e900}','['*40+'0'+']'*40):
   with self.assertRaises(ValueError):parse_json(raw)
  c=fixture();c['scope']['conditions']={str(i):'x' for i in range(17)}
  with self.assertRaises(ValueError):report([c])
  c=fixture();c['extra']='bad'
  with self.assertRaises(ValueError):report([c])
 def test_cli_input_unchanged(self):
  c=fixture();v=dict(version=2,cards=[c],target=c['scope']);before=copy.deepcopy(v);r=audit(v);self.assertEqual(v,before)
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'input.json';p.write_text(json.dumps(v));raw=p.read_bytes()
   cmd=[sys.executable,'-B',str(Path(__file__).with_name('failure_card_v2.py')),str(p)]
   z=subprocess.run(cmd,capture_output=True,text=True);self.assertEqual(z.returncode,0,z.stderr);self.assertEqual(json.loads(z.stdout),r);self.assertEqual(p.read_bytes(),raw)
   p.write_text('{"version":2,"version":2}');z=subprocess.run(cmd,capture_output=True,text=True);self.assertEqual(z.returncode,2);self.assertEqual(z.stdout,'')
 def test_f018_arbitrary_signed_text_digest_no_replay(self):
  c=fixture();d=declared(c['scope'],obs=c['observation_sha256'],expected=c['expected_sha256'])
  d['evidence_sha256']=hashlib.sha256(b'arbitrary declared text, not independently replayed').hexdigest()
  r=report([d],c['scope']);self.assertEqual(r['confirmed_count'],0)
  self.assertEqual(r['cards'][0]['proof_basis'],'ASSERTED_UNVERIFIED')
  self.assertNotEqual(r['advice'],'AVOID_EXACT_REPEAT_ADVISORY')
 def test_public_bytes_strict_hex_and_limits(self):
  for bad in ('','f','AA','0g','00'*2049):
   c=fixture();c['reproduction']['evidence_hex']=bad
   with self.subTest(bad=bad[:10]),self.assertRaises(ValueError):report([c])
  c=fixture();c['scope']['conditions']['fixture']='nested-bool-number '
  with self.assertRaises(ValueError):report([c])
 def test_generic_scope_variants_and_no_target(self):
  scope=fixture()['scope'];a=declared(scope,reason='first');b=copy.deepcopy(a);b['scope']['conditions']['additional']='condition'
  r=report([a,b],scope);self.assertEqual(r['matching_count'],1);self.assertEqual(r['nonmatching_count'],1);self.assertNotEqual(r['advice'],'AVOID_EXACT_REPEAT_ADVISORY')
  r=report([a,b]);self.assertEqual(r['advice'],'NO_TARGET');self.assertEqual(r['matching_count'],0)
if __name__=='__main__':unittest.main()
