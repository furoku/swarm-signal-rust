import hashlib,tempfile,unittest
from pathlib import Path
from route_ledger import RoutedReceiptLedger
from multiswarm_observe import refresh
class TestMultiSwarmObserve(unittest.TestCase):
 def setUp(self):
    self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
    self.ps={k:self.root/(k+'.sqlite') for k in ('A','B')}
    spec={'workers':['a','b'],'verifiers':['v'],'profiles':{w:{'topics':['p'],'tags':['normal']} for w in ('a','b')}}
    for name,p in self.ps.items():
        with RoutedReceiptLedger(p,spec) as r:
            r.hypothesis('a',1,'own')
            r.offer('a',2,'same','p',name,'source',hashlib.sha256(name.encode()).hexdigest(),tags=['normal'])
 def fingerprint(self):
    return {str(p)+s:(f.read_bytes(),f.stat().st_mtime_ns) if (f:=Path(str(p)+s)).exists() else None for p in self.ps.values() for s in ('','-wal','-shm','-journal')}
 def test_collision_provenance_and_no_mutation(self):
    b=self.fingerprint();v=refresh(self.ps,{})
    self.assertEqual(b,self.fingerprint())
    self.assertNotEqual(v['sources']['A']['current']['offers'][0][-1],v['sources']['B']['current']['offers'][0][-1])
 def test_warning_receipt_is_not_verification(self):
    with RoutedReceiptLedger(self.ps['B']) as r:
        r.offer('a',3,'warning','p','bound','warning',hashlib.sha256(b'w').hexdigest(),tags=['policy'],priority='warning')
    h={};v=refresh(self.ps,h);self.assertEqual(v['sources']['B']['current']['warnings'][0]['eligible_receipts'],[['b',None]])
    with RoutedReceiptLedger(self.ps['B']) as r:
        r.hypothesis('b',1,'own');r.pull('b',2,1,request_id='w')
    v=refresh(self.ps,h);self.assertEqual(v['sources']['B']['current']['warnings'][0]['eligible_receipts'],[['b','b:2']]);self.assertEqual(v['sources']['B']['current']['counts']['verified_adoptions'],0)
 def test_unavailable_history_unchanged_and_no_creation(self):
    h={};x=refresh(self.ps,h);old=x['sources']['B']['observed_at'];p=self.ps['B'];q=p.with_suffix('.held');p.rename(q)
    v=refresh(self.ps,h);self.assertFalse(p.exists());self.assertEqual(v['sources']['B']['status'],'unavailable');self.assertIsNone(v['sources']['B']['current']);self.assertEqual(v['sources']['B']['last_known']['observed_at'],old)
    q.rename(p);v=refresh(self.ps,h);self.assertEqual(v['sources']['B']['status'],'observed')
