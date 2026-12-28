"""Read-only local readiness from the accepted routed receipt source."""
import json
import os
import sqlite3
import threading
from pathlib import Path

try:
    from .route_ledger import RoutedReceiptLedger, config
    from .receipt_ledger import _spec, _wire, _text
except ImportError:
    from route_ledger import RoutedReceiptLedger, config
    from receipt_ledger import _spec, _wire, _text


class _ReadOnlyProjection(RoutedReceiptLedger):
    """Reuse the accepted projection/replay, not its schema-writing constructor."""
    def __init__(self,path):
        self._pid=os.getpid()
        self._outer=False
        self._cursor=0
        self._projection=None
        self._clear_routes()
        self._cached_version=None
        self._db=sqlite3.connect(path.as_uri()+"?mode=ro",uri=True,timeout=5,
                                 isolation_level=None,check_same_thread=False)
        try:
            self._db.execute("PRAGMA query_only=ON")
            self._db.execute("PRAGMA busy_timeout=5000")
            with self._transaction():
                self._manifest()
        except BaseException:
            self._db.close()
            self._db=None
            raise

    def _manifest(self):
        base=self._db.execute("SELECT spec FROM receipt_manifest WHERE id=1").fetchone()
        route=self._db.execute("SELECT wire FROM route_manifest WHERE id=1").fetchone()
        if base is None or route is None:raise ValueError("missing source manifests")
        roles=_spec(json.loads(base[0]))
        profiles=config(dict(roles,profiles=json.loads(route[0])))[1]
        if _wire(roles)!=base[0] or _wire(profiles)!=route[0]:
            raise ValueError("invalid canonical source manifest")
        if hasattr(self,"_spec") and (self._spec!=roles or self._profiles!=profiles):
            raise ValueError("source configuration changed")
        self._spec=roles
        self._profiles=profiles

    def snapshot_probe(self,worker,after_cursor):
        # SQLite data_version changes on commits by any other connection.
        # Rebuild historical wire after a change (including non-append
        # tamper), while stable repeated probes reuse the accepted projection.
        # If a writer races the read boundary, retry with a fresh snapshot
        # rather than certify a possibly mixed version.
        for _ in range(3):
            version=self._db.execute("PRAGMA data_version").fetchone()[0]
            with self._transaction():
                self._manifest()
                if self._cached_version!=version or self._projection is None:
                    self._projection=None
                    self._cursor=0
                    self._clear_routes()
                self._refresh_routes()
                if set(self._meta)!={r["cursor"] for r in self._facts.values()}:
                    raise ValueError("source offers lack exact routing metadata")
                if worker not in self._profiles or worker not in self._hyp:
                    raise ValueError("registered worker with independent hypothesis required")
                if after_cursor>self._cursor:
                    raise ValueError("cursor beyond committed source")
                warnings,regular=self._rank(worker)
                result={"cursor":self._cursor,"ready":bool(warnings or regular),"warning":bool(warnings)}
            if self._db.execute("PRAGMA data_version").fetchone()[0]==version:
                self._cached_version=version
                return result
            self._cached_version=None
        raise ValueError("source changing too rapidly for stable readiness snapshot")


class ReadyProbe:
    """Advisory readiness, never records receipts, wakes or source writes.

    Each process must open its own instance; calls from threads within the
    owner process are serialized. SQLite mode=ro and query_only prohibit
    logical writes, though SQLite may coordinate using WAL shared-memory
    sidecars. No immutable=1 shortcut is used on a live source.
    """
    def __init__(self,ledger_path):
        self._pid=os.getpid()
        self._lock=threading.RLock()
        self._source=None
        try:
            path=Path(ledger_path).resolve(strict=True)
            if not path.is_file():raise ValueError("source is not a file")
            self._path=path
            identity=path.stat()
            self._identity=(identity.st_dev,identity.st_ino)
            self._source=_ReadOnlyProjection(path)
        except (OSError,sqlite3.Error,ValueError,TypeError,KeyError,IndexError,AttributeError) as exc:
            raise ValueError("unavailable or invalid routed source") from exc

    def _check(self):
        if self._pid!=os.getpid() or self._source is None:
            raise RuntimeError("closed or inherited probe")

    def probe(self,worker,after_cursor=0):
        self._check()
        _text(worker)
        if type(after_cursor) is not int or not 0<=after_cursor<2**63:
            raise ValueError("invalid advisory cursor")
        with self._lock:
            self._check()
            try:
                identity=self._path.stat()
                if (identity.st_dev,identity.st_ino)!=self._identity:raise ValueError("source file replaced")
                return self._source.snapshot_probe(worker,after_cursor)
            except (OSError,sqlite3.Error,ValueError,TypeError,KeyError,IndexError,AttributeError,OverflowError,RecursionError) as exc:
                raise ValueError("invalid source or readiness request") from exc

    def close(self):
        if self._pid!=os.getpid():raise RuntimeError("inherited probe")
        with self._lock:
            if self._source is not None:
                self._source.close()
                self._source=None

    def __enter__(self):
        self._check();return self
    def __exit__(self,*args):
        self.close()
