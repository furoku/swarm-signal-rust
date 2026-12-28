"""Durable 1.3 journal: one SQLite records table, with unique event id and actor+seq.
ordered accepted rows have a contiguous commit_no; pending rows have NULL.
Metadata binds the manifest and every actor's key with a domain-separated HMAC.
Commit ordinals also carry a journal-wide HMAC chain derived from all actor
keys to prevent undetected cross-actor reorder without keys.
No key bytes are stored. A privileged database attacker with keys can rewrite
history; without an external checkpoint, suffix deletion is not provable.
Completion checks detect omission of required events, not every lost pending row.
"""
import sqlite3
import json
import hmac
import os
from hashlib import sha256
from contextlib import contextmanager
from collections import OrderedDict
from auth_gate import (_canonical,_event_frames,_manifest_roles,_key,_effective_key,_message,
                       _seq,_hex,_ZERO,envelope_digest,audit_authenticated)
from completion_gate import (COMMON,KEYS,valid_text,exact_keys,string_set,
                             digest_field,Manifest)

_LIMIT=10000
_CACHE_LIMIT=16*1024*1024
_FEED_REF_LIMIT=200000 # bounded recipient-index references per reader
_PREFIX_CHECKPOINT_LIMIT=16 # one small validated cursor per recently used actor

_DDL={sqlite3.SQLITE_CREATE_INDEX,sqlite3.SQLITE_CREATE_TABLE,sqlite3.SQLITE_CREATE_TEMP_INDEX,
             sqlite3.SQLITE_CREATE_TEMP_TABLE,sqlite3.SQLITE_CREATE_TEMP_TRIGGER,sqlite3.SQLITE_CREATE_TEMP_VIEW,
             sqlite3.SQLITE_CREATE_TRIGGER,sqlite3.SQLITE_CREATE_VIEW,sqlite3.SQLITE_DROP_INDEX,
             sqlite3.SQLITE_DROP_TABLE,sqlite3.SQLITE_DROP_TEMP_INDEX,sqlite3.SQLITE_DROP_TEMP_TABLE,
             sqlite3.SQLITE_DROP_TEMP_TRIGGER,sqlite3.SQLITE_DROP_TEMP_VIEW,sqlite3.SQLITE_DROP_TRIGGER,
             sqlite3.SQLITE_DROP_VIEW,sqlite3.SQLITE_ALTER_TABLE,sqlite3.SQLITE_ATTACH,sqlite3.SQLITE_DETACH}

class Invalid(ValueError): pass

def _need(c,msg):
    if not c:raise Invalid(msg)

def _status(s):
    return {'status':s}

def _block():
    return {'status':'BLOCKED','blockers':['Journal has unresolved gaps or invalid persisted state.'],'candidate_sha256':None}


def _feed_prefix_bytes(bodies,start=_ZERO):
    """Extend a locally verified scoped prefix in delivery order."""
    anchor=bytes.fromhex(start)
    for body in bodies:anchor=sha256(anchor+sha256(body).digest()).digest()
    return anchor.hex()

def _feed_prefix_envelopes(envelopes):
    anchor=bytes.fromhex(_ZERO)
    for env in envelopes:anchor=sha256(anchor+bytes.fromhex(envelope_digest(env))).digest()
    return anchor.hex()


