"""Actual bundled subprocess stdout/lifecycle; injected parent deadline/scheduler.
The timing is deliberately simulated, not an actual elapsed-duration measurement.
"""
import tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import experiment_harness as h
from test_deadline_b import Clock

class GatedActualBoundary(unittest.TestCase):
 def test_actual_worker_stdout_after_deadline_poll(self):
  real_popen=h.subprocess.Popen
  clock=Clock();trace=[]
  class Wrapper:
   def __init__(self,*a,**kw):
    # Real child waits for one byte before executing exact bundled worker.
    # This guarantees it cannot exit before the first actual OS poll.
    args=a[0];cmd=[args[0],"-B","-c",
      "import sys,runpy; sys.stdin.buffer.read(1); p=sys.argv[1]; sys.argv=sys.argv[1:]; runpy.run_path(p,run_name='__main__')",
      *args[2:]]
    kw["stdin"]=h.subprocess.PIPE
    self.process=real_popen(cmd,**kw);self.first=True;clock.value=clock.after
   def __getattr__(self,key):return getattr(self.process,key)
   def poll(self):
    status=self.process.poll();trace.append(status)
    if self.first:
     self.first=False
     self.process.stdin.write(b"x");self.process.stdin.close()
     if status is None:self.process.wait(timeout=5)
    return status
  plan=dict(fixtures=['empty'],seeds=[0],lanes=2,total_ops=64,timeout_seconds=1,max_parallel=2,output_cap=128)
  with tempfile.TemporaryDirectory() as d:
   with h.ExperimentHarness(Path(d)/'e.db',plan) as x:
    with patch.object(h.time,'monotonic',clock.monotonic),patch.object(h.subprocess,'Popen',Wrapper):
     result=x.run('single','empty',0)
    self.assertEqual(x.result('single','empty',0),result)
    self.assertEqual(result['outcome'],'no-solution')
    self.assertFalse(result['processes'][0]['stop_requested'])
    self.assertEqual(result['processes'][0]['returncode'],0)
    self.assertEqual(result['ops_used'],64)
  self.assertEqual(trace[:2],[None,0],f"actual boundary not observed: {trace}")
if __name__=='__main__':unittest.main()
