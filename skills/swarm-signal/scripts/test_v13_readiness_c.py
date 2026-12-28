import tempfile,unittest,sqlite3,json,hashlib,copy,subprocess,sys
from pathlib import Path
from experiment_harness import ExperimentHarness,_wire,_sha,MODES
PLAN=dict(fixtures=['linear'],seeds=[0,16],lanes=4,total_ops=8,timeout_seconds=5,max_parallel=4,output_cap=128)
class Tests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/'run.db'
  self.h=ExperimentHarness(self.path,PLAN)
 def tearDown(self):self.h.close();self.tmp.cleanup()
 def run_all(self):
  for f in PLAN['fixtures']:
   for s in PLAN['seeds']:
    for m in MODES:self.h.run(m,f,s)
 def test_d_actual_partial_then_complete(self):
  a=self.h.run('shared','linear',16);b=self.h.run('single','linear',0)
  self.assertTrue(a['success']);self.assertFalse(b['success'])
  x=self.h.compare();self.assertEqual(x['readiness'],'NOT_READY');self.assertEqual(x['cohort']['expected'],6);self.assertEqual(x['cohort']['completed'],2);self.assertEqual(len(x['cohort']['pending_ids']),4)
  self.assertEqual(x['modes']['shared']['success_fraction'],1);self.assertEqual(x['modes']['single']['success_fraction'],0);self.assertFalse(x['comparative_claims_allowed'])
  before=self.h._db.execute("SELECT wire,sha256 FROM experiment_trials ORDER BY cursor").fetchall()
  self.run_all();x=self.h.compare();self.assertEqual(x['readiness'],'READY');self.assertEqual(x['cohort']['completed'],6);self.assertEqual(len(x['paired']),2)
  self.assertEqual([x['modes'][m]['success_fraction'] for m in MODES],[.5]*3)
  self.assertEqual(before,self.h._db.execute("SELECT wire,sha256 FROM experiment_trials ORDER BY cursor LIMIT 2").fetchall())
 def test_empty_and_report_pure(self):
  before=self.h._db.execute("SELECT * FROM experiment_manifest").fetchall()
  x=self.h.export_report();y=self.h.export_report();self.assertEqual(x,y);self.assertEqual(x['comparison']['readiness'],'NOT_READY')
  self.assertEqual(x['comparison']['cohort']['completed'],0);self.assertEqual(len(x['comparison']['cohort']['pending_ids']),6)
  self.assertEqual(before,self.h._db.execute("SELECT * FROM experiment_manifest").fetchall())
 def test_full_zero_success_failure_timeout(self):
  with ExperimentHarness(Path(self.tmp.name)/'failed.db',dict(PLAN,fixtures=['empty','fail','stall'],seeds=[0],timeout_seconds=.2)) as h:
   for f in ('empty','fail','stall'):
    for m in MODES:h.run(m,f,0)
   x=h.compare();self.assertEqual(x['readiness'],'READY');self.assertEqual(x['cohort']['completed'],9);self.assertEqual(x['cohort']['solved'],0)
   self.assertTrue(all(x['modes'][m]['success_fraction']==0 for m in MODES));self.assertTrue(all(row['speedup'] is None for row in x['paired']))
   self.assertGreater(x['cohort']['timeouts'],0);self.assertEqual(x['cohort']['nonsuccess'],9)
 def test_tampered_rehash_success_oracle(self):
  r=self.h.run('single','linear',0);r['success']=True;r['outcome']='solved';r['winner']=0;r['artifact_sha256']=_sha({'fixture':'linear','seed':0,'winner':0});r['solution_seconds']=.01
  self.h._db.execute('UPDATE experiment_trials SET wire=?,sha256=?',(_wire(r),_sha(r)))
  with self.assertRaises(ValueError):self.h.compare()
 def test_off_plan_row_rejected(self):
  r=self.h.run('single','linear',0);self.h._db.execute("INSERT INTO experiment_trials(mode,fixture,seed,wire,sha256) VALUES(?,?,?,?,?)",('single','linear',999,_wire(r),_sha(r)))
  with self.assertRaises(ValueError):self.h.compare()
  with self.assertRaises(ValueError):self.h.export_report()
 def test_raw_nested_duplicate_rejected(self):
  r=self.h.run('single','linear',0);wire=_wire(r).replace('"total_ops":8','"total_ops":1,"total_ops":8',1)
  self.h._db.execute('UPDATE experiment_trials SET wire=?,sha256=?',(wire,_sha(r)))
  with self.assertRaises(ValueError):self.h.compare()
 def test_cross_key_legal_wire_replay(self):
  self.h.run('single','linear',0);self.h.run('single','linear',16)
  wire,digest=self.h._db.execute("SELECT wire,sha256 FROM experiment_trials WHERE seed=16").fetchone()
  self.h._db.execute("UPDATE experiment_trials SET wire=?,sha256=? WHERE seed=0",(wire,digest))
  for operation in (lambda:self.h.result('single','linear',0),self.h.compare,self.h.export_report):
   with self.assertRaises(ValueError):operation()
 def test_explicit_unknown_local_clock(self):
  r=self.h.run('single','linear',16);self.assertTrue(r['success']);r['elapsed_seconds']=None;r['solution_seconds']=None
  self.h._db.execute("UPDATE experiment_trials SET wire=?,sha256=?",(_wire(r),_sha(r)))
  x=self.h.compare();self.assertEqual(x['modes']['single']['solved'],1);self.assertIsNone(x['modes']['single']['p50_solution_seconds'])
  self.assertFalse(x['measurement_axes']['local_wall']['comparable'])
 def test_read_only_cli_and_no_missing_file(self):
  self.h.run('single','linear',0);self.h.close()
  before=self.path.read_bytes()
  cli=[sys.executable,'-B',str(Path(__file__).with_name('experiment_harness.py')),'--report']
  z=subprocess.run(cli+[str(self.path)],capture_output=True,text=True)
  self.assertEqual(z.returncode,0,z.stderr);self.assertEqual(json.loads(z.stdout)['comparison']['readiness'],'NOT_READY')
  self.assertEqual(before,self.path.read_bytes())
  missing=Path(self.tmp.name)/'absent';z=subprocess.run(cli+[str(missing)],capture_output=True,text=True)
  self.assertEqual(z.returncode,2);self.assertEqual(z.stdout,'');self.assertFalse(missing.exists())
 def test_f007_semantic_and_scope_corruptions(self):
  r=self.h.run('single','linear',0)
  for name,mutation in (('negative_ops',dict(ops_used=-1)),('wrong_budget',dict(seed_budget=dict(r['seed_budget'],total_ops=9))),('mixed_real',dict(scope='real')),('empty_record',None),('bool_ops',dict(ops_used=True))):
   bad={} if mutation is None else dict(r,**mutation)
   self.h._db.execute('UPDATE experiment_trials SET wire=?,sha256=?',(_wire(bad),_sha(bad)))
   with self.subTest(name=name),self.assertRaises(ValueError):self.h.compare()
  self.h._db.execute('UPDATE experiment_trials SET wire=?,sha256=?',(_wire(r),_sha(r)))
  self.assertEqual(self.h.compare()['cohort']['completed'],1)
 def test_legacy_manifest_preserves_report_without_migration(self):
  r=self.h.run('single','linear',0);r.pop('plan_sha256');legacy=Path(self.tmp.name)/'legacy.db'
  with sqlite3.connect(legacy) as db:
   db.execute("CREATE TABLE experiment_manifest(id INTEGER PRIMARY KEY CHECK(id=1),schema_version INTEGER NOT NULL,wire TEXT NOT NULL,fixtures TEXT NOT NULL)")
   fixtures=self.h._db.execute("SELECT fixtures FROM experiment_manifest").fetchone()[0]
   db.execute("INSERT INTO experiment_manifest VALUES(1,1,?,?)",(_wire(PLAN),fixtures))
   db.execute("CREATE TABLE experiment_trials(cursor INTEGER PRIMARY KEY AUTOINCREMENT,mode TEXT NOT NULL,fixture TEXT NOT NULL,seed INTEGER NOT NULL,wire TEXT NOT NULL,sha256 TEXT NOT NULL,UNIQUE(mode,fixture,seed))")
   db.execute("INSERT INTO experiment_trials(mode,fixture,seed,wire,sha256) VALUES(?,?,?,?,?)",('single','linear',0,_wire(r),_sha(r)))
  before=legacy.read_bytes()
  with ExperimentHarness.open_report(legacy) as h:
   x=h.compare();self.assertEqual(x['manifest_integrity'],'legacy_manifest_canonical_pinned_no_persisted_digest');self.assertEqual(x['cohort']['completed'],1)
   self.assertEqual(x['provenance_status'],'UNBOUND_LEGACY_READ_ONLY')
  self.assertEqual(before,legacy.read_bytes())
 def test_f008_new_anchor_missing_reopen_rejected(self):
  self.run_all();self.assertTrue(self.h.compare()['comparison_ready'])
  self.h._db.execute("DROP TABLE experiment_plan_integrity");self.h.close()
  for opener in (ExperimentHarness,ExperimentHarness.open_report):
   with self.subTest(opener=opener),self.assertRaises(ValueError):opener(self.path)
 def test_plan_anchor_reopen_tamper(self):
  self.h._db.execute("UPDATE experiment_manifest SET wire=?",(_wire(dict(PLAN,seeds=[0,16,29])),));self.h.close()
  with self.assertRaises(ValueError):ExperimentHarness(self.path)
 def test_plan_change_after_open(self):
  self.h._db.execute("UPDATE experiment_manifest SET wire=?",(_wire(dict(PLAN,seeds=[0,16,29])),))
  with self.assertRaises(ValueError):self.h.compare()
 def test_old_progress_and_unknown_cost(self):
  self.h.run('single','linear',0);x=self.h.compare()
  self.assertEqual(x['modes'],x['mode_summary']);self.assertIsNone(x['measurement_axes']['model_tokens']['value']);self.assertFalse(x['measurement_axes']['model_tokens']['comparable'])
 def test_actual_concurrent_writer_commits_during_snapshot(self):
  import threading
  self.h.run('single','linear',0);flags=[]
  def writer():
   try:
    with ExperimentHarness(self.path) as w:w.run('shared','linear',16)
    flags.append('committed')
   except Exception as exc:flags.append(type(exc).__name__)
  def trace(sql):
   if sql.startswith("SELECT cursor,CASE") and not flags:
    thread=threading.Thread(target=writer);thread.start();thread.join(12)
    if thread.is_alive():flags.append('timed-out')
  self.h._db.set_trace_callback(trace)
  try:x=self.h.export_report()
  finally:self.h._db.set_trace_callback(None)
  self.assertEqual(flags,['committed'])
  self.assertEqual(len(x['trials']),1);self.assertEqual(len(x['audit']),1);self.assertEqual(x['comparison']['cohort']['completed'],1)
  self.assertEqual(self.h.status()['completed_trials'],2)
 def test_empty_processes_nonsuccess_rejected(self):
  r=self.h.run('single','linear',0);r['processes']=[];r['ops_used']=r['ops_allocated']=r['ops_unknown_upper_bound']=r['ops_total_upper_bound']=0
  self.h._db.execute('UPDATE experiment_trials SET wire=?,sha256=?',(_wire(r),_sha(r)))
  with self.assertRaises(ValueError):self.h.compare()
 def test_export_uses_single_snapshot(self):
  self.h.run('single','linear',0)
  original=self.h.compare
  def race():
   with ExperimentHarness(self.path) as w:w.run('shared','linear',16)
   return original()
  self.h.compare=race
  x=self.h.export_report();self.assertEqual(len(x['trials']),x['comparison']['cohort']['completed']);self.assertEqual(len(x['audit']),len(x['trials']))
if __name__=='__main__':unittest.main()
