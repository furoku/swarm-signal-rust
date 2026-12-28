import unittest,tempfile,sqlite3,os,threading
from pathlib import Path
from unittest.mock import patch
from journal_gate import Journal
from transport_gate import Server,Client
from test_journal_gate import fixture,M,KEYS,ART

class Tests(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.path=Path(self.t.name)/'j.db'
        self.j=Journal(self.path,M,KEYS);self.e=fixture()
        for e in self.e:self.assertEqual(self.j.append(e)['status'],'ACCEPTED')
    def tearDown(self):self.j.close();self.t.cleanup()
    def test_detached_hit(self):
        a=self.j.events();a[0]['event']['text']='tampered caller'
        with patch.object(self.j,'_snapshot',side_effect=AssertionError('uncached replay')):
            self.assertEqual(self.j.events(),self.e)
    def test_local_tamper(self):
        self.j.events();self.j.db.execute("UPDATE records SET body=replace(body,'approach A','tampered') WHERE eid='hA'")
        with self.assertRaises(ValueError):self.j.events()
        self.assertEqual(self.j.audit(ART)['status'],'BLOCKED')
    def test_external_tamper(self):
        self.j.events()
        with sqlite3.connect(self.path) as db:db.execute("UPDATE records SET body=replace(body,'approach A','tampered') WHERE eid='hA'")
        with self.assertRaises(ValueError):self.j.events()
        self.assertEqual(self.j.audit(ART)['status'],'BLOCKED')
    def test_path_replacement(self):
        self.j.events();new=self.path.with_name('replacement')
        replacement=Journal(new,M,KEYS);replacement.close();os.replace(new,self.path)
        with self.assertRaises(ValueError):self.j.events()
        self.assertEqual(self.j.audit(ART)['status'],'BLOCKED')
    def test_schema_version_rollback_not_stale(self):
        self.j.events()
        v=self.j.db.execute('PRAGMA schema_version').fetchone()[0]
        sql=self.j.db.execute("SELECT sql FROM sqlite_master WHERE name='records'").fetchone()[0]
        self.j.db.execute('DROP TABLE records');self.j.db.execute(sql)
        self.j.db.execute(f'PRAGMA schema_version={v}')
        with self.assertRaises(ValueError):self.j.events()
        self.assertEqual(self.j.audit(ART)['status'],'BLOCKED')
    def test_temp_shadowing(self):
        self.j.events();self.j.db.execute('CREATE TEMP TABLE records AS SELECT * FROM main.records WHERE 0')
        with self.assertRaises(ValueError):self.j.events()
        self.assertEqual(self.j.audit(ART)['status'],'BLOCKED')
    def test_tcp_path_replacement(self):
        s=Server(self.path,M,KEYS);addr=s.start()
        try:
            c=Client(addr,M,'A',KEYS['A']);self.assertEqual(c.events()['status'],'OK')
            new=self.path.with_name('replacement')
            other=Journal(new,M,KEYS);other.close();os.replace(new,self.path)
            self.assertEqual(c.events()['status'],'REJECTED')
        finally:s.stop()
    def test_pending_update(self):
        p=self.path.with_name('pending');a=Journal(p,M,KEYS);b=Journal(p,M,KEYS)
        try:
            self.assertEqual(a.events(),[])
            b.append(self.e[3]);self.assertEqual(a.events(),[]);self.assertEqual(a.audit(ART)['status'],'BLOCKED')
            b.append(self.e[0]);self.assertEqual(a.events(),self.e[:1])
        finally:a.close();b.close()
    def test_tcp_poll_replay_cache(self):
        s=Server(self.path,M,KEYS);addr=s.start()
        try:
            c=Client(addr,M,'A',KEYS['A'])
            self.assertEqual(c.events()['events'],self.e)
            self.assertEqual(c.events()['events'],self.e)
            with sqlite3.connect(self.path) as db:db.execute("UPDATE records SET body=replace(body,'approach A','tampered') WHERE eid='hA'")
            self.assertEqual(c.events()['status'],'REJECTED')
        finally:s.stop()
    def test_concurrent_tcp(self):
        s=Server(self.path,M,KEYS);addr=s.start();out=[]
        def work():
            c=Client(addr,M,'A',KEYS['A'])
            out.extend(c.events()['status'] for _ in range(3))
        threads=[threading.Thread(target=work) for _ in range(4)]
        try:
            for t in threads:t.start()
            for t in threads:t.join(5)
            self.assertEqual(out,['OK']*12)
        finally:s.stop()
    def test_memory(self):
        j=Journal(':memory:',M,KEYS)
        try:
            j.append(self.e[0]);j.events()
            with patch.object(j,'_snapshot',side_effect=AssertionError('uncached replay')):
                self.assertEqual(j.events(),self.e[:1])
        finally:j.close()
if __name__=='__main__':unittest.main()
