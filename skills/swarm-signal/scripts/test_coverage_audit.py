import copy,json,subprocess,sys,tempfile,unittest
from pathlib import Path
import real_trial_plan as plan
import usage_receipts as usage
from test_real_trial_plan import demo as base_plan,h
from test_usage_receipts import expected,receipt,count
from coverage_audit import audit,parse_json

def fixture(kind='real'):
 p=base_plan();p['kind']=kind;p['seeds']=[1];p['lane_counts']=[2];p['lane_ids']=p['lane_ids'][:2]
 p['capacity'].update(planned_max=2,verified_real_max=2 if kind=='real' else None,evidence_sha256=h(23) if kind=='real' else None)
 for axis in ('fixed_total','per_lane'):p['budgets'][axis]['resource']='tokens' if kind=='real' else 'evaluations'
 p['budgets']['fixed_total']['limit']=360
 return dict(version=1,plan=p,trials=[])
def measurement(v,known=True):return dict(value=v if known else None,evidence_sha256=h(909) if known else None,reason=None if known else 'not observed')
def terminal(p,cell,number=1):
 run=h(5000+number)
 u=dict(version=1,kind=p['kind'],plan_sha256=cell['plan_sha256'],run_sha256=run,expected=[],observations=[],run_timing=dict(clock_id='clock',start_ns=count(0),end_ns=count(70),evidence_sha256=h(333)))
 phases=[(w,'exploration') for w in cell['workers']]+[(p['evaluation']['verifier_id'],'verification')]
 for i,(lane,phase) in enumerate(phases,1):
  e=expected(i,phase);e.update(scope=cell['trial_id'],lane=lane,request_id=f'q{number}-{i}')
  r=receipt(i,clock='clock');r.update(plan_sha256=cell['plan_sha256'],run_sha256=run,measurement_kind='synthetic' if p['kind']=='synthetic' else 'provider_receipt',request_id=e['request_id'],receipt_id=f'r{number}-{i}')
  u['expected'].append(e);u['observations'].append(r)
 return dict(trial_id=cell['trial_id'],plan_sha256=cell['plan_sha256'],run_sha256=run,outcome='failed',outcome_evidence_sha256=h(6000+number),usage=u,model_sha256=p['common']['model_sha256'],tools_sha256=p['common']['tools_sha256'],environment_sha256=p['common']['environment_sha256'],quality=measurement(0),human_interventions=measurement(0),unknown_reason=None)
def pending(cell):
 return dict(trial_id=cell['trial_id'],plan_sha256=cell['plan_sha256'],run_sha256=None,outcome='pending',outcome_evidence_sha256=None,usage=None,model_sha256=None,tools_sha256=None,environment_sha256=None,quality=measurement(None,False),human_interventions=measurement(None,False),unknown_reason='not run')
