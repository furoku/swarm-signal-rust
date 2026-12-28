import hashlib,json,os,sqlite3,subprocess,sys,tempfile,unittest
from competition_run import CompetitionRun
from replica_sync import Replica,export_page
from pathlib import Path

class CLITest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db=Path(self.tmp.name)/'data ?#&.db'
        self.spec={'goal':'PRIVATE_GOAL','lanes':['a','b','c'],'verifiers':['v'],'criteria':['ok'],'budget':10}
        with CompetitionRun(self.db,self.spec) as r:
            r.dispatch('a',1,units=1)
            r.dispatch('b',1)
            sha=r.submit('a',2,'x',b'blob','PRIVATE_EVIDENCE')['sha256']
            r.finish('b',2,'failed','PRIVATE_FAIL')
            r.verify('v',1,'x',sha,{'ok':True},'PRIVATE_RECEIPT')
    def cli(self,*args,db=None,code=0):
        p=subprocess.run([sys.executable,'-B',str(Path(__file__).with_name('swarm_cli.py')),'--db',str(db or self.db),*args],capture_output=True,text=True)
        self.assertEqual(p.returncode,code,p.stderr)
        return json.loads(p.stdout if code==0 else p.stderr)
    def test_status_report(self):
        with CompetitionRun(self.db) as r: expected=r.status()
        self.assertEqual(self.cli('status'),expected)
        report=self.cli('report','--redact')
        self.assertNotIn('PRIVATE_',json.dumps(report))
        self.assertEqual(report['status']['winner'],'x')
        self.assertIn('c',report['lanes'])
    def test_scan_cursor(self):
        p=self.cli('timeline','--lane','a','--limit','2')
        self.assertEqual(p['next_cursor'],2)
        self.assertEqual(len(p['events']),1)
        p=self.cli('timeline','--lane','c','--cursor','2','--limit','2')
        self.assertEqual(p,{'events':[],'next_cursor':4})
        self.assertEqual(self.cli('timeline','--lane','missing',code=2)['error'],'invalid arguments')
        self.assertEqual(self.cli('timeline','--limit','1001',code=2)['error'],'invalid arguments')
    def test_audit_proof_readonly(self):
        before=hashlib.sha256(self.db.read_bytes()).hexdigest()
        self.assertTrue(self.cli('audit')['valid'])
        self.assertTrue(self.cli('proof','--candidate','x')['valid_artifact'])
        self.assertEqual(hashlib.sha256(self.db.read_bytes()).hexdigest(),before)
        with sqlite3.connect(self.db) as d:
            d.execute("UPDATE competition_events SET artifact_b64=? WHERE cursor=3",(b'eQ==',))
        self.cli('audit',code=1)
        self.cli('proof','--candidate','x',code=1)
    def test_closed_source_no_sidecars_created(self):
        before=sorted(p.name for p in self.db.parent.iterdir())
        self.assertNotIn(self.db.name+'-wal',before)
        self.assertNotIn(self.db.name+'-shm',before)
        self.assertTrue(self.cli('audit')['valid'])
        self.assertEqual(sorted(p.name for p in self.db.parent.iterdir()),before)
    def test_active_wal_snapshot_keeps_source_sidecars_unchanged(self):
        path=self.db.with_name('active.db')
        with CompetitionRun(path,self.spec) as r:
            r.dispatch('a',1)
            r.submit('a',2,'x',b'active proof','evidence')
            sidecars=[path,Path(str(path)+'-wal'),Path(str(path)+'-shm')]
            before={p.name:p.read_bytes() for p in sidecars}
            self.assertEqual(self.cli('status',db=path)['event_count'],2)
            self.assertEqual({p.name:p.read_bytes() for p in sidecars},before)
    def test_replica_known_high_requires_timestamp(self):
        path=self.db.with_name('r.db')
        with CompetitionRun(self.db) as r,Replica(path,['s']) as rep:
            rep.ingest(export_page(r,'s',limit=1),received_at=100)
        with sqlite3.connect(path) as d:
            d.execute("UPDATE replica_sources SET last_received=NULL WHERE sid='s'")
        self.cli('sources',db=path,code=1)
    def test_missing_and_wrong_db(self):
        missing=self.db.with_name('missing.db')
        self.cli('status',db=missing,code=1)
        self.assertFalse(missing.exists())
        self.cli('sources',code=1)
    def test_replica(self):
        path=self.db.with_name('r.db')
        with CompetitionRun(self.db) as r,Replica(path,['s','other'],stale_after=5) as rep:
            rep.ingest(export_page(r,'s',limit=2),received_at=100)
            expected=rep.status(now=106)
        self.assertEqual(self.cli('sources','--now','106',db=path),expected)
        self.assertEqual(self.cli('replica-timeline','--source','s','--limit','1',db=path)['next_cursor'],1)
        self.cli('replica-timeline','--source','bad',db=path,code=2)
