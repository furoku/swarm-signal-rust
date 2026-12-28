import os
import sys
import time
import tempfile
import unittest
from competition_run import CompetitionRun
from process_supervisor import ProcessSupervisor

class ProcessSupervisorTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        spec={'goal':'test','lanes':[str(x) for x in range(60)],'verifiers':['v'],'criteria':['ok'],'budget':None}
        self.run=CompetitionRun(os.path.join(self.tmp.name,'run.db'),spec)
        self.addCleanup(self.run.close)
        self.sup=ProcessSupervisor(self.run,max_parallel=2,max_output_bytes=100,stop_grace_seconds=.08)
        self.addCleanup(self.sup.close)
    def cmd(self,code):
        return [sys.executable,'-B','-c',code]
    def test_exit_output_and_capacity(self):
        self.sup.spawn('0',self.cmd('import time;time.sleep(.15);print("x"*300);print("y"*300,file=__import__("sys").stderr)'))
        self.sup.spawn('1',self.cmd('raise SystemExit(7)'))
        with self.assertRaises(ValueError):
            self.sup.spawn('2',self.cmd('pass'))
        self.assertTrue(self.sup.run_until_idle())
        s=self.sup.snapshot()
        self.assertEqual(s['0']['state'],'finished')
        self.assertEqual(s['1']['state'],'failed')
        for name in ('stdout','stderr'):
            self.assertEqual(len(s['0'][name]),100)
            self.assertTrue(s['0'][name+'_truncated'])
        self.assertEqual(self.run.status()['workers'],{'0':'finished','1':'failed'})
        self.assertEqual(s['1']['returncode'],7)
    def test_large_dual_stream_no_deadlock(self):
        self.sup.spawn('0',self.cmd('import os;os.write(1,b"x"*2000000);os.write(2,b"y"*2000000)'))
        self.assertTrue(self.sup.run_until_idle(3))
        s=self.sup.snapshot()['0']
        self.assertEqual(s['stdout'],'x'*100)
        self.assertEqual(s['stderr'],'y'*100)
        self.assertTrue(s['stdout_truncated'] and s['stderr_truncated'])
        self.assertEqual(s['returncode'],0)
    def test_timeout_and_no_false_ack(self):
        self.sup.spawn('0',self.cmd('import time;time.sleep(10)'),timeout=.25)
        self.assertFalse(self.sup.run_until_idle(.01))
        self.assertEqual(self.sup.snapshot()['0']['state'],'running')
        self.assertTrue(self.sup.run_until_idle(2))
        self.assertEqual(self.sup.snapshot()['0']['state'],'timed_out')
        self.assertEqual(self.run.status()['workers']['0'],'failed')
    def test_winner_reap(self):
        self.sup.spawn('0',self.cmd('import time;time.sleep(10)'))
        self.run.submit('0',2,'c',b'proof','proof')
        import hashlib
        self.run.verify('v',1,'c',hashlib.sha256(b'proof').hexdigest(),{'ok':True},'evidence')
        self.assertEqual(self.run.status()['pending_stop'],['0'])
        self.assertTrue(self.sup.run_until_idle(2))
        self.assertEqual(self.sup.snapshot()['0']['state'],'stopped')
        self.assertEqual(self.run.status()['pending_stop'],[])
        with self.assertRaises(ValueError): self.sup.spawn('1',self.cmd('pass'))
    def test_failed_exec_and_bad_inputs(self):
        before=self.run.status()
        for argv in ['bad',[],[1]]:
            with self.assertRaises(ValueError):self.sup.spawn('0',argv)
        self.assertEqual(self.run.status(),before)
        with self.assertRaises(OSError): self.sup.spawn('0',['/no-executable-sw-signal'])
        self.assertEqual(self.run.status()['workers']['0'],'failed')
    def test_manual_grace_reap(self):
        # Handler marker ensures TERM is actually ignored before stop request.
        marker=os.path.join(self.tmp.name,'ready')
        self.sup.spawn('0',self.cmd(f'import signal,time;signal.signal(signal.SIGTERM,signal.SIG_IGN);open({marker!r},"w").close();time.sleep(10)'))
        deadline=time.monotonic()+2
        while not os.path.exists(marker) and time.monotonic()<deadline:
            time.sleep(.01)
        self.assertTrue(os.path.exists(marker))
        self.assertTrue(self.sup.stop('0'))
        self.assertFalse(self.sup.stop('0'))
        self.assertTrue(self.sup.run_until_idle(2))
        self.assertEqual(self.sup.snapshot()['0']['returncode'],-9)
        self.assertEqual(self.sup.snapshot()['0']['state'],'stopped')
        self.assertEqual(self.run.status()['workers']['0'],'failed')
    def test_scale_and_close(self):
        start=time.monotonic()
        for n in range(0,50,2):
            self.sup.spawn(str(n),self.cmd('print("x")'))
            self.sup.spawn(str(n+1),self.cmd('print("y")'))
            self.assertTrue(self.sup.run_until_idle(2))
        self.assertLess(time.monotonic()-start,10)
        self.sup.close()
        self.assertEqual(len(self.run.status()['workers']),50)
