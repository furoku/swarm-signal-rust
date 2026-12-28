import unittest,tempfile,sqlite3,os
from pathlib import Path
from unittest.mock import patch
from hashlib import sha256
from journal_gate import Journal
from transport_gate import Server,Client
from auth_gate import sign_envelope,envelope_digest
from test_journal_gate import fixture,M,KEYS,ART

def large_fixture(count):
    events=[];prior={};seq={}
    h=sha256(ART).hexdigest()
    def emit(a,id,kind,**fields):
        seq[a]=seq.get(a,0)+1
        e=sign_envelope(M,dict(id=id,actor=a,run_id=M['run_id'],kind=kind,**fields),seq[a],prior.get(a,'0'*64),KEYS[a])
        prior[a]=envelope_digest(e);events.append(e)
    emit('A','hA','hypothesis',text='approach A');emit('B','hB','hypothesis',text='approach B')
    for i in range((count-4)//4):
        emit('B','o'+str(i),'offer',fact='fact'+str(i),recipients=['A'],evidence_sha256='f'*64)
        emit('A','r'+str(i),'receipt',offer='o'+str(i))
        emit('A','d'+str(i),'disposition',receipt='r'+str(i),artifact_sha256=h,outcome='adopted',reason='verified')
        emit('V','v'+str(i),'verdict',disposition='d'+str(i),artifact_sha256=h,passed=True,evidence_sha256='f'*64)
    emit('A','c','candidate',artifact_sha256=h);emit('V','f','final_verify',candidate='c',artifact_sha256=h,checks={'q':True},evidence_sha256='f'*64)
    return events

class Tests(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.path=Path(self.t.name)/'j.db';self.j=Journal(self.path,M,KEYS);self.e=fixture()
        for e in self.e:self.assertEqual(self.j.append(e)['status'],'ACCEPTED')
    def tearDown(self):self.j.close();self.t.cleanup()
    def test_detached_only_slice(self):
        self.j.events()
        import json
        with patch('journal_gate.json.loads',wraps=json.loads) as loads:
            n,rows=self.j.page(2,1)
            self.assertEqual((n,rows),(8,self.e[2:3]));self.assertEqual(loads.call_count,1)
        rows[0]['event']['recipients'].append('mutated')
        self.assertEqual(self.j.page(2,1),(8,self.e[2:3]))
    def test_bounds(self):
        self.assertEqual(self.j.page(8,1),(8,[]))
        for cursor,limit in [(-1,1),(9,1),(False,1),(0,True),(0,0),(0,101),(0.0,1)]:
            with self.assertRaises(ValueError):self.j.page(cursor,limit)
    def test_external_tamper(self):
        self.j.page(0,1)
        with sqlite3.connect(self.path) as db:db.execute("UPDATE records SET body=replace(body,'approach A','tampered') WHERE eid='hA'")
        with self.assertRaises(ValueError):self.j.page(7,1)
    def test_local_schema_reset(self):
        self.j.page(0,1);v=self.j.db.execute('PRAGMA schema_version').fetchone()[0]
        self.j.db.execute('DROP TABLE records');self.j.db.execute(f'PRAGMA schema_version={v}')
        with self.assertRaises(ValueError):self.j.page(0,1)
    def test_path_replace(self):
        self.j.page(0,1);p=self.path.with_name('new')
        j=Journal(p,M,KEYS);j.close();os.replace(p,self.path)
        with self.assertRaises(ValueError):self.j.page(0,1)
    def test_append_and_pending(self):
        p=self.path.with_name('p');r=Journal(p,M,KEYS);w=Journal(p,M,KEYS)
        try:
            self.assertEqual(r.page(0,5),(0,[]));w.append(self.e[3])
            self.assertEqual(r.page(0,1),(0,[]));w.append(self.e[0]);self.assertEqual(r.page(0,1),(1,self.e[:1]))
        finally:r.close();w.close()
    def test_tcp_cursor(self):
        s=Server(self.path,M,KEYS);addr=s.start()
        try:
            c=Client(addr,M,'A',KEYS['A'])
            self.assertEqual(c.events(3,2),dict(status='OK',events=self.e[3:5],cursor=5))
            self.assertEqual(c.events(8,100),dict(status='OK',events=[],cursor=8))
            self.assertEqual(c.events(9,1)['status'],'REJECTED')
        finally:s.stop()
    def test_large_cached_pages(self):
        p=self.path.with_name('big');j=Journal(p,M,KEYS);data=large_fixture(1000)
        try:
            for e in data:self.assertEqual(j.append(e)['status'],'ACCEPTED')
            self.assertEqual(j.audit(ART)['status'],'PASS')
            self.assertEqual(j.page(777,100),(1000,data[777:877]))
            import json
            with patch('journal_gate.json.loads',wraps=json.loads) as loads:
                self.assertEqual(j.page(999,100),(1000,data[-1:]));self.assertEqual(loads.call_count,1)
            with patch('journal_gate.json.loads',wraps=json.loads) as loads:
                self.assertEqual(j.page(500,100),(1000,data[500:600]));self.assertEqual(loads.call_count,100)
            self.assertEqual(j.events(),data)
        finally:j.close()
if __name__=='__main__':unittest.main()
