import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from route_ledger import RoutedReceiptLedger
from ready_probe import ReadyProbe

SPEC=dict(workers=["a","b","c","d"],verifiers=["v"],profiles={
 "a":dict(topics=["topic"],tags=["x"]),"b":dict(topics=["topic"],tags=["x"]),
 "c":dict(topics=["topic"],tags=["z"]),"d":dict(topics=["other"],tags=["x"])})
SHA=hashlib.sha256(b"artifact").hexdigest()

class ProbeTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=Path(self.tmp.name)/"source.db"
        self.r=RoutedReceiptLedger(self.path,SPEC)
        for w in ("a","b","c"):self.r.hypothesis(w,1,"independent")
        self.p=ReadyProbe(self.path)
    def tearDown(self):
        self.p.close();self.r.close();self.tmp.cleanup()
    def offer(self,n,f,tags=("x",),priority="normal"):
        self.r.offer("a",n,f,"topic","secret claim","proof",SHA,tags=tags,priority=priority)
    def test_live_updates_and_cursor_is_not_receipt(self):
        self.assertEqual(self.p.probe("b"),{"cursor":3,"ready":False,"warning":False})
        self.offer(2,"f1")
        a=self.p.probe("b")
        self.assertEqual(a,{"cursor":4,"ready":True,"warning":False})
        self.assertEqual(a,self.p.probe("b",a["cursor"]))
        self.assertFalse(self.p.probe("a")["ready"])
        self.assertFalse(self.p.probe("c")["ready"])
        self.r.pull("b",2)
        self.assertFalse(self.p.probe("b",a["cursor"])["ready"])
        self.offer(3,"warning",("other",),"warning")
        self.assertTrue(self.p.probe("b")["warning"])
        self.assertTrue(self.p.probe("c")["warning"])
    def test_invalid_and_no_mutation(self):
        self.offer(2,"f1")
        base=self.r.report()
        for w,c in [("d",0),("v",0),("unknown",0),("b",True),("b",-1),("b",10000)]:
            with self.assertRaises(ValueError):self.p.probe(w,c)
        for _ in range(10):self.p.probe("b")
        self.assertEqual(self.r.report(),base)
        self.r.close()
        before=self.path.read_bytes()
        with ReadyProbe(self.path) as p:self.assertTrue(p.probe("b")["ready"])
        self.assertEqual(before,self.path.read_bytes())
        with self.assertRaises(ValueError):ReadyProbe(Path(self.tmp.name)/"missing.db")
    def test_thread_and_process_reads(self):
        self.offer(2,"f1")
        with ThreadPoolExecutor(max_workers=4) as pool:
            rows=list(pool.map(lambda _:self.p.probe("b"),range(20)))
        self.assertTrue(all(x==rows[0] for x in rows))
        code="""from ready_probe import ReadyProbe
import sys,json
with ReadyProbe(sys.argv[1]) as p:print(json.dumps(p.probe('b')))
"""
        r=subprocess.check_output([sys.executable,"-B","-c",code,str(self.path)],cwd=Path(__file__).parent)
        self.assertEqual(json.loads(r),rows[0])
    def test_corrupt_source_fail_closed(self):
        self.offer(2,"f1")
        self.assertTrue(self.p.probe("b")["ready"])
        with sqlite3.connect(self.path) as raw:
            raw.execute("UPDATE route_journal SET wire='[bad' WHERE cursor=1")
        with self.assertRaises(ValueError):self.p.probe("b")

    def test_uncommitted_warning_is_not_visible(self):
        old=self.p.probe("b")
        with self.assertRaises(RuntimeError):
            with self.r._transaction(write=True):
                self.offer(2,"uncommitted",("z",),"warning")
                self.assertEqual(self.p.probe("b"),old)
                raise RuntimeError("rollback fixture")
        self.assertEqual(self.p.probe("b"),old)
        self.offer(2,"committed",("z",),"warning")
        self.assertTrue(self.p.probe("b",old["cursor"])["warning"])

    def test_bad_database_and_nonmatching_topic(self):
        self.r.offer("a",2,"wrong","other","secret","proof",SHA,tags=["x"],priority="warning")
        self.assertEqual(set(self.p.probe("b")),{"cursor","ready","warning"})
        self.assertFalse(self.p.probe("b")["warning"])
        other=Path(self.tmp.name)/"other.db"
        with sqlite3.connect(other) as db:db.execute("CREATE TABLE dummy(id INT)")
        with self.assertRaises(ValueError):ReadyProbe(other)
