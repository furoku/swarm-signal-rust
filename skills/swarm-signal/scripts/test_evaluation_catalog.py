import copy,json,subprocess,sys,tempfile,unittest
from pathlib import Path
from evaluation_catalog import evaluate,parse_catalog,canonical_hash
def h(n):return format(n,'064x')
def fixture():
 def case(i,kind,split='development',difficulty='hard'):
  executable=kind=='synthetic_executable'
  return dict(id=f'c{i}',classification=kind,split=split,task_sha256=h(i*10+1),input_sha256=h(i*10+2),evaluator_sha256=h(90),artifact_sha256=h(i*10+3) if executable else None,difficulty=dict(level=difficulty,rubric_sha256=h(100),evidence_sha256=h(i*10+4)),provenance_sha256=h(i*10+5) if kind=='real_task' else None,reproducibility=dict(contract_sha256=h(101),evidence_sha256=h(i*10+6)) if executable else None,evaluator=dict(status='AVAILABLE' if executable else 'UNVERIFIED',reason=None if executable else 'not independently available'),holdout=dict(isolation='UNVERIFIED',reason='not established') if split=='holdout' else None)
 cases=[case(1,'synthetic_executable',difficulty='easy'),case(2,'abstract_semantic'),case(3,'real_task','holdout')]
 cond=dict(model=dict(status='UNKNOWN',version=None,sha256=None),tools=dict(status='KNOWN',permission_sha256=h(103),scope='local only'),metric=dict(name='pass fraction',contract_sha256=h(90),denominator='all planned cells'),conditions_sha256=h(104),budget=dict(status='UNKNOWN',contract_sha256=None))
 return dict(schema='swarm-signal.evaluation-catalog.v1',version=1,disclosed_input_sha256=[h(12),h(22)],cases=cases,groups=[dict(id='g1',conditions=cond,expected_case_ids=['c1','c2','c3'])],observations=[])
def bind(f):
 d=canonical_hash({k:v for k,v in f.items() if k!='observations'})
 for o in f['observations']:o['catalog_sha256']=d
 return f
