"""Version 1.2 per-actor HMAC chains; keys identify holders, not human identity.

Signing bytes are canonical UTF-8 JSON (sort_keys=True, ensure_ascii=False,
separators=(',', ':'), allow_nan=False) of:
{"domain":"swarm-signal/envelope/v1","manifest_sha256":<canonical manifest hash>,
 "event":<event object>,"sequence":<int>,"previous":<prior envelope digest>}
Envelope digest uses SHA-256 of canonical UTF-8 JSON of the entire envelope.
Evidence hashes are assertions; this module does not authenticate evidence bytes.
"""
from hashlib import sha256
import hmac
import json
import math
import re
from completion_gate import audit_completion

_DOMAIN = 'swarm-signal/envelope/v1'
_ZERO = '0'*64
_MAX_SEQUENCE = 2**63-1
_MAX_JSON = 16*1024*1024
_HEX = re.compile('[0-9a-f]{64}')
_FIELDS = {'event','sequence','previous','mac'}


class _Invalid(ValueError):
    pass


def _need(condition, msg):
    if not condition:
        raise _Invalid(msg)


def _text(s):
    return type(s) is str and bool(s.strip()) and len(s) <= 200


def _hex(s):
    return type(s) is str and _HEX.fullmatch(s) is not None


def _key(k):
    return type(k) is bytes and len(k) >= 32


def _effective_key(k):
    """RFC 2104: HMAC SHA-256 normalizes to one 64-byte key block."""
    return (sha256(k).digest() if len(k)>64 else k).ljust(64,b'\0')


def _seq(n):
    return type(n) is int and 1 <= n <= _MAX_SEQUENCE


def _canonical(value, *, _context=(0,0,0)):
    # Constrain input before json.dumps instead of relying on encoder coercions.
    # A finite depth rejects cycles as well as abusive nesting.
    root_depth,nodes,chars = _context
    def visit(x, depth):
        nonlocal nodes, chars
        nodes += 1
        _need(nodes <= 200000 and depth <= 32, 'JSON structure exceeds limits.')
        t = type(x)
        if t is str:
            chars += len(x)
            _need(chars <= _MAX_JSON, 'JSON content exceeds limit.')
            try:
                x.encode('utf-8')
            except UnicodeError:
                raise _Invalid('JSON strings must be valid UTF-8.') from None
        elif t is dict:
            _need(len(x) <= 10000, 'JSON object exceeds limit.')
            for k,v in x.items():
                _need(type(k) is str,'JSON object keys must be strings.')
                visit(k,depth+1);visit(v,depth+1)
        elif t is list:
            _need(len(x) <= 10000,'JSON array exceeds limit.')
            for v in x: visit(v,depth+1)
        elif t is float:
            _need(math.isfinite(x),'JSON numbers must be finite.')
        else:
            _need(x is None or t in (bool,int),'Unsupported JSON value.')
            if t is int:
                _need(x.bit_length() <= 4096,'JSON integer exceeds limit.')
    visit(value,root_depth)
    try:
        encoded=json.dumps(value,sort_keys=True,ensure_ascii=False,allow_nan=False,separators=(',',':')).encode('utf-8')
    except (ValueError,TypeError,UnicodeError,OverflowError,RecursionError):
        raise _Invalid('Object is not canonical JSON.') from None
    _need(len(encoded) <= _MAX_JSON,'Encoded JSON exceeds limit.')
    return encoded


def _message(manifest_hash,event,sequence,previous):
    return _canonical(dict(domain=_DOMAIN,manifest_sha256=manifest_hash,
                           event=event,sequence=sequence,previous=previous))


# Wrapper resource overhead excludes event subtree but includes root object,
# field names, and scalar values in original canonical validator accounting.
_MSG_KEYS=('domain','event','manifest_sha256','previous','sequence')
_ENV_KEYS=('event','mac','previous','sequence')
_EVENT_CONTEXT=(1,max(1+len(_MSG_KEYS)+4,1+len(_ENV_KEYS)+3),
                max(sum(map(len,_MSG_KEYS))+len(_DOMAIN)+128,sum(map(len,_ENV_KEYS))+128))
_MSG_PREFIX=b'{"domain":"'+_DOMAIN.encode('ascii')+b'","event":'


