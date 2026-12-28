import tempfile,os,unittest,hashlib
from route_ledger import RoutedReceiptLedger
H=hashlib.sha256(b'fact').hexdigest()
S={'workers':['a','b','c'],'verifiers':['v'],'profiles':{w:{'topics':['x'],'tags':['red','blue']} for w in ['a','b','c']}}
class RouteTests(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);self.p=os.path.join(self.t.name,'db')
  self.r=RoutedReceiptLedger(self.p,S);self.addCleanup(self.r.close)
  for w in S['workers']:self.r.hypothesis(w,1,'Independent '+w)
  self.r.offer('a',2,'f','x','claim','ref',H,tags=['red'])
  self.r.offer('a',3,'g','x','hidden','ref',H,tags=['green'])
  self.r.offer('a',4,'h','x','warning','ref',H,tags=['green'],priority='warning')
  self.r.offer('a',5,'i','x','rank','ref',H,tags=['red','blue'])
  self.r.offer('c',2,'j','y','other topic','ref',H,tags=['red'])
 def test_ranking(self):
  a=self.r.pull('b',2,2)
  self.assertEqual([x['fact']['fact_id'] for x in a['receipts']],['h','i'])
  self.assertEqual(a['pending_relevant'],1)
  self.assertEqual(a,self.r.pull('b',2,2))
  b=self.r.pull('b',4)
  self.assertEqual([x['fact']['fact_id'] for x in b['receipts']],['f'])
  self.assertEqual(b['receipts'][0]['fact']['tags'],['red'])
  with self.assertRaises(ValueError):self.r.pull('b',2,1)
 def test_verify_reopen(self):
  a=self.r.pull('b',2,1)['receipts'][0]
  adoption=self.r.adopt('b',3,'h',a['receipt_event_id'],H,'change','adopted')
  self.r.verify_adoption('v',1,adoption['event_id'],H,True,'check')
  report=self.r.report()
  self.assertEqual(report['verified_adoptions'],1)
  self.assertEqual(report['total_communication_bytes'],report['ledger_wire_bytes']+report['route_wire_bytes']+report['delivery_bytes'])
  with RoutedReceiptLedger(self.p) as r:self.assertEqual(r.report(),report)
 def test_empty_fresh(self):
  result=self.r.pull('a',6);self.assertEqual(result['receipts'],[])
  self.r.offer('c',3,'z','x','new','ref',H,tags=['red'])
  self.assertEqual(result,self.r.pull('a',6))
  self.assertEqual(self.r.pull('a',6,request_id='fresh')['receipts'][0]['fact']['fact_id'],'z')
 def test_batch_collision_atomic(self):
  self.r.offer('b',3,'own','x','claim','r',H,tags=['red'])
  before=self.r.report()
  with self.assertRaises(ValueError):self.r.pull('b',2,2)
  self.assertEqual(before,self.r.report())
  self.assertEqual(len(self.r.pull('b',4,2)['receipts']),2)
 def test_full_claim_and_concurrent_pull(self):
  import subprocess,sys,json
  claim='文'*500
  self.r.offer('c',3,'long','x',claim,'r',H,tags=['red'])
  code="from route_ledger import RoutedReceiptLedger;import sys,json; r=RoutedReceiptLedger(sys.argv[1]);print(json.dumps(r.pull('b',int(sys.argv[2]),2)));r.close()"
  ps=[subprocess.Popen([sys.executable,'-B','-c',code,self.p,str(s)],stdout=subprocess.PIPE,text=True) for s in [10,20]]
  returned=[]
  for p in ps:
   output,_=p.communicate(timeout=5);self.assertEqual(p.returncode,0);returned+=json.loads(output)['receipts']
  self.assertEqual(len(returned),4)
  self.assertEqual(len(set(x['fact']['fact_id'] for x in returned)),4)
  self.assertEqual(next(x['fact']['claim'] for x in returned if x['fact']['fact_id']=='long'),claim)
 def test_replay_delivery_count_exact(self):
  from receipt_ledger import _wire
  first=self.r.pull('b',2,1)
  before=self.r.report()
  repeat=self.r.pull('b',2,1)
  after=self.r.report()
  self.assertEqual(first,repeat)
  self.assertEqual(after['ledger_wire_bytes'],before['ledger_wire_bytes'])
  self.assertEqual(after['receipts'],before['receipts'])
  self.assertEqual(after['delivery_bytes']-before['delivery_bytes'],len(_wire(first).encode('utf-8')))
  self.assertEqual(after['replay_deliveries'],1)
  self.assertGreater(after['route_wire_bytes'],before['route_wire_bytes'])
  with RoutedReceiptLedger(self.p) as r:self.assertEqual(r.report(),after)
