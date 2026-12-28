import tempfile,os,unittest,hashlib
from proposition_ledger import PropositionLedger
H=hashlib.sha256(b'x').hexdigest()
S={'workers':['a','b','c','d'],'verifiers':['v'],'profiles':{w:{'topics':['x'],'tags':['red']} for w in ['a','b','c','d']},'single_valued':['state']}
class PropositionTests(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup)
  self.p=os.path.join(self.t.name,'db');self.r=PropositionLedger(self.p,S);self.addCleanup(self.r.close)
  for w in S['workers']:self.r.hypothesis(w,1,'independent '+w)
 def add(self,w,s,f,value,ref='r',scope='v1',pred='state',tags=('red',),claim=None):
  return self.r.assert_fact(w,s,f,'subject',pred,value,scope,'x',claim or f,ref,H,list(tags))
 def test_dedup(self):
  a=self.add('a',2,'f',True);b=self.add('b',2,'g',True)
  self.assertEqual(a['proposition_id'],b['proposition_id']);self.assertEqual(b['relation'],'duplicate_evidence')
  c=self.add('c',2,'h',True,ref='different')
  self.assertEqual(c['relation'],'distinct_evidence')
  pulled=self.r.pull('d',2)
  self.assertEqual(len(pulled['receipts']),2)
  self.assertEqual(self.r.report()['duplicate_aliases'],1)
  self.assertEqual(len(self.r.inspect(a['proposition_id'])['facts']),3)
 def test_conflict_and_retry(self):
  a=self.add('a',2,'f',True,tags=('green',))
  before=self.r.pull('d',2,request_id='empty');self.assertEqual(before['receipts'],[])
  b=self.add('b',2,'g',1,tags=('green',))
  self.assertEqual(b['relation'],'conflict')
  self.assertEqual(before,self.r.pull('d',2,request_id='empty'))
  p=self.r.pull('d',2,request_id='new');self.assertEqual(len(p['receipts']),2)
  r=p['receipts'][0]
  adopt=self.r.adopt('d',4,r['fact']['fact_id'],r['event_id'],H,'chosen','adopted')
  with self.assertRaises(ValueError):self.r.verify_adoption('v',1,adopt['event_id'],H,True,'test')
  self.r.resolve('v',1,b['conflict_group_id'],a['proposition_id'],H,'verification')
  self.assertEqual(self.r.report()['unresolved'],0)
  self.assertEqual(p,self.r.pull('d',2,request_id='new'))
  with PropositionLedger(self.p) as r2:self.assertEqual(r2.report(),self.r.report())
 def test_alias_snapshot_after_late_offer(self):
  a=self.add('a',2,'f',True)
  first=self.r.pull('d',2,request_id='before')
  before=self.r.report()
  self.add('b',2,'g',True)
  self.add('c',2,'h',False,tags=('other',))
  self.assertEqual(first,self.r.pull('d',2,request_id='before'))
  late=self.r.pull('d',3,request_id='after')
  self.assertEqual([x['fact']['fact_id'] for x in late['receipts']],['h'])
  self.assertEqual(late['receipts'][0]['fact']['conflict']['status'],'unresolved')
  self.assertEqual(self.r.report()['replay_deliveries'],1)
  self.assertEqual(self.r.report()['delivery_bytes']-before['delivery_bytes'],
      len(__import__('receipt_ledger')._wire(first).encode())+len(__import__('receipt_ledger')._wire(late).encode()))
 def test_typed_scopes_and_self_alias(self):
  a=self.add('a',2,'f',' café ')
  b=self.add('b',2,'g','cafe\u0301')
  self.assertEqual(a['proposition_id'],b['proposition_id'])
  self.assertEqual(self.r.pull('a',3)['receipts'][0]['fact']['fact_id'],'g')
  self.assertNotEqual(a['proposition_id'],self.add('c',2,'h','café',scope='v2')['proposition_id'])
  self.assertNotEqual(self.add('a',4,'v',True,pred='multi')['relation'],'conflict')
  self.assertNotEqual(self.add('b',3,'w',1,pred='multi')['relation'],'conflict')
 def test_compact_full_digest_and_alias_cursor(self):
  import base64
  a=self.add('a',2,'f',True)
  self.add('b',2,'g',True)
  self.assertEqual(len(base64.urlsafe_b64decode(a['proposition_id']+'=')),32)
  fact=self.r.pull('d',2)['receipts'][0]['fact']
  self.assertEqual(len(fact['aliases']),1)
  self.assertIs(type(fact['aliases'][0]),int)
  self.assertEqual({x['fact_id'] for x in self.r.inspect(a['proposition_id'])['facts']},{'f','g'})
 def test_warning_alias_must_be_real_received(self):
  self.add('a',2,'norm',True)
  self.r.assert_fact('b',2,'warn','subject','state',True,'v1','x','urgent exact claim','r',H,['red'],priority='warning')
  result=self.r.pull('c',2,1)
  self.assertEqual(result['receipts'][0]['fact']['fact_id'],'warn')
  self.assertEqual(result['receipts'][0]['fact']['priority'],'warning')
  self.assertEqual(result['receipts'][0]['fact']['claim'],'urgent exact claim')
  self.assertEqual(result['pending_warnings'],0)
  self.assertEqual(self.r.report()['receipts'],1)
 def test_late_warning_alias_receipt_without_duplicate_credit(self):
  self.add('a',2,'norm',True)
  first=self.r.pull('c',2,request_id='first')
  rec=first['receipts'][0]
  a=self.r.adopt('c',3,'norm',rec['receipt_event_id'],H,'first real change','adopted')
  self.r.verify_adoption('v',1,a['event_id'],H,True,'proof')
  self.r.assert_fact('b',2,'warn','subject','state',True,'v1','x','urgent exact claim','r',H,['green'],priority='warning')
  late=self.r.pull('c',4,request_id='second')
  self.assertEqual([x['fact']['fact_id'] for x in late['receipts']],['warn'])
  self.assertEqual(late['receipts'][0]['fact']['priority'],'warning')
  self.assertEqual(first,self.r.pull('c',2,request_id='first'))
  with self.assertRaises(ValueError):self.r.adopt('c',5,'warn',late['receipts'][0]['receipt_event_id'],H,'unrelated duplicate credit','adopted')
  self.assertEqual(self.r.report()['verified_adoptions'],1)
  self.assertEqual(self.r.report()['receipts'],2)
  self.assertEqual(self.r.pull('c',5,request_id='third')['receipts'],[])
 def test_later_explicit_warning_after_warning(self):
  self.r.assert_fact('a',2,'w1','subject','state',True,'v1','x','warning 1','r',H,['green'],priority='warning')
  first=self.r.pull('d',2)
  self.assertEqual(first['receipts'][0]['fact']['fact_id'],'w1')
  self.r.assert_fact('b',2,'w2','subject','state',True,'v1','x','warning 2','r',H,['green'],priority='warning')
  second=self.r.pull('d',3)
  self.assertEqual(second['receipts'][0]['fact']['fact_id'],'w2')
  self.assertEqual(self.r.report()['receipts'],2)