def cell(p,axis='fixed_total',mode='shared'):return next(c for c in plan.trial_matrix(p) if c['axis']==axis and c['mode']==mode)
def byid(r,tid):return next(x for x in r['trials'] if x['trial_id']==tid)
class Tests(unittest.TestCase):
 def test_missing_pending_and_failed_denominator(self):
  f=fixture();p=f['plan'];matrix=plan.trial_matrix(p);a=terminal(p,matrix[0]);f['trials']=[a,pending(matrix[1])];original=copy.deepcopy(f)
  r=audit(f);self.assertEqual(f,original);self.assertEqual(r['status'],'INCOMPLETE')
  self.assertEqual((r['overall']['expected'],r['overall']['terminal'],r['overall']['failed'],r['overall']['pending'],r['overall']['missing']),(len(matrix),1,1,1,len(matrix)-2))
  self.assertFalse(r['comparison_certified']);self.assertEqual(byid(r,a['trial_id'])['quality']['value'],0)
  self.assertEqual(byid(r,matrix[-1]['trial_id'])['outcome'],None)
 def test_complete_declared_never_certified(self):
  f=fixture();p=f['plan'];f['trials']=[terminal(p,c,i) for i,c in enumerate(plan.trial_matrix(p),1)]
  r=audit(f);self.assertEqual(r['status'],'COMPLETE_DECLARED_UNVERIFIED');self.assertFalse(r['comparison_certified'])
  self.assertEqual(r['overall']['terminal'],r['overall']['expected']);self.assertEqual(r['overall']['unknown'],0)
  self.assertFalse(r['verification_certified'])
 def test_plan_run_duplicate_and_scope_mismatch(self):
  for mutate in (lambda f:f['trials'][0].update(plan_sha256=h(999)),lambda f:f['trials'][0]['usage'].update(run_sha256=h(99)),lambda f:f['trials'][0]['usage']['expected'][0].update(scope='foreign'),lambda f:f['trials'].append(copy.deepcopy(f['trials'][0])),lambda f:f['trials'][0].update(trial_id=h(111)),lambda f:f['trials'][0]['usage'].update(kind='synthetic')):
   f=fixture();f['trials']=[terminal(f['plan'],cell(f['plan']))];mutate(f)
   with self.assertRaises(ValueError):audit(f)
 def test_duplicate_runs_across_distinct_trials(self):
  f=fixture();p=f['plan'];cells=plan.trial_matrix(p);f['trials']=[terminal(p,cells[0],1),terminal(p,cells[1],1)]
  with self.assertRaises(ValueError):audit(f)
 def test_f016_cross_trial_request_receipt_identity(self):
  for field in ('request_id','receipt_id'):
   f=fixture();p=f['plan'];cs=plan.trial_matrix(p);a=terminal(p,cs[0],1);b=terminal(p,cs[1],2)
   old=a['usage']['observations'][0][field];b['usage']['observations'][0][field]=old
   if field=='request_id':b['usage']['expected'][0][field]=old
   self.assertTrue(usage.aggregate(a['usage']) and usage.aggregate(b['usage']))
   f['trials']=[a,b]
   with self.assertRaises(ValueError):audit(f)
   b['usage']['expected'][0]['provider']='other-provider'
   self.assertEqual(audit(f)['overall']['terminal'],2)
 def test_phase_lane_roles(self):
  for phase,lane in [('exploration','stranger'),('verification','worker-0'),('coordination','judge')]:
   f=fixture();p=f['plan'];a=terminal(p,cell(p));a['usage']['expected'][0].update(phase=phase,lane=lane);f['trials']=[a]
   with self.assertRaises(ValueError):audit(f)
 def test_missed_planned_lane_and_verification_gaps(self):
  f=fixture();p=f['plan'];c=cell(p);a=terminal(p,c);a['usage']['expected']=a['usage']['expected'][:1];a['usage']['observations']=a['usage']['observations'][:1];f['trials']=[a]
  r=byid(audit(f),c['trial_id']);self.assertEqual(r['missing_exploration_lanes'],[c['workers'][1]]);self.assertTrue(r['verification_phase_missing']);self.assertEqual(r['budget']['status'],'UNKNOWN')
  self.assertIsNone(r['usage_totals']['total_tokens']['actual_total'])
 def test_budget_exact_and_no_false_compliance(self):
  f=fixture();p=f['plan'];c=cell(p);a=terminal(p,c);f['trials']=[a]
  r=byid(audit(f),c['trial_id']);self.assertEqual(r['budget']['status'],'WITHIN_DECLARED');self.assertFalse(r['budget']['policy_compliance_verified'])
  a['usage']['observations'][0]['tokens']['output_total']=count(21);a['usage']['observations'][0]['tokens']['total_tokens']=count(121)
  self.assertEqual(byid(audit(f),c['trial_id'])['budget']['status'],'EXCEEDS')
  c=cell(p,'fixed_time');a=terminal(p,c);f['trials']=[a]
  self.assertEqual(byid(audit(f),c['trial_id'])['budget']['status'],'WITHIN_DECLARED')
  a['usage']['observations'][0]['timing']['clock_id']='other-clock'
  self.assertEqual(byid(audit(f),c['trial_id'])['budget']['status'],'UNKNOWN')
 def test_missing_unknown_zero_and_pending_restrictions(self):
  f=fixture();p=f['plan'];c=cell(p);a=terminal(p,c);a.update(usage=None,model_sha256=None,unknown_reason='telemetry absent');f['trials']=[a]
  r=byid(audit(f),c['trial_id']);self.assertEqual(r['quality']['value'],0);self.assertIsNone(r['usage_report']);self.assertTrue(r['measurement_gaps'])
  a['unknown_reason']=None
  with self.assertRaises(ValueError):audit(f)
  f['trials']=[pending(c)];f['trials'][0]['quality']=measurement(0)
  with self.assertRaises(ValueError):audit(f)
 def test_unknown_ids_and_partial_totals(self):
  f=fixture();p=f['plan'];c=cell(p);a=terminal(p,c);a['usage']['expected'][0]['request_id']=None;a['usage']['observations'][0].update(request_id=None,receipt_id=None);a['usage']['observations'].pop();f['trials']=[a]
  r=byid(audit(f),c['trial_id']);self.assertIn('unknown_provider_request_id',r['measurement_gaps']);self.assertIn('unknown_provider_receipt_id',r['measurement_gaps'])
  self.assertIsNone(r['usage_totals']['total_tokens']['actual_total']);self.assertGreater(r['usage_totals']['total_tokens']['known_subtotal_lower_bound'],0)
 def test_raw_strict_and_cli(self):
  for raw in ('{"version":1,"version":2}','{"x":{"a":1,"a":2}}','{"x":NaN}','{"x":1e999}','{"x":9223372036854775808}'):
   with self.assertRaises(ValueError):parse_json(raw)
  f=fixture();f['version']=True
  with self.assertRaises(ValueError):audit(f)
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/'x.json';f=fixture('synthetic');p.write_text(json.dumps(f));before=p.read_bytes()
   cmd=[sys.executable,'-B',str(Path(__file__).with_name('coverage_audit.py')),str(p)]
   result=subprocess.run(cmd,capture_output=True,text=True);self.assertEqual(result.returncode,0,result.stderr);self.assertEqual(json.loads(result.stdout),audit(f));self.assertEqual(before,p.read_bytes())
   p.write_text('{"version":1,"version":1}');result=subprocess.run(cmd,capture_output=True,text=True);self.assertEqual(result.returncode,2);self.assertEqual(result.stdout,'')
 def test_wall_ns_exact_threshold_and_no_rounding(self):
  f=fixture();p=f['plan'];p['budgets']['fixed_time']['limit']=1;c=cell(p,'fixed_time');a=terminal(p,c);f['trials']=[a]
  a['usage']['run_timing']['end_ns']=count(1_000_000)
  self.assertEqual(byid(audit(f),c['trial_id'])['budget']['status'],'WITHIN_DECLARED')
  a['usage']['run_timing']['end_ns']=count(1_000_001)
  self.assertEqual(byid(audit(f),c['trial_id'])['budget']['status'],'EXCEEDS')
 def test_known_zero_bound_vs_no_contributor(self):
  f=fixture();p=f['plan'];c=cell(p);a=terminal(p,c);f['trials']=[a]
  for o in a['usage']['observations']:
   o['tokens']={k:count(0) for k in o['tokens']};o['cost']['minor_units']=0
  r=audit(f);self.assertEqual(byid(r,c['trial_id'])['usage_totals']['total_tokens']['actual_total'],0)
  self.assertEqual(r['overall']['usage_totals']['total_tokens']['known_subtotal_lower_bound'],0)
  self.assertIsNone(r['overall']['usage_totals']['total_tokens']['actual_total'])
  f['trials']=[];self.assertIsNone(audit(f)['overall']['usage_totals']['total_tokens']['known_subtotal_lower_bound'])
 def test_usage_expected_retry_legitimate_and_no_double_sum(self):
  f=fixture();p=f['plan'];c=cell(p);a=terminal(p,c);u=a['usage']
  e=copy.deepcopy(u['expected'][0]);e.update(attempt_id='retry-a1',retry=1,retry_of='a1',request_id='retry-q')
  o=copy.deepcopy(u['observations'][0]);o.update(attempt_id='retry-a1',receipt_id='retry-r',request_id='retry-q')
  u['expected'].append(e);u['observations']+= [o,copy.deepcopy(o)];f['trials']=[a]
  r=byid(audit(f),c['trial_id']);self.assertEqual(r['usage_report']['overall']['terminal'],4);self.assertEqual(r['usage_totals']['total_tokens']['actual_total'],480)
if __name__=='__main__':unittest.main()
