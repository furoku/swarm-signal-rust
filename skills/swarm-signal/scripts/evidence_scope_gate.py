"""Host-pinned evidence classification preflight; not a legacy endpoint ACL."""
import argparse,hashlib,json,re,sys
from auth_gate import _canonical
from completion_gate import Manifest,valid_text

MAX_BYTES=4*1024*1024
MAX_PAYLOAD=1024*1024
SHA=re.compile("[0-9a-f]{64}")
HEX=re.compile("[0-9a-f]+")
CLASSES=("PUBLIC","RECIPIENT_LIMITED","AUDIT_ONLY")

def require(ok,msg):
 if not ok:raise ValueError(msg)
def exact(v,fields):
 require(type(v) is dict and set(v)==set(fields.split()),"invalid exact schema")
def sha(v):
 require(type(v) is str and SHA.fullmatch(v) is not None and v!="0"*64,"invalid digest")
 return v
def digest(v):return hashlib.sha256(_canonical(v)).hexdigest()
def _actors(values,registered):
 require(type(values) is list and len(values)<=10000 and all(valid_text(v) for v in values),"invalid bounded recipient set")
 require(len(set(values))==len(values) and set(values)<=registered,"duplicate or unregistered recipient")
 return sorted(values)
def _scope(manifest,scope):
 m=Manifest.parse(manifest)
 exact(scope,"version manifest_sha256 evidence_sha256 owner classification recipients")
 require(type(scope["version"]) is int and scope["version"]==1,"invalid scope version")
 require(sha(scope["manifest_sha256"])==digest(manifest),"scope belongs to another manifest")
 sha(scope["evidence_sha256"]);owner=scope["owner"]
 require(valid_text(owner) and owner in m.workers|m.verifiers,"unregistered evidence owner")
 klass=scope["classification"];require(type(klass) is str and klass in CLASSES,"missing or invalid classification")
 recipients=_actors(scope["recipients"],m.workers)
 if klass=="RECIPIENT_LIMITED":require(bool(recipients) and owner not in recipients,"limited scope needs explicit other worker recipients")
 else:require(not recipients,"public/audit-only scope must not assert worker subset")
 return dict(scope,recipients=recipients)
def scope_digest(manifest,scope):
 """Trusted host should pin this normalized digest outside requester control."""
 return digest(_scope(manifest,scope))
def _reply(status,allowed,warning,operation):
 return {"version":1,"status":status,"allowed":allowed,"operation":operation,
     "warning_scope_conflict":bool(warning and not allowed),"automatic_broadcast_allowed":False,
     "requester_identity_attested":False,"system_acl_enforcement_verified":False,
     "scope":"host-pinned classification preflight only; caller identity must be independently authenticated; no legacy endpoint or storage ACL enforcement"}
def authorize(data):
 exact(data,"version manifest scope expected_scope_sha256 requester operation requested_recipients warning payload_hex")
 require(type(data["version"]) is int and data["version"]==1,"invalid version")
 m=Manifest.parse(data["manifest"]);registered=m.workers|m.verifiers
 operation=data["operation"];require(type(operation) is str and operation in ("READ","DELIVER"),"invalid operation")
 warning=data["warning"];require(type(warning) is bool,"invalid warning")
 requester=data["requester"];require(valid_text(requester),"invalid requester")
 def deny(status):return _reply(status,False,warning,operation)
 if requester not in registered:return deny("DENY_UNREGISTERED_REQUESTER")
 # Never derive a new pin from requester-controlled scope or fall back to
 # public. Missing scope is a denial even for mandatory/rare warning.
 if data["scope"] is None or data["expected_scope_sha256"] is None:return deny("DENY_MISSING_SCOPE")
 try:
  s=_scope(data["manifest"],data["scope"]);pin=sha(data["expected_scope_sha256"])
 except ValueError:return deny("DENY_INVALID_SCOPE")
 if digest(s)!=pin:return deny("DENY_SCOPE_PIN_MISMATCH")
 try:targets=_actors(data["requested_recipients"],registered)
 except ValueError:return deny("DENY_INVALID_RECIPIENTS")
 klass=s["classification"];owner=s["owner"]
 if klass=="PUBLIC":readers=registered
 elif klass=="RECIPIENT_LIMITED":readers=set(s["recipients"])|{owner}|m.verifiers
 else:readers=m.verifiers
 if operation=="READ":
  if targets:return deny("DENY_INVALID_RECIPIENTS")
  if requester not in readers:return deny("DENY_NOT_AUTHORIZED")
 else:
  if requester!=owner:return deny("DENY_NOT_OWNER")
  # Request is explicit; no priority/warning may add a target. Verifiers
  # remain an audit audience, not ordinary broadcast participants.
  if not targets or requester in targets or not set(targets)<=readers:return deny("DENY_SCOPE_CONFLICT")
 payload=data["payload_hex"]
 if payload is None:return deny("DENY_EVIDENCE_UNAVAILABLE")
 if type(payload) is not str or len(payload)>2*MAX_PAYLOAD or len(payload)%2 or HEX.fullmatch(payload) is None:return deny("DENY_INVALID_EVIDENCE")
 if hashlib.sha256(bytes.fromhex(payload)).hexdigest()!=s["evidence_sha256"]:return deny("DENY_EVIDENCE_DIGEST_MISMATCH")
 result=_reply("ALLOW_PREDECLARED_SCOPE",True,warning,operation)
 result.update(classification=klass,scope_sha256=pin)
 if operation=="DELIVER":result["approved_recipients"]=targets
 return result
def parse_json(raw):
 if type(raw) is str:raw=raw.encode()
 require(type(raw) is bytes and len(raw)<=MAX_BYTES,"invalid bounded input")
 def pairs(items):
  out={}
  for k,v in items:require(k not in out,"duplicate JSON member");out[k]=v
  return out
 def bad(_):raise ValueError("noninteger/nonfinite JSON")
 def integer(v):require(len(v)<=20,"integer overflow");return int(v)
 try:return json.loads(raw.decode("utf-8"),object_pairs_hook=pairs,parse_int=integer,parse_float=bad,parse_constant=bad)
 except (UnicodeError,RecursionError) as e:raise ValueError("invalid JSON") from e
def main(argv=None):
 p=argparse.ArgumentParser(description=__doc__);p.add_argument("input");a=p.parse_args(argv)
 try:
  with open(a.input,"rb") as f:raw=f.read(MAX_BYTES+1)
  print(_canonical(authorize(parse_json(raw))).decode())
 except (ValueError,OSError,TypeError,RecursionError,OverflowError) as e:
  # Error text authored by bounded validators; no payload returned.
  print("invalid evidence scope input",file=sys.stderr);return 2
 return 0
if __name__=="__main__":raise SystemExit(main())
