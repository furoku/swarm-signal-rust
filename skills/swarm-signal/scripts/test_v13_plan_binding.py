import json, sqlite3,tempfile, unittest
from pathlib import Path
from experiment_harness import ExperimentHarness,MODES,_wire,_sha,available_fixtures,_target

PLAN=dict(fixtures=['linear'],seeds=[0,16],lanes=4,total_ops=8,timeout_seconds=5,max_parallel=4,output_cap=128)

class Binding(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(); self.dir=Path(self.tmp.name)
 def tearDown(self):self.tmp.cleanup()
 def test_f009_same_key_different_plan_exact_replay(self):
  p=self.dir/'src.db';q=self.dir/'dst.db';dest=dict(PLAN,seeds=[16])
  with ExperimentHarness(p,PLAN) as src:
   src.run('single','linear',16)
   row=src._db.execute("SELECT mode,fixture,seed,wire,sha256 FROM experiment_trials").fetchone()
  with ExperimentHarness(q,dest) as dst:
   for m in ('independent','shared'):dst.run(m,'linear',16)
   dst._db.execute("INSERT INTO experiment_trials(mode,fixture,seed,wire,sha256) VALUES(?,?,?,?,?)",row)
   for op in (lambda:dst.result('single','linear',16),dst.compare,dst.export_report):
    with self.assertRaises(ValueError):op()
 def test_new_row_binding_and_schema3(self):
  with ExperimentHarness(self.dir/'run.db',PLAN) as h:
   r=h.run('single','linear',16)
   self.assertEqual(r['plan_sha256'],_sha(PLAN))
   self.assertEqual(h.compare()['manifest_schema_version'],3)
   r.pop('plan_sha256')
   h._db.execute('UPDATE experiment_trials SET wire=?,sha256=?',(_wire(r),_sha(r)))
   with self.assertRaises(ValueError):h.compare()
 def test_schema3_anchor_loss_and_no_downgrade(self):
  p=self.dir/'run.db'
  with ExperimentHarness(p,PLAN) as h:
   h.run('single','linear',16)
   h._db.execute('DROP TABLE experiment_plan_integrity')
   with self.assertRaises(sqlite3.IntegrityError):h._db.execute('UPDATE experiment_manifest SET schema_version=1')
   with self.assertRaises(ValueError):h.compare()
  for open_ in (ExperimentHarness,ExperimentHarness.open_report):
   with self.assertRaises(ValueError):open_(p)
 def test_schema1_and_2_readonly_unbound_complete(self):
  plan=dict(PLAN,seeds=[16])
  with ExperimentHarness(self.dir/'src.db',plan) as h:
   for m in MODES:h.run(m,'linear',16)
   records=[]
   for cursor,mode,f,seed,wire,digest in h._db.execute("SELECT * FROM experiment_trials ORDER BY cursor"):
    v=json.loads(wire);v.pop('plan_sha256',None)
    records.append((cursor,mode,f,seed,_wire(v),_sha(v)))
  for version in (1,2):
   p=self.dir/f'legacy{version}.db'
   with sqlite3.connect(p) as db:
    db.execute('CREATE TABLE experiment_manifest(id INTEGER PRIMARY KEY CHECK(id=1),schema_version INTEGER NOT NULL,wire TEXT NOT NULL,fixtures TEXT NOT NULL)')
    db.execute('INSERT INTO experiment_manifest VALUES(1,?,?,?)',(version,_wire(plan),_wire(available_fixtures())))
    db.execute('CREATE TABLE experiment_trials(cursor INTEGER PRIMARY KEY AUTOINCREMENT,mode TEXT NOT NULL,fixture TEXT NOT NULL,seed INTEGER NOT NULL,wire TEXT NOT NULL,sha256 TEXT NOT NULL,UNIQUE(mode,fixture,seed))')
    db.executemany('INSERT INTO experiment_trials VALUES(?,?,?,?,?,?)',records)
    if version==2:
     db.execute('CREATE TABLE experiment_plan_integrity(id INTEGER PRIMARY KEY CHECK(id=1),sha256 TEXT NOT NULL)')
     db.execute('INSERT INTO experiment_plan_integrity VALUES(1,?)',(_sha(plan),))
   before=p.read_bytes()
   for open_ in (ExperimentHarness,ExperimentHarness.open_report):
    with open_(p) as h:
     r=h.compare();self.assertEqual(r['readiness'],'NOT_READY');self.assertTrue(r['cohort_complete']);self.assertEqual(r['cohort']['completed'],3)
     self.assertEqual(r['provenance_status'],'UNBOUND_LEGACY_READ_ONLY')
     with self.assertRaises(ValueError):h.run('single','linear',16)
   self.assertEqual(before,p.read_bytes())
 def test_correct_oracle_summary_forgery_still_rejects(self):
  with ExperimentHarness(self.dir/'run.db',PLAN) as h:
   for m in MODES:
    for seed in PLAN['seeds']:h.run(m,'linear',seed)
   r=h.result('single','linear',0);target=_target('linear',0)
   self.assertFalse(r['success'])
   r.update(success=True,outcome='solved',winner=target,artifact_sha256=_sha(dict(fixture='linear',seed=0,winner=target)),solution_seconds=.001)
   h._db.execute("UPDATE experiment_trials SET wire=?,sha256=? WHERE mode='single' AND seed=0",(_wire(r),_sha(r)))
   with self.assertRaises(ValueError):h.compare()
if __name__=='__main__':unittest.main()
