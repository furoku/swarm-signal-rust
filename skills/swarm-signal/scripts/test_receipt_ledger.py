import hashlib,json,os,tempfile,unittest,subprocess,sys
from receipt_ledger import ReceiptLedger
SPEC={'workers':['a','b','c','d'],'verifiers':['v']}
SHA='a'*64
class ReceiptTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
  self.path=os.path.join(self.tmp.name,'receipt.db')
 def test_chain(self):
  with ReceiptLedger(self.path,SPEC) as l:
   l.hypothesis('a',1,'measure');l.hypothesis('b',1,'try')
   l.offer('a',2,'f','topic','claim','fixture:1',SHA)
   r=l.receive('b',2,'f')
   self.assertEqual(r['fact']['claim'],'claim')
   self.assertEqual(l.receive('b',2,'f')['event_id'],r['event_id'])
   a=l.adopt('b',3,'f',r['event_id'],SHA,'test:fixed','adopted')
   l.verify_adoption('v',1,a['event_id'],SHA,True,'test:pass')
   d=l.report();self.assertEqual(d['verified_adoptions'],1)
   self.assertEqual(d['receipts'],1)
   self.assertEqual(d['wire_bytes'],sum(len(x['wire'].encode()) for x in l.observe()['events']))
  with ReceiptLedger(self.path) as l:self.assertEqual(l.report(),d)
 def test_invalid_atomic(self):
  with ReceiptLedger(self.path,SPEC) as l:
   l.hypothesis('a',1,'measure');l.hypothesis('b',1,'try')
   l.offer('a',2,'f','topic','claim','fixture:1',SHA)
   before=l.report()
   for fn in [lambda:l.receive('a',3,'f'),lambda:l.adopt('b',2,'f','a:2',SHA,'x','adopted'),lambda:l.offer('b',2,'f2','t','c','r',SHA,['future']),lambda:l.hypothesis('a',3,'new')]:
    with self.assertRaises(ValueError):fn()
    self.assertEqual(l.report(),before)
 def test_conflicting_verdict(self):
  with ReceiptLedger(self.path,SPEC) as l:
   l.hypothesis('a',1,'measure');l.hypothesis('b',1,'try')
   l.offer('a',2,'f','topic','claim','fixture:1',SHA)
   r=l.receive('b',2,'f')
   a=l.adopt('b',3,'f',r['event_id'],SHA,'x','rejected')
   l.verify_adoption('v',1,a['event_id'],SHA,True,'test')
   self.assertEqual(l.report()['verified_adoptions'],0)
   self.assertEqual(l.report()['rejected_adoptions'],1)
   with self.assertRaises(ValueError):l.verify_adoption('v',2,a['event_id'],SHA,False,'other')
 def test_multiprocess(self):
  with ReceiptLedger(self.path,SPEC) as l:
   l.hypothesis('a',1,'measure');l.hypothesis('b',1,'try')
   l.offer('a',2,'f','topic','claim','fixture:1',SHA)
   code="""from receipt_ledger import ReceiptLedger
import sys
with ReceiptLedger(sys.argv[1]) as l: l.receive('b',2,'f')
"""
   procs=[subprocess.Popen([sys.executable,'-B','-c',code,self.path]) for _ in range(3)]
   self.assertEqual([p.wait(timeout=10) for p in procs],[0,0,0])
   self.assertEqual(l.report()['receipts'],1)
 def test_binding_receipt_parents_restart(self):
  with ReceiptLedger(self.path,SPEC) as l:
   for w in 'abc':l.hypothesis(w,1,'hyp')
   l.offer('a',2,'f','topic','claim','ref',SHA)
   r=l.receive('b',2,'f')
   l.offer('b',3,'g','topic','claim2','ref2',SHA,parents=['f',r['event_id']])
   a=l.adopt('b',4,'f',r['event_id'],SHA,'x','adopted')
   before=l.report()
   for f in [lambda:l.receive('b',5,'f'),lambda:l.adopt('c',2,'f',r['event_id'],SHA,'x','adopted'),lambda:l.verify_adoption('b',5,a['event_id'],SHA,True,'ref'),lambda:l.verify_adoption('v',1,a['event_id'],'b'*64,True,'ref'),lambda:l.verify_adoption('v',1,a['event_id'],SHA,1,'ref')]:
    with self.assertRaises(ValueError):f()
    self.assertEqual(l.report(),before)
   l.verify_adoption('v',1,a['event_id'],SHA,False,'failed')
   self.assertEqual(l.report()['verified_adoptions'],0)
   self.assertEqual(l.report()['failed_verifications'],1)
   l.observe()['events'][0]['event']['e'].clear()
   self.assertTrue(l.observe()['events'][0]['event']['e'])
 def test_unicode_and_large_seq(self):
  with ReceiptLedger(self.path,{'workers':['日本','台湾'],'verifiers':['審査']}) as l:
   l.hypothesis('日本',10**30,'公開仮説')
   l.hypothesis('台湾',1,'仮説')
   l.offer('日本',2,'成果','話題','観測事実','証拠',SHA)
   self.assertEqual(l.receive('台湾',2,'成果')['fact']['claim'],'観測事実')
   o=l.observe(limit=2); self.assertEqual(o['next_cursor'],2)
   self.assertEqual(l.observe(o['next_cursor'])['next_cursor'],4)
   self.assertEqual(l.report()['wire_bytes'],sum(len(x['wire'].encode('utf-8')) for x in l.observe()['events']))