def _event_frames(manifest_hash,envelope):
    """Strictly validate event once and construct both exact sorted JSON frames.

    Synthetic wrapper fields are ASCII digest/sequence scalars validated here.
    Start at depth 1 with the larger wrapper structural/character overhead,
    equivalent to validating both full objects. Actual encoded limits are
    checked independently. Return a detached event parsed from signed bytes.
    """
    _need(type(envelope) is dict and all(type(k) is str for k in envelope)
          and set(envelope)==_FIELDS and _hex(manifest_hash),'Invalid envelope shape.')
    event=envelope['event'];sequence=envelope['sequence'];previous=envelope['previous'];mac=envelope['mac']
    _need(type(event) is dict and _seq(sequence) and _hex(previous) and _hex(mac),'Invalid envelope fields.')
    encoded=_canonical(event,_context=_EVENT_CONTEXT)
    # Sequence is a bounded integer, digests are exactly lowercase hex; no escaping needed.
    suffix=b'","previous":"'+previous.encode('ascii')+b'","sequence":'+str(sequence).encode('ascii')+b'}'
    message=_MSG_PREFIX+encoded+b',"manifest_sha256":"'+manifest_hash.encode('ascii')+suffix
    canonical=b'{"event":'+encoded+b',"mac":"'+mac.encode('ascii')+suffix
    _need(len(message)<=_MAX_JSON and len(canonical)<=_MAX_JSON,'Encoded JSON exceeds limit.')
    return json.loads(encoded),sequence,previous,mac,message,canonical


def _manifest_roles(manifest):
    _need(type(manifest) is dict and all(type(k) is str for k in manifest)
          and set(manifest)=={'run_id','workers','verifiers','criteria','candidate_worker'},
          'Supply exact manifest fields.')
    _need(_text(manifest['run_id']),'Supply a valid run identifier.')
    for field,minimum in (('workers',2),('verifiers',1),('criteria',1)):
        group=manifest[field]
        _need(type(group) is list and minimum<=len(group)<=10000 and all(_text(v) for v in group)
              and len(set(group))==len(group),'Declare valid distinct manifest names.')
    roles=manifest['workers']+manifest['verifiers']
    _need(len(set(roles))==len(roles),'Worker and verifier identities must be disjoint.')
    _need(_text(manifest['candidate_worker']) and manifest['candidate_worker'] in manifest['workers'],
          'Candidate worker must be registered.')
    return roles


def sign_envelope(manifest,event,sequence,previous,key):
    _need(type(manifest) is dict and type(event) is dict,'Manifest and event must be JSON objects.')
    _need(_seq(sequence),'Sequence must be an integer in range.')
    _need(_hex(previous),'Previous digest must be lowercase SHA-256.')
    _need(_key(key),'Use at least 32 bytes of key material.')
    _need((sequence==1)==(previous==_ZERO),'Only the first envelope uses zero previous digest.')
    _manifest_roles(manifest)
    mh=sha256(_canonical(manifest)).hexdigest()
    # Round-trip creates a detached JSON object without sharing caller's containers.
    event_copy=json.loads(_canonical(event))
    mac=hmac.new(key,_message(mh,event_copy,sequence,previous),sha256).hexdigest()
    return dict(event=event_copy,sequence=sequence,previous=previous,mac=mac)



class PreparedManifest(tuple):
    """Immutable, key-free validated manifest snapshot for opt-in signing.

    The tuple stores only immutable canonical manifest bytes, its digest and
    the registered actor set. No mutable caller object or signing key is kept.
    It is a convenience for trusted local code, not a security sandbox.
    """
    __slots__=()

    def __new__(cls,manifest):
        _need(type(manifest) is dict,'Manifest and event must be JSON objects.')
        encoded=_canonical(manifest)
        # Validate roles from the exact detached bytes being hashed, not
        # the caller's potentially changing object at a second boundary.
        roles=_manifest_roles(json.loads(encoded))
        return tuple.__new__(cls,(encoded,sha256(encoded).hexdigest(),frozenset(roles)))

    @property
    def manifest_sha256(self):
        return self[1]

    @property
    def actors(self):
        return self[2]

    def manifest_copy(self):
        return json.loads(self[0])

    def __repr__(self):
        return 'PreparedManifest(manifest_sha256='+self.manifest_sha256+')'


