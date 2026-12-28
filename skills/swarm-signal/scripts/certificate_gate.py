"""Host-enforced 1.5 completion certificate.

A certificate proves successful replay for the exact artifact, evidence bytes,
registered HMAC key holders and journal snapshot. It does not prove model
independence, comprehension or remote host enforcement. A host must call
verify_certificate and require PASS; raw chat completion is UNVERIFIED.
CLI evidence files have raw lowercase SHA-256 names, no extensions/symlinks.
CLI issue uses exclusive atomic publication and never overwrites existing paths.
"""
import argparse
import hmac
import json
import os
import stat
import tempfile
from pathlib import Path
from hashlib import sha256
from auth_gate import _canonical,_effective_key,_key,_hex,audit_authenticated
from journal_gate import Journal
from completion_gate import valid_text

_VERSION='1.5.0'
_FIELDS={'version','run_id','manifest_sha256','journal_sha256','artifact_sha256',
         'evidence_set_sha256','event_count','mac'}
_MAX_BLOB=1024*1024
_MAX_EVIDENCE=16*_MAX_BLOB
_FAILURE='Certificate verification or issuance requirements not met.'

def _need(ok):
    if not ok:raise ValueError(_FAILURE)

def _blocked():
    return {'status':'BLOCKED','blockers':[_FAILURE],'candidate_sha256':None}

def _digest(obj):
    return sha256(_canonical(obj)).hexdigest()

def _mac(key,fields):
    return hmac.new(key,_canonical(dict(domain='swarm-signal/completion-certificate/v1',certificate=fields)),sha256).hexdigest()

def _expected(journal,artifact,evidence,verifier_key):
    _need(isinstance(journal,Journal))
    _need(type(artifact) is bytes and 1<=len(artifact)<=_MAX_BLOB and _key(verifier_key))
    # Capture exact verified envelopes and immutable manifest/key config in one
    # read transaction; no second audit read with a different snapshot.
    with journal._txn():
        envelopes,pending=journal._snapshot()
        manifest=json.loads(_canonical(journal._manifest))
        keys=dict(journal._keys)
    _need(not pending)
    _need(_effective_key(verifier_key) not in {_effective_key(k) for k in keys.values()})
    status=audit_authenticated(manifest,envelopes,artifact,keys)
    _need(status['status']=='PASS')
    referenced={env['event']['evidence_sha256'] for env in envelopes if 'evidence_sha256' in env['event']}
    _need(type(evidence) is dict and all(type(k) is str for k in evidence) and set(evidence)==referenced)
    # Copy immutable bytes references, then validate exact evidence set and sizes.
    supplied=dict(evidence)
    _need(set(supplied)==referenced)
    total=0
    for digest,data in supplied.items():
        _need(_hex(digest) and type(data) is bytes and 1<=len(data)<=_MAX_BLOB)
        total+=len(data);_need(total<=_MAX_EVIDENCE)
        _need(hmac.compare_digest(sha256(data).hexdigest(),digest))
    fields=dict(version=_VERSION,run_id=manifest['run_id'],manifest_sha256=_digest(manifest),
                journal_sha256=_digest(envelopes),artifact_sha256=sha256(artifact).hexdigest(),
                evidence_set_sha256=_digest(sorted(referenced)),event_count=len(envelopes))
    return dict(fields,mac=_mac(verifier_key,fields))

def issue_certificate(journal,artifact,evidence,verifier_key):
    try:return _expected(journal,artifact,evidence,verifier_key)
    except Exception:raise ValueError(_FAILURE) from None

def verify_certificate(certificate,journal,artifact,evidence,verifier_key,expected_run_id):
    try:
        _need(valid_text(expected_run_id) and type(certificate) is dict and all(type(k) is str for k in certificate)
              and set(certificate)==_FIELDS)
        c=json.loads(_canonical(certificate))
        _need(type(c['version']) is str and c['version']==_VERSION and valid_text(c['run_id'])
              and c['run_id']==expected_run_id and type(c['event_count']) is int and 0<c['event_count']<=10000)
        _need(all(_hex(c[k]) for k in _FIELDS-{'version','run_id','event_count'}))
        expected=_expected(journal,artifact,evidence,verifier_key)
        _need(expected['run_id']==expected_run_id)
        # Compare exact normalized signed fields independently, using constant-time
        # MAC comparison rather than ordinary dict equality on MAC strings.
        actual_mac=c.pop('mac');expected_mac=expected.pop('mac')
        _need(hmac.compare_digest(actual_mac,expected_mac))
        _need(c==expected)
        return {'status':'PASS','blockers':[],'candidate_sha256':expected['artifact_sha256']}
    except Exception:return _blocked()


def _pairs(items):
    out={}
    for k,v in items:
        _need(k not in out);out[k]=v
    return out

def _bad_constant(_):raise ValueError(_FAILURE)

def _json(data):
    obj=json.loads(data.decode('utf-8'),object_pairs_hook=_pairs,parse_constant=_bad_constant)
    _canonical(obj)
    return obj

