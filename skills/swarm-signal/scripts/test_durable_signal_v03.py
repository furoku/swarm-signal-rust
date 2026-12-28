"""v0.3 SQLite durable ledger acceptance tests (local subprocesses only)."""
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

from signal_demo import Ledger, event
from durable_signal import DurableLedger


def run_worker(code, *args):
    return subprocess.Popen(
        [sys.executable, '-B', '-c', code, *map(str, args)],
        cwd=Path(__file__).resolve().parent,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def join(p):
    try:
        out, err = p.communicate(timeout=10)
    except subprocess.TimeoutExpired:
        p.kill()
        p.communicate()
        raise
    if p.returncode:
        raise AssertionError(f'worker return {p.returncode}: {err}')
    return out


class DurableTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'ledger.sqlite'

    def test_restart_and_budget(self):
        with DurableLedger(self.path, budget=10) as ledger:
            self.assertTrue(ledger.append(event('a', 'started', 1, units=2)))
            first = ledger.snapshot()
        with DurableLedger(self.path) as reopened:
            self.assertEqual(reopened.snapshot(), first)
            self.assertEqual(reopened.status()['budget'], 10)
        with self.assertRaises(ValueError):
            DurableLedger(self.path, budget=11)
        with self.assertRaises(ValueError):
            DurableLedger(self.path, budget=None)

    def test_cursor_and_stale_reader(self):
        with DurableLedger(self.path) as a, DurableLedger(self.path) as b:
            self.assertTrue(a.append(event('x', 'started', 1)))
            self.assertTrue(b.append(event('x', 'progress', 3, units=2)))
            self.assertEqual(a.status()['gaps']['x'], [2])
            self.assertTrue(a.append(event('x', 'progress', 2)))
            first = b.events_after(0, 2)
            self.assertEqual([x['event']['sequence'] for x in first['events']], [1, 3])
            second = b.events_after(first['next_cursor'], 2)
            self.assertEqual([x['event']['sequence'] for x in second['events']], [2])
            empty = a.events_after(second['next_cursor'], 2)
            self.assertEqual(empty, {'events': [], 'next_cursor': second['next_cursor']})
            self.assertEqual(b.snapshot(), a.snapshot())
        with DurableLedger(self.path) as a:
            self.assertEqual(a.events_after(first['next_cursor'])['events'], second['events'])

    def test_invalid_and_conflicting_events_do_not_poison_cache_or_cursor(self):
        with DurableLedger(self.path) as a, DurableLedger(self.path) as b:
            e = event('x','candidate',1,candidate='C',evidence={'x': True},units=1)
            a.append(e)
            before = b.snapshot()
            first = b.events_after()
            with self.assertRaises(ValueError):
                b.append(dict(e, evidence={'x':1}, units=100))
            with self.assertRaises(ValueError):
                a.append(event('y','candidate',1,candidate='C',evidence='oops',units=100))
            with self.assertRaises(ValueError):
                a.append(event('x','progress',2,units=-1))
            self.assertFalse(b.append(e))
            self.assertEqual(a.snapshot(), before)
            self.assertEqual(a.events_after(), first)
            a.append(event('x','progress',2,units=1))
            self.assertEqual(b.status()['units'], 2)

    def test_subprocess_writers_race_duplicates_and_winner(self):
        with DurableLedger(self.path) as a:
            for w in ('a','b'):
                a.append(event(w,'started',1))
                a.append(event(w,'candidate',2,candidate=w,evidence=w))
            code = '''
from durable_signal import DurableLedger
from signal_demo import event
import sys
with DurableLedger(sys.argv[1]) as l:
    print(l.append(event('same','progress',1,units=7)))
    l.append(event('verifier'+sys.argv[2],'verified',1,candidate=sys.argv[2],passed=True,evidence='independent'))
'''
            p = run_worker(code,self.path,'a')
            q = run_worker(code,self.path,'b')
            self.assertEqual(sorted([join(p).strip(),join(q).strip()]), ['False','True'])
            s = a.status()
            self.assertIn(s['winner'], ['a','b'])
            self.assertEqual(s['units'],7)
            self.assertEqual(s['stop_reason'],'winner')
            self.assertEqual(s['pending_stop'], ['a','b'])
            # Late start cannot convert into new running lane.
            a.append(event('new','started',1,units=3))
            self.assertNotIn('new',a.status()['workers'])
            self.assertEqual(a.status()['units'],10)
            a.append(event('a','stop_ack',3))
            self.assertEqual(a.status()['pending_stop'], ['b'])
            self.assertEqual(Ledger.replay(a.snapshot()).status(),a.status())

    def test_process_death_during_transaction_rolls_back(self):
        with DurableLedger(self.path) as a:
            a.append(event('before','started',1))
        code = '''
import sqlite3, os, sys
c=sqlite3.connect(sys.argv[1],isolation_level=None)
c.execute('BEGIN IMMEDIATE')
# Deliberate interruption during a database transaction, not an API operation.
c.execute("INSERT INTO events(event_id,wire) VALUES('bad:1','invalid')")
os._exit(9)
'''
        p = run_worker(code,self.path)
        p.communicate(timeout=10)
        self.assertEqual(p.returncode,9)
        with DurableLedger(self.path) as a:
            self.assertEqual(a.status()['event_count'],1)
            a.append(event('before','finished',2))
            self.assertEqual(a.status()['workers']['before'],'finished')

    def test_snapshot_detached_and_validation(self):
        with DurableLedger(self.path) as a:
            e=event('x','candidate',1,candidate='C',evidence={'nested':[True]})
            a.append(e)
            e['evidence']['nested'].append(1)
            snap=a.snapshot()
            snap['events'][0]['evidence']['nested'].append('bad')
            self.assertEqual(a.snapshot()['events'][0]['evidence']['nested'],[True])
            for cursor,limit in [(-1,1),(True,1),(0,0),(0,True),(0,10001)]:
                with self.assertRaises(ValueError):
                    a.events_after(cursor,limit)

    def test_roots_concurrent_init_and_1000_events(self):
        code = '''
from durable_signal import DurableLedger
from signal_demo import event
import sys
with DurableLedger(sys.argv[1],budget=10000) as l:
    for i in range(500):
        l.append(event(sys.argv[2],'progress',i+1,units=1))
'''
        p=run_worker(code,self.path,'one')
        q=run_worker(code,self.path,'two')
        join(p); join(q)
        with DurableLedger(self.path) as a:
            self.assertEqual(a.status()['event_count'],1000)
            self.assertEqual(a.status()['units'],1000)
            got=a.events_after(0,1000)
            self.assertEqual([i['cursor'] for i in got['events']], list(range(1,1001)))
            self.assertEqual(got['next_cursor'],1000)


if __name__ == '__main__':
    unittest.main()