def prepare_manifest(manifest):
    """Validate and detach once; changes to caller's manifest cannot retarget it."""
    return PreparedManifest(manifest)


def sign_prepared(prepared,event,sequence,previous,key):
    """Opt-in byte-identical signing for registered actors.

    Unlike the unchanged sign_envelope(), this entry point rejects an unknown
    actor before signing; the old path rejects it at authentication. All
    other event and signature checks use the same original implementation.
    """
    _need(type(prepared) is PreparedManifest and type(event) is dict,'Manifest and event must be JSON objects.')
    _need(_seq(sequence),'Sequence must be an integer in range.')
    _need(_hex(previous),'Previous digest must be lowercase SHA-256.')
    _need(_key(key),'Use at least 32 bytes of key material.')
    _need((sequence==1)==(previous==_ZERO),'Only the first envelope uses zero previous digest.')
    event_copy=json.loads(_canonical(event))
    actor=event_copy.get('actor')
    _need(_text(actor) and actor in prepared.actors,'Unknown actor.')
    mac=hmac.new(key,_message(prepared.manifest_sha256,event_copy,sequence,previous),sha256).hexdigest()
    return dict(event=event_copy,sequence=sequence,previous=previous,mac=mac)

def envelope_digest(envelope):
    return sha256(_canonical(envelope)).hexdigest()


def _shape(manifest,envelopes,artifact,keys):
    _need(type(artifact) is bytes and 1<=len(artifact)<=1024*1024,'Supply nonempty artifact bytes up to 1 MiB.')
    roles=_manifest_roles(manifest)
    _need(type(keys) is dict and all(type(k) is str for k in keys) and set(keys)==set(roles),
          'Supply exactly one key per registered actor.')
    _need(all(_key(v) for v in keys.values()),'All actor keys must be at least 32 bytes.')
    _need(len({_effective_key(v) for v in keys.values()})==len(keys),'Actor HMAC key material must not be equivalent or reused.')
    _need(type(envelopes) is list and 0<len(envelopes)<=10000,'Supply at most 10,000 envelopes in chronological order.')
    mh=sha256(_canonical(manifest)).hexdigest()
    for i,env in enumerate(envelopes):
        p=f'Envelope #{i+1}: '
        _need(type(env) is dict and all(type(k) is str for k in env) and set(env)==_FIELDS,p+'use exact envelope fields.')
        _need(_seq(env['sequence']) and _hex(env['previous']) and _hex(env['mac']),p+'invalid sequence or digest.')
        event=env['event']
        _need(type(event) is dict and _text(event.get('actor')) and event['actor'] in keys,p+'unknown actor.')
    return mh


def _authenticate(mh,envelopes,keys):
    # First shape pass establishes safe fields; this phase verifies actor-local
    # causal chains without pretending to establish cross-actor/global ordering.
    last={}
    events=[]
    for i,env in enumerate(envelopes):
        p=f'Envelope #{i+1}: '
        event,seq,prev,mac,message,canonical=_event_frames(mh,env)
        actor=event.get('actor')
        _need(_text(actor) and actor in keys,p+'unknown actor.')
        prior_seq,prior_digest=last.get(actor,(0,_ZERO))
        _need(seq==prior_seq+1,p+'actor chain sequence has a gap or replay.')
        _need(hmac.compare_digest(prev,prior_digest),p+'prior actor envelope mismatch.')
        expected=hmac.new(keys[actor],message,sha256).hexdigest()
        _need(hmac.compare_digest(mac,expected),p+'authentication failed.')
        last[actor]=(seq,sha256(canonical).hexdigest())
        events.append(event)
    return events


def audit_authenticated(manifest,envelopes,artifact,keys):
    try:
        mh=_shape(manifest,envelopes,artifact,keys)
        events=_authenticate(mh,envelopes,keys)
        return audit_completion(manifest,events,artifact)
    except _Invalid as exc:
        # All validation errors above are constant descriptions or ordinal-only.
        return dict(status='BLOCKED',blockers=[str(exc)],candidate_sha256=None)
    except Exception:
        return dict(status='BLOCKED',blockers=['Invalid input or authentication failure.'],candidate_sha256=None)
