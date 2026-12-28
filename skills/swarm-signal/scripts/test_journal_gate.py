import unittest, tempfile, sqlite3, threading
from pathlib import Path
from hashlib import sha256
from copy import deepcopy
from auth_gate import sign_envelope,envelope_digest
from journal_gate import Journal

ART=b'candidate'; H=sha256(ART).hexdigest(); X='f'*64
KEYS={a:sha256(('dummy-'+a).encode()).digest() for a in 'ABV'}
M=dict(run_id='run',workers=['A','B'],verifiers=['V'],criteria=['q'],candidate_worker='A')
def fixture():
    data=[
        ('hA','A','hypothesis',dict(text='approach A')),
        ('hB','B','hypothesis',dict(text='approach B')),
        ('offer','B','offer',dict(fact='fact',recipients=['A'],evidence_sha256=X)),
        ('receipt','A','receipt',dict(offer='offer')),
        ('disposition','A','disposition',dict(receipt='receipt',artifact_sha256=H,outcome='adopted',reason='OK')),
        ('verdict','V','verdict',dict(disposition='disposition',artifact_sha256=H,evidence_sha256=X,passed=True)),
        ('candidate','A','candidate',dict(artifact_sha256=H)),
        ('final','V','final_verify',dict(candidate='candidate',artifact_sha256=H,evidence_sha256=X,checks={'q':True})),
    ]
    out=[]; state={}
    for i,a,k,p in data:
        seq,prev=state.get(a,(0,'0'*64));e=sign_envelope(M,dict(id=i,actor=a,kind=k,run_id='run',**p),seq+1,prev,KEYS[a]);out.append(e);state[a]=(seq+1,envelope_digest(e))
    return out
class Tests(unittest.TestCase):
    def setUp(self):
        self.dir=tempfile.TemporaryDirectory();self.path=Path(self.dir.name)/'ledger.sqlite'
        self.j=Journal(self.path,M,KEYS);self.e=fixture()
    def tearDown(self):
        self.j.close();self.dir.cleanup()
    def expect(self,x,status):
        self.assertEqual(self.j.append(x)['status'],status)
    def test_pass_reopen(self):
        for e in self.e:self.expect(e,'ACCEPTED')
        self.assertEqual(self.j.audit(ART)['status'],'PASS')
        self.j.close();self.j=Journal(self.path,M,KEYS)
        self.assertEqual(self.j.events(),self.e);self.assertEqual(self.j.audit(ART)['status'],'PASS')
    def test_pending_reopen_exact(self):
        self.expect(self.e[3],'GAP')
        self.assertEqual(self.j.events(),[])
        self.j.close();self.j=Journal(self.path,M,KEYS)
        conflict=deepcopy(self.e[3]);conflict['event']['id']='r2'
        conflict=sign_envelope(M,conflict['event'],conflict['sequence'],conflict['previous'],KEYS['A'])
        self.expect(conflict,'REJECTED')
        for e in self.e[:3]:self.expect(e,'ACCEPTED')
        self.assertEqual(len(self.j.events()),3)
        self.assertEqual(self.j.audit(ART)['status'],'BLOCKED')
        self.expect(self.e[3],'ACCEPTED');self.expect(self.e[3],'DUPLICATE')
        for e in self.e[4:]:self.expect(e,'ACCEPTED')
        self.assertEqual(self.j.audit(ART)['status'],'PASS')
    def test_forgery_and_conflict(self):
        invalid=deepcopy(self.e[3]);invalid['mac']=X
        self.expect(invalid,'REJECTED')
        self.expect(self.e[3],'GAP')
        self.expect(self.e[0],'ACCEPTED')
        conflict=sign_envelope(M,dict(self.e[0]['event'],text='other'),1,'0'*64,KEYS['A'])
        self.expect(conflict,'REJECTED')
        self.expect(self.e[3],'ACCEPTED')
    def test_wrong_manifest_and_keys(self):
        for m,k in [(dict(M,run_id='wrong'),KEYS),(M,dict(KEYS,A=b'a'*32)),(M,dict(KEYS,A=KEYS['B']+b'\\0'))]:
            with self.assertRaises(Exception):Journal(self.path,m,k)
        self.expect(self.e[0],'ACCEPTED')
    def test_concurrent(self):
        barrier=threading.Barrier(2);out=[]
        def work():
            j=Journal(self.path,M,KEYS);barrier.wait();out.append(j.append(self.e[0])['status']);j.close()
        threads=[threading.Thread(target=work) for _ in range(2)]
        for t in threads:t.start()
        for t in threads:t.join(5)
        self.assertEqual(sorted(out),['ACCEPTED','DUPLICATE'])
        self.assertEqual(self.j.events(),self.e[:1])
    def test_tamper_suffix(self):
        for e in self.e:self.expect(e,'ACCEPTED')
        # Remove final accepted row without assuming table column names.
        with sqlite3.connect(self.path) as db:
            table=next(n for n, in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'records'"))
            db.execute('DELETE FROM '+table+' WHERE eid=?',('final',))
        self.assertEqual(self.j.audit(ART)['status'],'BLOCKED')
    def test_cross_actor_order_tamper(self):
        for e in self.e:self.expect(e,'ACCEPTED')
        # Both initial hypotheses can validly precede offers in either order.
        # Reordering persisted commit order must nevertheless be detected.
        with sqlite3.connect(self.path) as db:
            db.execute("UPDATE records SET commit_no=99 WHERE eid='hA'")
            db.execute("UPDATE records SET commit_no=1 WHERE eid='hB'")
            db.execute("UPDATE records SET commit_no=2 WHERE eid='hA'")
        self.assertEqual(self.j.audit(ART)['status'],'BLOCKED')
    def test_mutated_payload(self):
        for e in self.e:self.expect(e,'ACCEPTED')
        with sqlite3.connect(self.path) as db:db.execute("UPDATE records SET body=replace(body,'approach A','tampered') WHERE eid='hA'")
        self.assertEqual(self.j.audit(ART)['status'],'BLOCKED')
    def test_pending_conflict_same_id(self):
        self.expect(self.e[3],'GAP')
        e=sign_envelope(M,dict(self.e[1]['event'],id='receipt'),1,'0'*64,KEYS['B'])
        self.expect(e,'REJECTED');self.assertEqual(self.j.events(),[])
    def test_key_material_not_persisted(self):
        self.expect(self.e[0],'ACCEPTED')
        for p in self.path.parent.iterdir():
            data=p.read_bytes()
            for key in KEYS.values():
                self.assertNotIn(key,data);self.assertNotIn(key.hex().encode(),data)
if __name__=='__main__':unittest.main()