def _feed_positions(events,manifest,actor=None):
    """Detached index over an already authenticated journal prefix.

    Worker visibility: own hypothesis/events; explicitly addressed offers;
    related recipient's receipt/disposition/verdict to both participants;
    run candidate/final outcomes. Independent verifier can use the full page.
    Malformed prior references cannot be silently dropped or retroactively
    become visible. No permission or cryptographic assertion is made here.
    """
    workers=manifest.workers;offers={};receipts={};dispositions={};candidates=set()
    # actor=None builds shared index, capped; actor=only builds a single
    # recipient projection (fallback when dense broadcast would exceed cap).
    if actor is not None:_need(actor in workers,'Invalid feed role.')
    out={};refs=0
    for i,env in enumerate(events):
        e=env['event'];kind=e['kind'];a=e['actor'];eid=e['id']
        if kind=='hypothesis':
            recipients={a}
        elif kind=='offer':
            targets=frozenset(e['recipients']);offers[eid]=(a,targets)
            recipients=targets|{a}
        elif kind=='receipt':
            offer=offers.get(e['offer'])
            _need(offer is not None and a in offer[1],'Invalid routed receipt reference.')
            recipients=frozenset((offer[0],a));receipts[eid]=(a,recipients)
        elif kind=='disposition':
            prior=receipts.get(e['receipt'])
            _need(prior is not None and a==prior[0],'Invalid routed disposition reference.')
            recipients=prior[1];dispositions[eid]=recipients
        elif kind=='verdict':
            recipients=dispositions.get(e['disposition'])
            _need(recipients is not None,'Invalid routed verdict reference.')
        elif kind=='candidate':
            candidates.add(eid);recipients=workers
        elif kind=='final_verify':
            _need(e['candidate'] in candidates,'Invalid routed final reference.');recipients=workers
        else:raise Invalid('Invalid event type.')
        if actor is not None:
            if actor in recipients:out.setdefault(actor,[]).append(i)
        else:
            # Count references before allocation; no silently dropped scope.
            refs+=len(recipients)
            if refs>_FEED_REF_LIMIT:return None
            for target in recipients:out.setdefault(target,[]).append(i)
    return out


