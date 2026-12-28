import copy,hashlib,json,subprocess,sys,tempfile,unittest
from pathlib import Path
from exploration_floor import plan,parse_json
def h(i):return hashlib.sha256(str(i).encode()).hexdigest()
def fixture():
 return dict(version=1,budget=dict(total_units=12,wall_ms=40,cost_minor_units=20,currency='JPY',cost_unknown_reason=None),unit_wall_ms=10,max_parallel=3,
 lanes=[dict(lane_id=f'L{i}',hypothesis_sha256=h(i),minimum_units=n,score=s,cost_per_unit_minor=1,cost_unknown_reason=None,hold=None) for i,(n,s) in enumerate(((4,100),(2,-20),(2,0),(1,-999)))])
class Tests(unittest.TestCase):
 def test_floor_protects_lowest_score(self):
  f=fixture();before=copy.deepcopy(f);r=plan(f);self.assertEqual(f,before);self.assertEqual(r['status'],'FEASIBLE_DECLARED_PLAN')
  self.assertEqual(r['required_units'],9);self.assertEqual(r['scheduled_floor_units'],9)
  counts={x['lane_id']:0 for x in f['lanes']}
  for t in r['schedule']:
   self.assertLessEqual(len(t['lanes']),3);self.assertEqual(len(set(t['lanes'])),len(t['lanes']))
   for a in t['lanes']:counts[a]+=1
  self.assertEqual(counts,{x['lane_id']:x['minimum_units'] for x in f['lanes']})
  f['lanes'][-1]['score']=999999
  self.assertEqual(plan(f)['schedule'],r['schedule'])
  self.assertFalse(r['automatic_stop_allowed']);self.assertFalse(r['execution_verified'])
 def test_insufficient_units_wall_cost_no_remove(self):
  for key,value,deficit in [('total_units',8,'units'),('wall_ms',39,'wall_ms'),('cost_minor_units',8,'cost_minor_units')]:
   f=fixture();f['budget'][key]=value;r=plan(f)
   self.assertEqual(r['status'],'INFEASIBLE_DECLARED_BUDGET');self.assertGreater(r['deficits'][deficit],0)
   self.assertEqual(r['schedule'],[]);self.assertEqual(r['required_lanes'],4);self.assertEqual(r['required_units'],9)
   self.assertEqual([x['minimum_units'] for x in r['lanes']],[4,2,2,1]);self.assertEqual(r['unscheduled_floor_units'],9)
 def test_held_lane_floor_reserved_not_eliminated(self):
  f=fixture();f['lanes'][-1]['hold']=dict(kind='SAFETY',evidence_sha256=h('safety'),reason='explicit isolated risk')
  r=plan(f);self.assertEqual(r['status'],'HOLD_PENDING');self.assertEqual(r['held_floor_units'],1);self.assertEqual(r['scheduled_floor_units'],9)
  self.assertEqual(r['executable_proposal_units'],8)
  self.assertEqual(sum('L3' in t['held_lanes'] for t in r['schedule']),1)
  self.assertEqual(r['required_units'],9)
  f['lanes'][-1]['hold']['kind']='LOW_SCORE'
  with self.assertRaises(ValueError):plan(f)
 def test_unknown_cost_not_zero(self):
  f=fixture();f['lanes'][-1].update(cost_per_unit_minor=None,cost_unknown_reason='provider not observed')
  r=plan(f);self.assertEqual(r['status'],'CONDITIONAL_UNKNOWN_COST');self.assertIsNone(r['required_cost_minor_units']);self.assertEqual(r['known_cost_lower_bound_minor_units'],8)
  f['budget']['cost_minor_units']=7
  self.assertEqual(plan(f)['status'],'INFEASIBLE_DECLARED_BUDGET')
  f=fixture();f['budget'].update(cost_minor_units=None,cost_unknown_reason='cap unknown',currency=None)
  self.assertEqual(plan(f)['status'],'CONDITIONAL_UNKNOWN_COST')
 def test_exact_capacity_bound_nonpreemptive_one_per_lane(self):
  f=fixture();f['budget']['wall_ms']=30;f['max_parallel']=100
  r=plan(f);self.assertEqual(r['status'],'INFEASIBLE_DECLARED_BUDGET');self.assertEqual(r['minimum_wall_ms'],40)
 def test_exhaustive_small_schedule(self):
  import itertools
  for counts in itertools.product(range(1,4),repeat=4):
   for cap in (1,2,3,4):
    f=fixture();f['max_parallel']=cap
    for lane,n in zip(f['lanes'],counts):lane['minimum_units']=n
    ticks=max(max(counts),(sum(counts)+cap-1)//cap);f['budget']['wall_ms']=ticks*10;f['budget']['total_units']=sum(counts)
    r=plan(f);self.assertEqual(r['status'],'FEASIBLE_DECLARED_PLAN')
    self.assertEqual(r['scheduled_floor_units'],sum(counts));self.assertLessEqual(len(r['schedule']),ticks)
 def test_invalid_and_raw(self):
  for mut in (lambda f:f.update(version=True),lambda f:f['lanes'][0].update(minimum_units=0),lambda f:f['lanes'][0].update(minimum_units=True),lambda f:f['lanes'].append(copy.deepcopy(f['lanes'][0])),lambda f:f['budget'].update(cost_minor_units=-1),lambda f:f.update(unit_wall_ms=0),lambda f:f['lanes'][0].update(cost_per_unit_minor=2**63),lambda f:f['lanes'][0].update(hypothesis_sha256='0'*64),lambda f:f['lanes'][0].update(hold={'kind':'EXPLICIT_DEADLINE','reason':'', 'evidence_sha256':h(1)})):
   f=fixture();mut(f)
   with self.assertRaises(ValueError):plan(f)
  for raw in ('{"x":1,"x":2}','{"x":{"a":1,"a":2}}','{"x":NaN}','{"x":1e999}'):
   with self.assertRaises(ValueError):parse_json(raw)
 def test_cli_pure(self):
  f=fixture()
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'input.json';p.write_text(json.dumps(f));before=p.read_bytes()
   cmd=[sys.executable,'-B',str(Path(__file__).with_name('exploration_floor.py')),str(p)]
   z=subprocess.run(cmd,capture_output=True,text=True);self.assertEqual(z.returncode,0,z.stderr);self.assertEqual(json.loads(z.stdout),plan(f));self.assertEqual(before,p.read_bytes())
   p.write_text('{"version":1,"version":1}');z=subprocess.run(cmd,capture_output=True);self.assertEqual(z.returncode,2);self.assertEqual(z.stdout,b'')
if __name__=='__main__':unittest.main()
