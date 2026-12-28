"""Deterministic simulated boundary only; no claim of actual worker receipts."""
import copy, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import experiment_harness as h

class Clock:
 def __init__(self, before=0,after=1.1):self.value=before;self.after=after
 def monotonic(self):return self.value
 def sleep(self,_):self.value=self.after
class Thread:
 def join(self,timeout=None):pass
class Capture:
 def __init__(self,pipe,cap):self.data=pipe;self.truncated=False;self.thread=Thread()
class Proc:
 def __init__(self,clock,req,behavior):
  self.pid=13;self.returncode=None;self.clock=clock;self.req=req;self.behavior=behavior
  self.polls=0;self.stops=0;self.waits=0
  target=h._target(req["fixture"],req["seed"])
  work=[]
  for i in req["order"][:req["allocation"]]:
   work.append(i)
   if i==target:break
  candidate=target if target in work else None
  self.stdout=h._wire([format(sum(1<<i for i in work),"x"),candidate,None,.001]).encode()
  if behavior=='invalid':self.stdout=b'not a worker receipt'
  self.stderr=b''
 def poll(self):
  self.polls+=1
  if self.behavior=='early' or (self.behavior!='stalled' and self.polls>=2):self.returncode=0
  return self.returncode
 def terminate(self):self.stops+=1;self.returncode=-15
 def kill(self):self.stops+=1;self.returncode=-9
 def wait(self,timeout=None):self.waits+=1;return self.returncode
class DeadlineTest(unittest.TestCase):
 def run_fake(self,fixture,behavior,*,mode='single',budget=64,maxpar=2,arrive=True):
  clock=Clock();procs=[]
  def launch(args,**kw):
   import json
   req=json.loads(args[-1]);p=Proc(clock,req,behavior);procs.append(p)
   if arrive:clock.value=clock.after
   return p
  plan=dict(fixtures=[fixture],seeds=[0],lanes=2,total_ops=budget,timeout_seconds=1,max_parallel=maxpar,output_cap=128)
  with tempfile.TemporaryDirectory() as d:
   with h.ExperimentHarness(Path(d)/'e.db',plan) as x:
    with patch.object(h.time,'monotonic',clock.monotonic),patch.object(h.time,'sleep',clock.sleep),patch.object(h.subprocess,'Popen',launch),patch.object(h,'_Capture',Capture):
     result=x.run(mode,fixture,0)
    self.assertEqual(x.result(mode,fixture,0),result)
    self.assertEqual(all(p.waits>=1 for p in procs),True)
    self.assertEqual(sum(p.stops for p in procs),sum(row["stop_requested"] for row in result["processes"]))
    return result
 def test_valid_finishes_between_deadline_poll_and_collect(self):
  r=self.run_fake('empty','boundary')
  self.assertEqual(r['outcome'],'no-solution')
  self.assertFalse(r['processes'][0]['stop_requested'])
  self.assertEqual(r['ops_used'],64)
 def test_budget_completion_at_boundary(self):
  r=self.run_fake('empty','boundary',budget=4)
  self.assertEqual(r['outcome'],'budget-exhausted')
 def test_winner_at_boundary(self):
  r=self.run_fake('linear','boundary')
  self.assertEqual(r['outcome'],'solved');self.assertTrue(r['success'])
 def test_unknown_receipt_after_live_deadline(self):
  r=self.run_fake('empty','invalid')
  self.assertEqual(r['outcome'],'timeout');self.assertIsNone(r['processes'][0]['ops_used'])
  self.assertFalse(r['processes'][0]['stop_requested'])
 def test_actual_stop_requested(self):
  r=self.run_fake('stall','stalled')
  self.assertEqual(r['outcome'],'timeout');self.assertTrue(r['processes'][0]['stop_requested'])
 def test_pending_cutoff(self):
  r=self.run_fake('empty','boundary',mode='independent',maxpar=1)
  self.assertEqual(r['outcome'],'timeout');self.assertEqual(len(r['processes']),1)
 def test_early_completion(self):
  r=self.run_fake('empty','early',arrive=False)
  self.assertEqual(r['outcome'],'no-solution');self.assertEqual(r['elapsed_seconds'],0)
if __name__=='__main__':unittest.main()