class Journal:
    def __init__(self,path,manifest,keys,*,_cross_thread=False,_cache_limit=_CACHE_LIMIT):
        self.db=None;self._cache=None;self._feed_cache=None;self._prefix_cache=None;self._schema_generation=0;self._schema_dirty=False;self._trusted_schema=None;self._cache_limit=min(_CACHE_LIMIT,max(0,_cache_limit))
        self._path=None;self._identity=None
        try:
            roles=_manifest_roles(manifest)
            _need(type(keys) is dict and all(type(k) is str for k in keys) and set(keys)==set(roles)
                  and all(_key(k) for k in keys.values()),'Actor key configuration invalid.')
            _need(len({_effective_key(k) for k in keys.values()})==len(keys),'Actor HMAC keys must be independent.')
            self._manifest=json.loads(_canonical(manifest))
            self._parsed=Manifest.parse(self._manifest)
            self._keys=dict(keys)
            self._mh=sha256(_canonical(self._manifest)).hexdigest()
            self._proofs={}
            for actor,key in self._keys.items():
                # Including a digest of raw key in the authenticated input makes
                # distinct-but-equivalent HMAC keys distinguishable on reopen.
                msg=_canonical(dict(domain='swarm-signal/journal-key-proof/v1',
                                    manifest_sha256=self._mh,actor=actor,key_sha256=sha256(key).hexdigest()))
                self._proofs[actor]=hmac.new(key,msg,sha256).hexdigest()
            # These key shares are never stored; unlike public key proofs, they
            # are domain separated for the commit-chain key.
            self._commit_key=sha256(b''.join(hmac.new(self._keys[a],_canonical(
                dict(domain='swarm-signal/journal-commit-key/v1',manifest_sha256=self._mh,actor=a)),sha256).digest()
                for a in sorted(self._keys))).digest()
            raw_path=os.fspath(path)
            if raw_path not in (':memory:',b':memory:','',b''):
                self._path=os.path.abspath(raw_path)
            def existing_identity():
                if self._path is None:return None
                try:
                    st=os.stat(self._path);return st.st_dev,st.st_ino
                except FileNotFoundError:return None
            before=existing_identity()
            self.db=sqlite3.connect(path,timeout=5,isolation_level=None,check_same_thread=not _cross_thread,cached_statements=0)
            self._identity=existing_identity()
            _need(before is None or self._identity==before,'Database path changed during open.')
            _need(self._path is None or self._identity is not None,'Database identity unavailable.')
            self.db.execute('PRAGMA busy_timeout=5000')
            self.db.execute('PRAGMA foreign_keys=ON')
            with self._txn(True):
                tables = {x[0] for x in self.db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
                if not tables:
                    self.db.execute('CREATE TABLE config (manifest_hash TEXT NOT NULL, version INTEGER NOT NULL)')
                    self.db.execute('CREATE TABLE key_proofs (actor TEXT PRIMARY KEY, proof TEXT NOT NULL)')
                    self.db.execute('''CREATE TABLE records (
                        eid TEXT PRIMARY KEY, actor TEXT NOT NULL, seq INTEGER NOT NULL,
                        previous TEXT NOT NULL, digest TEXT NOT NULL, body TEXT NOT NULL,
                        commit_no INTEGER UNIQUE, commit_proof TEXT, UNIQUE(actor,seq),
                        CHECK((commit_no IS NULL) = (commit_proof IS NULL)),
                        CHECK(seq>=1), CHECK(commit_no IS NULL OR commit_no>=1)
                    )''')
                    self.db.execute('INSERT INTO config VALUES (?,1)',(self._mh,))
                    self.db.executemany('INSERT INTO key_proofs VALUES (?,?)',self._proofs.items())
                _need(tables==set() or tables=={'config','key_proofs','records'},'Unexpected journal schema.')
                self._check_meta()
            self._trusted_schema=self._schema()
            self.db.set_authorizer(self._schema_authorizer)
        except Exception:
            self.close()
            raise ValueError('Journal could not be opened with this manifest and actor key configuration.') from None

    def _check_path(self):
        if self._path is not None:
            st=os.stat(self._path)
            _need((st.st_dev,st.st_ino)==self._identity,'Database path identity changed.')

    def _schema_authorizer(self,action,arg1,arg2,database,source):
        # Invalidate on local DDL/PRAGMA assignments even if the caller restores
        # schema_version and exactly recreates the prior schema. No statement
        # cache, so each attempted statement reaches this callback.

        if action in _DDL or (action==sqlite3.SQLITE_PRAGMA and arg2 is not None):
            self._schema_generation+=1
            if action in _DDL or str(arg1).lower() in ('schema_version','writable_schema'):
                self._schema_dirty=True
        return sqlite3.SQLITE_OK

    def _schema(self):
        _need(not self.db.execute('SELECT 1 FROM temp.sqlite_master LIMIT 1').fetchone(),
              'Temporary schema may shadow journal tables.')
        actual=tuple(self.db.execute('SELECT type,name,tbl_name,sql FROM main.sqlite_master ORDER BY type,name'))
        _need(not self._schema_dirty and (self._trusted_schema is None or actual==self._trusted_schema),
              'Journal schema changed; reopen and validate explicitly.')
        return actual

    def _version(self):
        self._check_path()
        return (self.db.execute('PRAGMA data_version').fetchone()[0],
                self.db.execute('PRAGMA schema_version').fetchone()[0],self.db.total_changes,self._identity,
                self._schema_generation,self._schema())

    @contextmanager
    def _txn(self,write=False):
        self._check_path()
        self.db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
        try:
            yield
            self._check_path()
            self.db.execute('COMMIT')
        except BaseException:
            if self.db.in_transaction:self.db.execute('ROLLBACK')
            raise

    def _check_meta(self):
        _need(self.db.execute('SELECT manifest_hash,version FROM config').fetchall()==[(self._mh,1)],'Manifest mismatch.')
        rows=self.db.execute('SELECT actor,proof FROM key_proofs').fetchall()
        _need(len(rows)==len(self._proofs) and {actor for actor,_ in rows}==set(self._proofs),'Actor key identities mismatch.')
        _need(all(type(p) is str and hmac.compare_digest(p,self._proofs[a]) for a,p in rows),'Actor key checks failed.')

    def _event_shape(self,e):
        _need(type(e) is dict and COMMON<=set(e) and all(valid_text(e[k]) for k in COMMON),'Invalid event identity.')
        k=e['kind'];a=e['actor'];m=self._parsed
        _need(k in KEYS and exact_keys(e,COMMON|KEYS[k]),'Invalid event schema.')
        _need(e['run_id']==m.run,'Wrong run.')
        _need(a in (m.verifiers if k in ('verdict','final_verify') else m.workers),'Invalid role.')
        for f in ('artifact_sha256','evidence_sha256'):
            if f in e:_need(digest_field(e[f]),'Invalid digest.')
        for f in ('fact','offer','receipt','disposition','candidate'):
            if f in e:_need(valid_text(e[f]),'Invalid reference.')
        if k=='hypothesis':_need(valid_text(e['text'],1000),'Invalid hypothesis.')
        if k=='offer':_need(string_set(e['recipients'],1)<=m.workers-{a},'Invalid recipients.')
        if k=='disposition':_need(type(e['outcome']) is str and e['outcome'] in ('adopted','rejected')
                                  and valid_text(e['reason'],1000),'Invalid disposition.')
        if k=='verdict':_need(type(e['passed']) is bool,'Invalid verdict.')
        if k=='candidate':_need(a==m.winner,'Invalid candidate actor.')
        if k=='final_verify':_need(type(e['checks']) is dict and set(e['checks'])==m.criteria
                                   and all(type(v) is bool for v in e['checks'].values()),'Invalid checks.')

    def _verify(self,env):
        # Reuse exact validated event bytes for both HMAC and envelope digest.
        e,seq,prev,mac,message,canonical=_event_frames(self._mh,env)
        _need((seq==1)==(prev==_ZERO),'Invalid chain fields.')
        self._event_shape(e)
        a=e['actor']
        _need(hmac.compare_digest(hmac.new(self._keys[a],message,sha256).hexdigest(),mac),'Authentication failed.')
        return (e['id'],a,seq,prev,sha256(canonical).hexdigest(),canonical.decode('utf-8'))

    def _commit_proof(self,ordinal,digest,previous_proof):
        payload=_canonical(dict(domain='swarm-signal/journal-commit/v1',manifest_sha256=self._mh,
                                commit_no=ordinal,digest=digest,previous_proof=previous_proof))
        return hmac.new(self._commit_key,payload,sha256).hexdigest()

    def _decode(self,row):
        eid,a,seq,prev,digest,body,commit,proof=row
        _need(type(body) is str,'Invalid persisted body.')
        env=json.loads(body)
        _need(self._verify(env)==row[:6],'Persisted envelope and row metadata mismatch.')
        _need((commit is None and proof is None) or (type(commit) is int and commit>=1 and _hex(proof)),'Invalid commit ordinal or proof.')
        return env

    def append(self,envelope):
        try:
            incoming=self._verify(envelope)
            eid,a,seq,prev,digest,body=incoming
            with self._txn(True):
                self._schema()
                self._check_meta()
                rows=self.db.execute('SELECT eid,actor,seq,previous,digest,body,commit_no,commit_proof FROM records WHERE eid=? OR (actor=? AND seq=?)',(eid,a,seq)).fetchall()
                if rows:
                    _need(len(rows)==1 and rows[0][:6]==incoming,'Conflicting event identity.')
                    self._decode(rows[0])
                    if rows[0][6] is not None:return _status('DUPLICATE')
                else:
                    _need(self.db.execute('SELECT COUNT(*) FROM records').fetchone()[0]<_LIMIT,'Journal capacity reached.')
                head=self.db.execute('SELECT eid,actor,seq,previous,digest,body,commit_no,commit_proof FROM records WHERE actor=? AND commit_no IS NOT NULL ORDER BY seq DESC LIMIT 1',(a,)).fetchone()
                if head:self._decode(head)
                head_seq,head_digest=(head[2],head[4]) if head else (0,_ZERO)
                _need(seq>head_seq,'Stale sequence.')
                if seq>head_seq+1:
                    if not rows:self.db.execute('INSERT INTO records VALUES (?,?,?,?,?,?,NULL,NULL)',incoming)
                    return _status('GAP')
                _need(hmac.compare_digest(prev,head_digest),'Previous digest mismatch.')
                count,maximum=self.db.execute('SELECT COUNT(commit_no), COALESCE(MAX(commit_no),0) FROM records').fetchone()
                _need(count==maximum,'Non-contiguous commit order.')
                tail=self.db.execute('SELECT commit_proof FROM records WHERE commit_no=?',(maximum,)).fetchone() if maximum else None
                tail_proof=tail[0] if tail else _ZERO
                _need(_hex(tail_proof),'Invalid preceding commit proof.')
                proof=self._commit_proof(maximum+1,digest,tail_proof)
                if rows:self.db.execute('UPDATE records SET commit_no=?,commit_proof=? WHERE eid=?',(maximum+1,proof,eid))
                else:self.db.execute('INSERT INTO records VALUES (?,?,?,?,?,?,?,?)',incoming+(maximum+1,proof))
                return _status('ACCEPTED')
        except Exception:
            return _status('REJECTED')

    def _snapshot(self,*,cache_bodies=False):
        self._schema()
        self._check_meta()
        sql='SELECT eid,actor,seq,previous,digest,body,commit_no,commit_proof FROM records'
        rows=self.db.execute(sql+' ORDER BY commit_no IS NULL,commit_no LIMIT 10001').fetchall()
        _need(len(rows)<=_LIMIT,'Journal exceeds capacity.')
        accepted=[];state={};remaining=[];ids=set();slots=set();prior_proof=_ZERO
        bodies=[] if cache_bodies and self._cache_limit else None;body_size=0
        for row in rows:
            env=self._decode(row);eid,a,seq,prev,digest,_,commit,proof=row
            _need(eid not in ids and (a,seq) not in slots,'Duplicate persisted event identity.')
            ids.add(eid);slots.add((a,seq))
            if commit is None:
                remaining.append(row);continue
            _need(commit==len(accepted)+1,'Non-contiguous commit order.')
            _need(hmac.compare_digest(proof,self._commit_proof(commit,digest,prior_proof)),'Corrupt global commit order.')
            prior_proof=proof
            ps,pd=state.get(a,(0,_ZERO))
            _need(seq==ps+1 and hmac.compare_digest(prev,pd),'Corrupt actor chain.')
            state[a]=(seq,digest);accepted.append(env)
            if bodies is not None:
                raw=row[5].encode('utf-8')
                # Account for per-byte string and small tuple/list overhead.
                body_size+=len(raw)+64
                if body_size>self._cache_limit:bodies=None
                else:bodies.append(raw)
        for row in remaining:
            _,a,seq,_,_,_,_,_=row
            _need(seq>state.get(a,(0,_ZERO))[0],'Stale pending sequence.')
        if cache_bodies:return accepted,len(remaining),None if bodies is None else tuple(bodies)
        return accepted,len(remaining)

    def _cached_prefix(self,version,raw,scope,cursor,positions=None):
        """Use only our own checkpoint on this exact authenticated byte tuple."""
        offset,start=0,_ZERO
        pc=self._prefix_cache
        if pc is not None and pc[0]==version and pc[1] is raw:
            prior=pc[2].get(scope)
            if prior is not None and prior[0]<=cursor:offset,start=prior
        if offset==cursor:return start
        bodies=raw[offset:cursor] if positions is None else (raw[i] for i in positions[offset:cursor])
        return _feed_prefix_bytes(bodies,start)

    def _remember_prefix(self,version,scope,cursor,computed):
        # Caller has checked stable transaction version and compared the input
        # cursor against computed bytes. Never cache a caller-provided anchor.
        if self._cache is None or self._cache[0]!=version:return
        raw=self._cache[1];pc=self._prefix_cache
        if pc is None or pc[0]!=version or pc[1] is not raw:
            pc=(version,raw,OrderedDict());self._prefix_cache=pc
        checkpoints=pc[2];checkpoints[scope]=(cursor,computed);checkpoints.move_to_end(scope)
        while len(checkpoints)>_PREFIX_CHECKPOINT_LIMIT:checkpoints.popitem(last=False)

    def _read_window(self,cursor=None,limit=None,actor=None,anchor=None):
        # Same authorization, schema, path and transaction envelope for full
        # replay and slices. On cache hit the verified immutable byte tuple
        # provides count, and only requested bytes are detached by decoding.
        try:
            scope=actor;checkpoint=None
            if cursor is not None:
                _need(type(cursor) is int and cursor>=0 and type(limit) is int and 1<=limit<=100,
                      'Invalid page bounds.')
            if anchor is not None:
                _need(cursor is not None and _hex(anchor),'Invalid feed anchor.')
                if cursor==0:_need(anchor==_ZERO,'Invalid initial feed anchor.')
            if actor is not None:
                _need(type(actor) is str and actor in self._parsed.workers | self._parsed.verifiers,'Invalid feed actor.')
                if actor in self._parsed.verifiers:actor=None
            before=self._version();bodies=None;cache_hit=False;feed_index=None
            with self._txn():
                pin=self.db.execute('SELECT manifest_hash FROM config LIMIT 1').fetchone()
                _need(pin==(self._mh,),'Manifest mismatch.')
                inside=self._version()
                if before==inside and self._cache is not None and self._cache[0]==inside:
                    raw=self._cache[1];total=len(raw)
                    if actor is not None:
                        if self._feed_cache is not None and self._feed_cache[0]==inside and self._feed_cache[1] is raw:
                            feed_index=self._feed_cache[2]
                        else:
                            feed_index=_feed_positions((json.loads(body) for body in raw),self._parsed)
                        if feed_index is None:
                            positions=_feed_positions((json.loads(body) for body in raw),self._parsed,actor).get(actor,[])
                        else:positions=feed_index.get(actor,[])
                        total=len(positions);_need(cursor<=total,'Feed cursor exceeds scoped length.')
                        if anchor is not None:
                            computed=self._cached_prefix(inside,raw,scope,cursor,positions)
                            _need(hmac.compare_digest(anchor,computed),'Feed checkpoint diverged.')
                            checkpoint=computed
                        accepted=[json.loads(raw[i]) for i in positions[cursor:cursor+limit]]
                    else:
                        if cursor is not None:
                            _need(cursor<=total,'Page cursor exceeds journal length.')
                            if anchor is not None:
                                computed=self._cached_prefix(inside,raw,scope,cursor)
                                _need(hmac.compare_digest(anchor,computed),'Feed checkpoint diverged.')
                                checkpoint=computed
                            raw=raw[cursor:cursor+limit]
                        accepted=[json.loads(body) for body in raw]
                    cache_hit=True
                else:
                    self._cache=None;self._feed_cache=None;self._prefix_cache=None
                    accepted,_,bodies=self._snapshot(cache_bodies=True)
                    total=len(accepted)
                    if actor is not None:
                        feed_index=_feed_positions(accepted,self._parsed)
                        if feed_index is None:positions=_feed_positions(accepted,self._parsed,actor).get(actor,[])
                        else:positions=feed_index.get(actor,[])
                        total=len(positions);_need(cursor<=total,'Feed cursor exceeds scoped length.')
                        if anchor is not None:
                            computed=_feed_prefix_envelopes(accepted[i] for i in positions[:cursor])
                            _need(hmac.compare_digest(anchor,computed),'Feed checkpoint diverged.')
                            checkpoint=computed
                        accepted=[accepted[i] for i in positions[cursor:cursor+limit]]
                    elif cursor is not None:
                        _need(cursor<=total,'Page cursor exceeds journal length.')
                        if anchor is not None:
                            computed=_feed_prefix_envelopes(accepted[:cursor])
                            _need(hmac.compare_digest(anchor,computed),'Feed checkpoint diverged.')
                            checkpoint=computed
                        accepted=accepted[cursor:cursor+limit]
            after=self._version()
            if before!=inside or inside!=after:
                self._cache=None;self._feed_cache=None;self._prefix_cache=None
            else:
                if not cache_hit and bodies is not None:self._cache=(after,bodies)
                if actor is not None and feed_index is not None and self._cache is not None:
                    self._feed_cache=(after,self._cache[1],feed_index)
                if checkpoint is not None:self._remember_prefix(after,scope,cursor,checkpoint)
            return total,accepted
        except Exception:
            self._cache=None;self._feed_cache=None;self._prefix_cache=None
            raise ValueError('Invalid persisted journal state or page bounds.') from None

    def events(self):
        return self._read_window()[1]

    def page(self,cursor,limit):
        """Return (authenticated total count, detached cursor window)."""
        if type(cursor) is not int or cursor<0 or type(limit) is not int or not 1<=limit<=100:
            raise ValueError('Invalid page bounds.')
        return self._read_window(cursor,limit)

    def feed(self,actor,cursor,limit,anchor=None):
        """Return authenticated (recipient-local total, detached ordered page).
        The actor is supplied only by the already authenticated caller.
        """
        if type(actor) is not str or type(cursor) is not int or cursor<0 or type(limit) is not int or not 1<=limit<=100:
            raise ValueError('Invalid feed bounds.')
        return self._read_window(cursor,limit,actor,anchor)

    def audit(self,artifact):
        try:
            with self._txn():accepted,pending=self._snapshot()
            if pending:return _block()
            return audit_authenticated(self._manifest,accepted,artifact,self._keys)
        except Exception:
            return _block()

    def close(self):
        self._cache=None;self._feed_cache=None;self._prefix_cache=None
        if self.db is not None:
            self.db.close();self.db=None
