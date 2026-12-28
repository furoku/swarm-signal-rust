import hashlib
import tempfile
import unittest
import os
import sys
import subprocess
from competition_run import CompetitionRun

SPEC={'goal':'deliver','lanes':['a','b'],'verifiers':['v','w'],'criteria':['correct','fast'],'budget':None}
class CompetitionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=os.path.join(self.tmp.name,'run.db')
        self.addCleanup(self.tmp.cleanup)
    def test_reopen_and_winner(self):
        with CompetitionRun(self.path,SPEC) as r:
            self.assertTrue(r.dispatch('a',1))
            result=r.submit('a',2,'x',b'hello','test')
            self.assertTrue(result['accepted'])
            self.assertEqual(r.get_artifact('x'),b'hello')
        with CompetitionRun(self.path) as r:
            self.assertFalse(r.submit('a',2,'x',b'hello','test')['accepted'])
            self.assertTrue(r.verify('v',1,'x',result['sha256'],{'correct':True,'fast':True},'independent'))
            self.assertEqual(r.status()['winner'],'x')
            self.assertTrue(r.finish('a',3,'stop_ack'))
            self.assertNotIn('a',r.status()['pending_stop'])
            self.assertEqual(len(r.observe()['events']),4)
    def test_reject_atomic(self):
        with CompetitionRun(self.path,SPEC) as r:
            r.dispatch('a',1)
            sha=r.submit('a',2,'x',b'x','proof')['sha256']
            before=r.status()
            for f in [lambda:r.submit('a',3,'x',b'y','proof'),
                      lambda:r.submit('b',1,'y',b'y','proof'),
                      lambda:r.verify('v',1,'x',sha,{'correct':True},'proof'),
                      lambda:r.verify('a',4,'x',sha,{'correct':True,'fast':True},'proof'),
                      lambda:r.finish('a',4,'stop_ack')]:
                with self.assertRaises(ValueError): f()
                self.assertEqual(r.status(),before)
            self.assertTrue(r.verify('v',1,'x',sha,{'correct':True,'fast':False},'fail'))
            self.assertIsNone(r.status()['winner'])
    def test_concurrent_verifiers(self):
        with CompetitionRun(self.path,SPEC) as r:
            for i,lane in enumerate(['a','b']):
                r.dispatch(lane,1)
                r.submit(lane,2,lane,lane.encode(),'proof')
            code="""from competition_run import CompetitionRun
import sys,hashlib
p,v,l=sys.argv[1:]
with CompetitionRun(p) as r:
 r.verify(v,1,l,hashlib.sha256(l.encode()).hexdigest(),{'correct':True,'fast':True},'independent')
"""
            procs=[subprocess.Popen([sys.executable,'-B','-c',code,self.path,v,l]) for v,l in [('v','a'),('w','b')]]
            self.assertEqual([p.wait(timeout=10) for p in procs],[0,0])
            self.assertIn(r.status()['winner'],['a','b'])
            self.assertEqual(len(r.observe()['events']),6)
    def test_spec_mismatch_and_budget(self):
        spec=dict(SPEC,budget=2)
        with CompetitionRun(self.path,spec) as r:
            r.dispatch('a',1,units=1)
            r.submit('a',2,'x',b'x','proof',units=1)
            self.assertTrue(r.status()['stop_requested'])
            with self.assertRaises(ValueError):r.dispatch('b',1)
        with self.assertRaises(ValueError):CompetitionRun(self.path,SPEC)
    def test_concurrent_submit_collision(self):
        with CompetitionRun(self.path,SPEC) as r:
            r.dispatch('a',1); r.dispatch('b',1)
            code="""from competition_run import CompetitionRun
import sys
p,l=sys.argv[1:]
try:
 with CompetitionRun(p) as r: r.submit(l,2,'same',l.encode(),'proof')
except ValueError: sys.exit(5)
"""
            procs=[subprocess.Popen([sys.executable,'-B','-c',code,self.path,l]) for l in ['a','b']]
            self.assertEqual(sorted(p.wait(timeout=10) for p in procs),[0,5])
            self.assertIn(r.get_artifact('same'),[b'a',b'b'])
            self.assertEqual(r.status()['event_count'],3)
    def test_corrupt_artifact_fails_closed(self):
        import sqlite3
        with CompetitionRun(self.path,SPEC) as r:
            r.dispatch('a',1); r.submit('a',2,'x',b'x','proof')
        with sqlite3.connect(self.path) as db:
            db.execute("UPDATE competition_events SET artifact_b64=? WHERE artifact_b64 IS NOT NULL",(b'eQ==',))
        with CompetitionRun(self.path) as r:
            with self.assertRaises(ValueError):r.get_artifact('x')
            previous=r.status()
            with self.assertRaises(ValueError):
                r.verify('v',1,'x',hashlib.sha256(b'x').hexdigest(),{'correct':True,'fast':True},'proof',units=1)
            self.assertEqual(r.status(),previous)
            self.assertIsNone(r.status()['winner'])
    def test_detached(self):
        with CompetitionRun(self.path,SPEC) as r:
            r.dispatch('a',1)
            r.submit('a',2,'x',b'x','proof')
            s=r.status()
            s['spec']['lanes'].clear()
            self.assertEqual(r.status()['spec']['lanes'],['a','b'])
            with self.assertRaises(KeyError):r.get_artifact('missing')

if __name__=='__main__':unittest.main()