class Tests(unittest.TestCase):
 def test_planned_counts_no_results_and_hash(self):
  x=evaluate(fixture())
  self.assertEqual(x['groups'][0]['expected'],3);self.assertEqual(x['groups'][0]['measured'],0)
  self.assertEqual(x['groups'][0]['pending'],3)
  self.assertFalse(x['groups'][0]['complete_measured'])
  self.assertEqual(x['catalog_sha256'],evaluate(fixture())['catalog_sha256'])
  self.assertFalse(x['authority_verified']);self.assertFalse(x['blind_holdout_verified'])
 def test_abstract_never_measured(self):
  f=fixture();f['observations']=[dict(group_id='g1',case_id='c2',status='MEASURED',outcome='success',evidence_sha256=h(120),reason=None)];bind(f)
  with self.assertRaises(ValueError):evaluate(f)
 def test_measured_explicit_evidence_and_missing_not_failure(self):
  f=fixture();f['observations']=[dict(group_id='g1',case_id='c1',status='MEASURED',outcome='timeout',evidence_sha256=h(120),reason=None)];bind(f)
  x=evaluate(f);g=x['groups'][0]
  self.assertEqual((g['measured'],g['pending'],g['timeouts'],g['failures']),(1,2,1,0));self.assertEqual(g['successes'],0)
  self.assertEqual(x['catalog_sha256'],evaluate(fixture())['catalog_sha256'])
  f['observations'][0]['evidence_sha256']=None
  with self.assertRaises(ValueError):evaluate(f)
 def test_unknown_outcome_no_evidence(self):
  f=fixture();f['observations']=[dict(group_id='g1',case_id='c1',status='UNKNOWN',outcome=None,evidence_sha256=None,reason='no run evidence')];bind(f)
  self.assertEqual(evaluate(f)['groups'][0]['unknown'],1)
  f['observations'][0]['outcome']='failure'
  with self.assertRaises(ValueError):evaluate(f)
 def test_duplicate_id_and_cross_split_input(self):
  for mutate in (lambda f:f['cases'].append(copy.deepcopy(f['cases'][0])),lambda f:f['cases'][2].update(input_sha256=f['cases'][0]['input_sha256']),lambda f:f['cases'][2].update(task_sha256=f['cases'][0]['task_sha256']),lambda f:f['disclosed_input_sha256'].append(f['cases'][2]['input_sha256'])):
   f=fixture();mutate(f)
   with self.assertRaises(ValueError):evaluate(f)
 def test_coverage_exact_and_observation_duplicates(self):
  f=fixture();f['groups'][0]['expected_case_ids'].pop()
  with self.assertRaises(ValueError):evaluate(f)
  f=fixture();r=dict(group_id='g1',case_id='c1',status='NOT_RUN',outcome=None,evidence_sha256=None,reason='planned');f['observations']=[r,r];bind(f)
  with self.assertRaises(ValueError):evaluate(f)
 def test_evaluator_unavailable_not_measured(self):
  f=fixture();f['observations']=[dict(group_id='g1',case_id='c3',status='MEASURED',outcome='success',evidence_sha256=h(120),reason=None)];bind(f)
  with self.assertRaises(ValueError):evaluate(f)
 def test_malformed_duplicate_bool_unknown_schema(self):
  for raw in ('{"version":1,"version":2}', '{"x":{"y":1,"y":2}}','{"n":1e999}','{"n":999999999999999999999999999999999999999999999999999}', '['*40+'0'+']'*40):
   with self.assertRaises(ValueError):parse_catalog(raw)
  f=fixture();f['version']=True
  with self.assertRaises(ValueError):evaluate(f)
  f=fixture();f['fake']=1
  with self.assertRaises(ValueError):evaluate(f)
 def test_tool_model_identity_and_unverified_holdout(self):
  f=fixture();f['groups'][0]['conditions']['model'].update(status='KNOWN')
  with self.assertRaises(ValueError):evaluate(f)
  f=fixture();f['cases'][2]['holdout']['isolation']='BLIND'
  with self.assertRaises(ValueError):evaluate(f)
 def test_cli_pure(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'fixture.json';p.write_text(json.dumps(fixture()));before=p.read_bytes()
   z=subprocess.run([sys.executable,'-B',str(Path(__file__).with_name('evaluation_catalog.py')),str(p)],capture_output=True,text=True)
   self.assertEqual(z.returncode,0,z.stderr);self.assertEqual(json.loads(z.stdout)['groups'][0]['expected'],3);self.assertEqual(before,p.read_bytes())
 def test_missing_distinct_from_explicit_not_run_pending(self):
  f=fixture();r=dict(group_id='g1',case_id='c1',status='NOT_RUN',outcome=None,evidence_sha256=None,reason='planned explicitly')
  f['observations']=[r];bind(f)
  x=evaluate(f);g=x['groups'][0];self.assertEqual((g['missing'],g['not_run'],g['unknown'],g['pending']),(2,1,0,3))
 def test_observation_stale_catalog_replay(self):
  f=fixture();r=dict(group_id='g1',case_id='c1',status='MEASURED',outcome='success',evidence_sha256=h(121),reason=None,catalog_sha256=canonical_hash({k:v for k,v in f.items() if k!='observations'}))
  f['observations']=[r];self.assertEqual(evaluate(f)['groups'][0]['measured'],1)
  f['cases'][0]['input_sha256']=h(999)
  with self.assertRaises(ValueError):evaluate(f)
 def test_f012_disclosed_dev_content_digest_inventory(self):
  f=fixture();dev=f['cases'][0];cond=f['groups'][0]['conditions']
  forbidden=[dev['task_sha256'],dev['input_sha256'],dev['artifact_sha256'],dev['evaluator_sha256'],dev['difficulty']['rubric_sha256'],dev['difficulty']['evidence_sha256'],dev['reproducibility']['contract_sha256'],dev['reproducibility']['evidence_sha256'],cond['metric']['contract_sha256'],cond['conditions_sha256'],cond['tools']['permission_sha256']]
  # Common evaluator contract itself remains legal across dev/holdout.
  self.assertEqual(evaluate(f)['groups'][0]['expected'],3)
  for sha in forbidden:
   for k in ('task_sha256','input_sha256','artifact_sha256'):
    bad=copy.deepcopy(f);bad['cases'][2][k]=sha
    with self.subTest(sha=sha,key=k),self.assertRaises(ValueError):evaluate(bad)
 def test_f012_development_provenance_digest_collision(self):
  f=fixture();dev=f['cases'][0]
  dev.update(classification='real_task',provenance_sha256=h(777),reproducibility=None)
  f['cases'][2]['input_sha256']=h(777)
  with self.assertRaises(ValueError):evaluate(f)
 def test_complete_claimed_coverage_never_verified_completion(self):
  f=fixture();f['cases']=f['cases'][:1];f['groups'][0]['expected_case_ids']=['c1']
  f['observations']=[dict(group_id='g1',case_id='c1',status='MEASURED',outcome='success',evidence_sha256=h(999),reason=None)];bind(f)
  x=evaluate(f);g=x['groups'][0]
  self.assertEqual(g['claimed_measured'],1);self.assertEqual(g['verified_measured'],0)
  self.assertTrue(g['complete_claimed_measurement_coverage']);self.assertFalse(g['complete_measured'])
  self.assertFalse(g['complete_verified_measurement']);self.assertFalse(x['actual_execution_verified'])
  self.assertEqual(g['measurement_basis'],'CALLER_ASSERTED_ONLY')
  self.assertFalse(g['cells'][0]['execution_verified'])
 def test_disclosed_development_observation_evidence_collision(self):
  f=fixture();f['cases'][2]['input_sha256']=h(776)
  f['observations']=[dict(group_id='g1',case_id='c1',status='MEASURED',outcome='success',evidence_sha256=h(776),reason=None)];bind(f)
  with self.assertRaises(ValueError):evaluate(f)
if __name__=='__main__':unittest.main()
