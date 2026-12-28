"""Local indexed evidence exchange atop DurableLedger's canonical event log."""
import json
import re

try:
    from .durable_signal import DurableLedger, _UNSET, MAX_CURSOR, MAX_PAGE_SIZE
    from .signal_demo import event, _normalize
except ImportError:
    from durable_signal import DurableLedger, _UNSET, MAX_CURSOR, MAX_PAGE_SIZE
    from signal_demo import event, _normalize

_TOPIC = "json_extract(wire,'$.topic')"
_WORKER = "json_extract(wire,'$.worker')"
_EVIDENCE = "json_extract(wire,'$.kind')='message' AND json_extract(wire,'$.channel')='evidence'"
_HYPOTHESIS = "json_extract(wire,'$.kind')='message' AND json_extract(wire,'$.channel')='hypothesis'"

def _bounded_text(value, label, maximum):
    if type(value) is not str or not value.strip() or len(value) > maximum:
        raise ValueError(f"{label} must be nonblank text of at most {maximum} characters")
    return value

def _worker_text(value):
    # Retain Ledger's valid worker identifiers without an additional length cap.
    if type(value) is not str or not value.strip():
        raise ValueError("worker must be nonblank text")
    return value

def _tokens(value):
    return frozenset(re.findall(r"\w+", value.casefold()))

class EvidenceBus(DurableLedger):
    """Committed hypothesis and topic-scoped evidence, plus operator audit."""
    def __init__(self, path, budget=_UNSET):
        super().__init__(path, budget)
        try:
            with self._transaction(write=True):
                self._db.execute(
                    f"CREATE INDEX IF NOT EXISTS bus_topic_idx ON events({_TOPIC},cursor) WHERE {_EVIDENCE}")
                self._db.execute(
                    f"CREATE UNIQUE INDEX IF NOT EXISTS bus_hypothesis_idx ON events({_WORKER}) WHERE {_HYPOTHESIS}")
        except BaseException:
            self.close()
            raise

    def publish(self, worker, sequence, topic, summary, evidence, *, units=0, parents=()):
        _worker_text(worker)
        _bounded_text(topic,"topic",100)
        _bounded_text(summary,"summary",1000)
        _bounded_text(evidence,"evidence",2000)
        if type(parents) not in (tuple,list) or len(parents)>16:
            raise ValueError("parents must be a list or tuple of at most 16 IDs")
        for parent in parents:
            _bounded_text(parent,"parent ID",200)
        return self.append(event(worker,"message",sequence,channel="evidence",
                                 topic=topic,summary=summary,evidence=evidence,
                                 units=units,parents=list(parents)))

    def hypothesis(self, worker, sequence, text):
        _worker_text(worker)
        _bounded_text(text,"hypothesis",2000)
        wire,item = _normalize(event(worker,"message",sequence,
                                     channel="hypothesis",text=text))
        with self._transaction(write=True):
            existing=self._db.execute(
                f"SELECT wire FROM events WHERE {_HYPOTHESIS} AND {_WORKER}=?", (worker,)).fetchone()
            if existing:
                if existing[0]==wire:
                    return False
                raise ValueError("first hypothesis is immutable")
            accepted=self._refresh().append(item)
            if accepted:
                self._cursor=self._db.execute(
                    "INSERT INTO events(event_id,wire) VALUES(?,?)",
                    (item["event_id"],wire)).lastrowid
        return accepted

    def search(self, worker, topic, query="", limit=10):
        _worker_text(worker)
        _bounded_text(topic,"topic",100)
        if type(query) is not str or len(query)>2000:
            raise ValueError("query must be text of at most 2000 characters")
        if type(limit) is not int or not 1<=limit<=50:
            raise ValueError("search limit must be 1..50")
        terms=_tokens(query)
        def score(summary,evidence):
            return len(terms & (_tokens(summary)|_tokens(evidence)))
        self._check()
        self._db.create_function("bus_score",2,score,deterministic=True)
        with self._transaction():
            if self._db.execute(
                f"SELECT 1 FROM events WHERE {_HYPOTHESIS} AND {_WORKER}=?", (worker,)).fetchone() is None:
                raise ValueError("record an independent hypothesis before search")
            base=f"SELECT cursor,wire FROM events WHERE {_EVIDENCE} AND {_TOPIC}=? AND {_WORKER}<>?"
            if query:
                rank="bus_score(json_extract(wire,'$.summary'),json_extract(wire,'$.evidence'))"
                sql=f"{base} AND {rank}>0 ORDER BY {rank} DESC,cursor DESC LIMIT ?"
            else:
                sql=f"{base} ORDER BY cursor DESC LIMIT ?"
            return [{"cursor":cursor,"event":json.loads(wire)} for cursor,wire in
                    self._db.execute(sql,(topic,worker,limit))]

    def poll(self, topic, cursor=0, limit=100):
        _bounded_text(topic,"topic",100)
        if type(cursor) is not int or not 0<=cursor<=MAX_CURSOR:
            raise ValueError("cursor must be a nonnegative SQLite integer")
        if type(limit) is not int or not 1<=limit<=MAX_PAGE_SIZE:
            raise ValueError(f"limit must be 1..{MAX_PAGE_SIZE}")
        with self._transaction():
            items=[{"cursor":n,"event":json.loads(wire)} for n,wire in self._db.execute(
                f"SELECT cursor,wire FROM events WHERE {_EVIDENCE} AND {_TOPIC}=? AND cursor>? ORDER BY cursor LIMIT ?",
                (topic,cursor,limit))]
            next_cursor=items[-1]["cursor"] if items else max(
                cursor,self._db.execute("SELECT COALESCE(MAX(cursor),0) FROM events").fetchone()[0])
        return {"events":items,"next_cursor":next_cursor}

    def observe(self,cursor=0,limit=100):
        return self.events_after(cursor,limit)
