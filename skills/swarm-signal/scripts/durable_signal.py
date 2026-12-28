"""SQLite WAL event store for local cooperating processes.

Single append log; ordering/acceptance is serialized by BEGIN IMMEDIATE.
Projection is the original Ledger, refreshed from committed rows. This is
not a remote broker and does not assert actual agent process termination.
"""
from contextlib import contextmanager
import json
import os
import sqlite3
import time

try:
    from .signal_demo import Ledger, _normalize
except ImportError:  # standalone script directory
    from signal_demo import Ledger, _normalize

_UNSET = object()
_DB_VERSION = 1
MAX_PAGE_SIZE = 10_000
MAX_CURSOR = (1 << 63) - 1


class DurableLedger:
    """A process-local connection to a persistent, atomic event ledger.

    Each process must construct its own instance. Omit budget on reopen to
    inherit the stored one; an explicitly supplied (including None) budget
    must agree. No event or cursor is published until its transaction commits.
    """

    def __init__(self, path, budget=_UNSET):
        if budget is not _UNSET:
            Ledger(budget=budget)  # validate before creating/changing a file
        self._pid = os.getpid()
        self._db = sqlite3.connect(os.fspath(path), timeout=5, isolation_level=None)
        self._projection = None
        self._cursor = 0
        try:
            self._db.execute("PRAGMA busy_timeout=5000")
            self._enable_wal()
            self._db.execute("PRAGMA synchronous=FULL")
            with self._transaction(write=True):
                self._db.execute(
                    "CREATE TABLE IF NOT EXISTS ledger_meta ("
                    "id INTEGER PRIMARY KEY CHECK(id=1), schema_version INTEGER NOT NULL, "
                    "budget_json TEXT NOT NULL)"
                )
                self._db.execute(
                    "CREATE TABLE IF NOT EXISTS events ("
                    "cursor INTEGER PRIMARY KEY AUTOINCREMENT, "
                    "event_id TEXT NOT NULL UNIQUE, wire TEXT NOT NULL)"
                )
                row = self._db.execute(
                    "SELECT schema_version,budget_json FROM ledger_meta WHERE id=1"
                ).fetchone()
                if row is None:
                    chosen = None if budget is _UNSET else budget
                    self._db.execute(
                        "INSERT INTO ledger_meta(id,schema_version,budget_json) VALUES(1,?,?)",
                        (_DB_VERSION, json.dumps(chosen)))
                else:
                    if row[0] != _DB_VERSION:
                        raise ValueError("unsupported ledger database version")
                    chosen = json.loads(row[1])
                    Ledger(budget=chosen)
                    if budget is not _UNSET and budget != chosen:
                        raise ValueError("stored budget cannot be overridden")
                self._budget = chosen
        except BaseException:
            self._db.close()
            self._db = None
            raise

    def _enable_wal(self):
        # First-open concurrent writers can race the WAL-mode transition
        # itself. SQLite may return SQLITE_BUSY immediately here in spite
        # of busy_timeout. Retry only contention, on this same local DB.
        deadline = time.monotonic() + 5
        while True:
            try:
                mode = self._db.execute("PRAGMA journal_mode=WAL").fetchone()[0]
                if mode.lower() != "wal":
                    raise ValueError("durable ledger needs a WAL-capable disk file")
                return
            except sqlite3.OperationalError as exc:
                code = getattr(exc, "sqlite_errorcode", 0)
                if (code & 255) not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                    raise
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.01)

    def _check(self):
        if self._db is None:
            raise RuntimeError("ledger is closed")
        if os.getpid() != self._pid:
            raise RuntimeError("open an independent DurableLedger in each process")

    @contextmanager
    def _transaction(self, write=False):
        self._check()
        self._db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        try:
            yield
            self._db.execute("COMMIT")
        except BaseException:
            # The projection may already include an uncommitted append. It
            # must never leak into a later read or write after a failure.
            self._projection = None
            self._cursor = 0
            if self._db.in_transaction:
                self._db.execute("ROLLBACK")
            raise

    def _refresh(self):
        """Under a transaction, replay only committed tail rows."""
        if self._projection is None:
            self._projection = Ledger(self._budget)
            self._cursor = 0
        for cursor, eid, wire in self._db.execute(
                "SELECT cursor,event_id,wire FROM events WHERE cursor>? ORDER BY cursor",
                (self._cursor,)):
            item = json.loads(wire)
            if item.get("event_id") != eid or not self._projection.append(item):
                raise ValueError("invalid persisted event stream")
            self._cursor = cursor
        return self._projection

    def append(self, event):
        """Validate and serialize acceptance; identical duplicates are no-ops."""
        wire, item = _normalize(event)
        with self._transaction(write=True):
            projection = self._refresh()
            accepted = projection.append(item)
            if accepted:
                self._cursor = self._db.execute(
                    "INSERT INTO events(event_id,wire) VALUES(?,?)",
                    (item["event_id"], wire)).lastrowid
        return accepted

    def status(self):
        """Derived, detached projection of a consistent committed snapshot."""
        with self._transaction():
            result = self._refresh().status()
        return result

    def snapshot(self):
        """Detached, replayable event snapshot with original budget."""
        with self._transaction():
            result = self._refresh().snapshot()
        return result

    def events_after(self, cursor=0, limit=100):
        """Bounded chronological page; cursor is exclusive and restart-safe."""
        if type(cursor) is not int or not 0 <= cursor <= MAX_CURSOR:
            raise ValueError("cursor must be a nonnegative SQLite integer")
        if type(limit) is not int or not 1 <= limit <= MAX_PAGE_SIZE:
            raise ValueError(f"limit must be 1..{MAX_PAGE_SIZE}")
        with self._transaction():
            items = [
                {"cursor": n, "event": json.loads(wire)}
                for n, wire in self._db.execute(
                    "SELECT cursor,wire FROM events WHERE cursor>? "
                    "ORDER BY cursor LIMIT ?", (cursor, limit))
            ]
        return {"events": items, "next_cursor": items[-1]["cursor"] if items else cursor}

    def close(self):
        if self._db is not None:
            self._check()
            self._db.close()
            self._db = None
            self._projection = None
            self._cursor = 0

    def __enter__(self):
        self._check()
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()
