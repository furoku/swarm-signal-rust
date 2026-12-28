"""Mock-only fault scenarios; normal local process sample separate."""
import contextlib,io,json,sys,subprocess,unittest,unittest.mock as mock
import bench_supervisor as b
def good(n,r):
 return dict(n=n,repeat=r,status='PASS',wall_ns=100,parent_process_cpu_ns=50,owned_children_cpu_seconds=0.01,
  captured_child_stdout_bytes=n*65,captured_child_stderr_bytes=n*33,peak_rss={'parent_process':100,'largest_waited_child':50},
  ledger={'serialized_event_json_bytes':200},rows=[dict(lane=f'lane-{i:03d}',mode=b.MODES[i%4],stop_to_owned_reap_upper_ns=20 if i%4 in (2,3) else None) for i in range(n)],
  cleanup={'temporary_directory_deleted':True,'waitpid_childprocesserror':n,'owned_handles':n})
def process(n,r,mutate=None):
 x=good(n,r)
 if mutate:mutate(x)
 return subprocess.CompletedProcess([],0,json.dumps(x),'')
def invoke(side):
 calls=[];out=io.StringIO()
 def run(cmd,**kwargs):
  n,r=map(int,cmd[-2:]);calls.append((n,r));return side(n,r)
 with mock.patch.object(sys,'argv',['bench','--source-dir','.','--counts','4','20','--repeats','3']),mock.patch.object(b.subprocess,'run',side_effect=run),mock.patch.object(b,'sha',return_value='a'*64),contextlib.redirect_stdout(out):
  try:b.main();rc=0
  except SystemExit as e:rc=e.code
 return rc,calls,json.loads(out.getvalue())
class Tests(unittest.TestCase):
 def assert_halt(self,side,kind,trigger=(4,1)):
  rc,calls,x=invoke(side);self.assertEqual(rc,1)
  planned=[(4,0),(4,1),(4,2),(20,0),(20,1),(20,2)];i=planned.index(trigger)
  self.assertEqual(calls,planned[:i+1]);self.assertEqual([(r['n'],r['repeat']) for r in x['samples']],planned)
  self.assertEqual(x['samples'][i]['status'],'FAIL');self.assertEqual(x['samples'][i].get('failure_kind',kind),kind)
  for row in x['samples'][i+1:]:
   self.assertEqual(row['status'],'NOT_RUN');self.assertTrue(row['metrics_unknown']);self.assertIn('cleanup unverified',row['error'])
   self.assertIsNone(row['outer_direct_child_reaped']);self.assertIsNone(row['owned_descendants_reaped'])
  self.assertEqual(sum(g['samples'] for g in x['aggregate']),6)
  self.assertEqual(sum(g['pass'] for g in x['aggregate']),i)
  self.assertEqual(sum(g['failed'] for g in x['aggregate']),1)
  self.assertEqual(sum(g['not_run'] for g in x['aggregate']),5-i)
  self.assertEqual(sum(g['attempted'] for g in x['aggregate']),i+1)
  self.assertEqual(sum(g['metrics']['wall_ns']['n'] for g in x['aggregate']),i)
  return x
 def test_timeout_stops_future_launches(self):
  def side(n,r):
   if (n,r)==(4,1):raise subprocess.TimeoutExpired(['fixture'],180)
   return process(n,r)
  x=self.assert_halt(side,'outer_timeout')
  self.assertEqual(x['samples'][0],good(4,0));bad=x['samples'][1]
  self.assertTrue(bad['metrics_unknown']);self.assertIsNone(bad['outer_direct_child_reaped']);self.assertIsNone(bad['owned_descendants_reaped'])
 def test_bad_outputs_stop(self):
  for result,kind in [
      (subprocess.CompletedProcess([],0,'not-json',''),'invalid_sample_output'),
      (process(20,1),'sample_identity_mismatch'),
      (process(4,1,lambda x:x.pop('wall_ns')),'invalid_sample_output'),
      (subprocess.CompletedProcess([],7,'','synthetic stderr'),'outer_nonzero_exit'),
      (process(4,1,lambda x:x['cleanup'].update(waitpid_childprocesserror=0)),'cleanup_unverified')]:
   with self.subTest(kind=kind):
    self.assert_halt(lambda n,r:result if (n,r)==(4,1) else process(n,r),kind)
 def test_inner_fail_cleanup_unknown_stops(self):
  failed={'n':4,'repeat':1,'status':'FAIL','error':'inner fixture failure','metrics_unknown':True}
  x=self.assert_halt(lambda n,r:subprocess.CompletedProcess([],0,json.dumps(failed),'') if (n,r)==(4,1) else process(n,r),'inner_failure_cleanup_unverified')
  self.assertEqual(x['samples'][1],failed)
 def test_inner_fail_proven_cleanup_can_continue(self):
  failed={'n':4,'repeat':1,'status':'FAIL','error':'inner fixture failure','metrics_unknown':True,'cleanup':{'temporary_directory_deleted':True,'waitpid_childprocesserror':4,'owned_handles':4,'all_owned_returncodes_known':True}}
  rc,calls,x=invoke(lambda n,r:subprocess.CompletedProcess([],0,json.dumps(failed),'') if (n,r)==(4,1) else process(n,r))
  self.assertEqual(rc,1);self.assertEqual(len(calls),6);self.assertEqual(x['samples'][1],failed)
  self.assertEqual(sum(g['not_run'] for g in x['aggregate']),0);self.assertEqual(sum(g['failed'] for g in x['aggregate']),1)
 def test_malformed_nested_json_and_nonfinite(self):
  for raw in [json.dumps(good(4,1)).replace('"wall_ns": 100','"wall_ns": 1, "wall_ns": 100'),json.dumps(good(4,1)).replace('"parent_process": 100','"parent_process": 100, "extra": 1e999')]:
   self.assert_halt(lambda n,r:subprocess.CompletedProcess([],0,raw,'') if (n,r)==(4,1) else process(n,r),'invalid_sample_output')
 def test_all_valid_unchanged(self):
  rc,calls,x=invoke(lambda n,r:process(n,r));self.assertEqual(rc,0);self.assertEqual(len(calls),6)
  self.assertEqual(x['samples'],[good(n,r) for n,r in calls]);self.assertEqual(sum(g['not_run'] for g in x['aggregate']),0)
if __name__=='__main__':unittest.main()