def _read(path,limit,dir_fd=None):
    flags=os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK
    fd=os.open(path,flags,dir_fd=dir_fd)
    try:
        before=os.fstat(fd)
        _need(stat.S_ISREG(before.st_mode) and 0<before.st_size<=limit)
        pieces=[];length=0
        while True:
            chunk=os.read(fd,min(65536,limit+1-length))
            if not chunk:break
            pieces.append(chunk);length+=len(chunk)
            _need(length<=limit)
        after=os.fstat(fd)
        _need(length==before.st_size and (before.st_size,before.st_mtime_ns,before.st_ctime_ns)==
              (after.st_size,after.st_mtime_ns,after.st_ctime_ns))
        return b''.join(pieces)
    finally:os.close(fd)

def _read_evidence(path):
    fd=os.open(path,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        names=os.listdir(fd)
        _need(len(names)<=10000 and all(_hex(n) for n in names))
        out={};total=0
        for name in names:
            data=_read(name,_MAX_BLOB,dir_fd=fd);total+=len(data)
            _need(total<=_MAX_EVIDENCE)
            out[name]=data
        # Detect addition/removal during reads. Digests bind all collected bytes.
        _need(set(os.listdir(fd))==set(names))
        return out
    finally:os.close(fd)

def _hex_key(text):
    _need(type(text) is str and len(text)>=64 and len(text)%2==0 and
          all(c in '0123456789abcdefABCDEF' for c in text))
    key=bytes.fromhex(text);_need(_key(key))
    return key

def _distinct_certificate(path,inputs,evidence_dir):
    resolved=path.resolve()
    e=evidence_dir.resolve()
    _need(resolved!=e and e not in resolved.parents)
    _need(all(resolved!=x.resolve() for x in inputs))
    if path.exists():
        for x in inputs:
            if x.exists():_need(not os.path.samefile(path,x))
        # A hard link to evidence is also an alias even outside evidence_dir.
        for x in evidence_dir.iterdir():
            if x.exists():_need(not os.path.samefile(path,x))
    return resolved

def _publish(path,certificate):
    # Temp file same directory, flush, then atomic exclusive hard link. A
    # competing filename or symlink fails without overwriting its target.
    _need(not os.path.lexists(path))
    name=None
    try:
        fd,name=tempfile.mkstemp(prefix='.swarm-cert-',dir=path.parent)
        with os.fdopen(fd,'wb') as file:
            file.write(_canonical(certificate)+b'\n');file.flush();os.fsync(file.fileno())
        os.link(name,path,follow_symlinks=False)
    finally:
        if name is not None:os.unlink(name)

class _Parser(argparse.ArgumentParser):
    def error(self,message):raise ValueError(_FAILURE)

def main(argv=None):
    result=_blocked();j=None
    try:
        p=_Parser()
        p.add_argument('op',choices=['issue','verify'])
        for n in ('journal','manifest','keys','verifier-key','artifact','evidence-dir','certificate'):
            p.add_argument('--'+n,required=True,type=Path)
        p.add_argument('--expected-run')
        a=p.parse_args(argv)
        _need(a.op!='verify' or valid_text(a.expected_run))
        _need(a.journal.is_file())
        db_resolved=a.journal.resolve()
        paths=[a.journal,a.manifest,a.keys,a.verifier_key,a.artifact]+[
            Path(str(db_resolved)+suffix) for suffix in ('-wal','-shm','-journal')]
        cert_path=_distinct_certificate(a.certificate,paths,a.evidence_dir)
        # In issue mode reject all existing destinations, including dangling symlinks.
        if a.op=='issue':_need(not os.path.lexists(a.certificate) and not os.path.lexists(cert_path))
        manifest=_json(_read(a.manifest,_MAX_EVIDENCE))
        raw_keys=_json(_read(a.keys,_MAX_EVIDENCE))
        _need(type(raw_keys) is dict)
        keys={actor:_hex_key(text) for actor,text in raw_keys.items()}
        vk=_hex_key(_read(a.verifier_key,_MAX_EVIDENCE).decode('ascii').strip())
        artifact=_read(a.artifact,_MAX_BLOB)
        evidence=_read_evidence(a.evidence_dir)
        j=Journal(a.journal,manifest,keys)
        if a.op=='issue':
            c=issue_certificate(j,artifact,evidence,vk)
            _publish(cert_path,c)
            result={'status':'PASS','blockers':[],'candidate_sha256':c['artifact_sha256']}
        else:
            certificate=_json(_read(a.certificate,_MAX_BLOB))
            result=verify_certificate(certificate,j,artifact,evidence,vk,a.expected_run)
    except Exception:result=_blocked()
    finally:
        if j is not None:j.close()
    print(json.dumps({'status':result['status']},sort_keys=True,separators=(',',':')))
    return 0 if result['status']=='PASS' else 1

if __name__=='__main__':raise SystemExit(main())
