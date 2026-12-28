"""Actual existing local APIs, synthetic markers and deterministic dummy keys only."""
import base64,hashlib,json,pathlib,sys,tempfile
from contextlib import closing
HERE=pathlib.Path(__file__).resolve().parent
BASE=HERE.parents[2]
sys.path[:0]=[str(BASE/"skills/swarm-signal/scripts"),str(BASE/"tools/failure-exchange")]
from auth_gate import sign_envelope,envelope_digest
from journal_gate import Journal
from transport_gate import Server,Client
from failure import Advisor,canonical,sha,Invalid

def main():
 m={"run_id":"synthetic-scope","workers":["A","B","C"],"verifiers":["V"],"criteria":["q"],"candidate_worker":"B"}
 keys={a:hashlib.sha256(("synthetic-v53-"+a).encode()).digest() for a in ("A","B","C","V")}
 evidence=b"synthetic marker only, no private material"
 prior={};events=[]
 def add(actor,kind,eid,**payload):
  seq,prev=prior.get(actor,(0,"0"*64))
  e=sign_envelope(m,dict(id=eid,run_id=m["run_id"],actor=actor,kind=kind,**payload),seq+1,prev,keys[actor])
  prior[actor]=(seq+1,envelope_digest(e));events.append(e);return e
 for w in m["workers"]:add(w,"hypothesis","h"+w,text="synthetic independent")
 limited=add("A","offer","limited",fact="synthetic-limited-metadata-marker",recipients=["B"],evidence_sha256=sha(evidence))
 profiles={"A":{"methods":["m"],"versions":["v"],"conditions":{"shape":"x"}},"B":{"methods":["m"],"versions":["v"],"conditions":{"shape":"x"}},"C":{"methods":["other"],"versions":["v"],"conditions":{"shape":"z"}}}
 worker_keys={k:keys[k] for k in m["workers"]};verifier_keys={"V":keys["V"]}
 report=dict(method="m",conditions={"shape":"x"},observation="synthetic failure assertion",repro_sha256=sha(evidence),artifact_version="v",confidence="observed",warning=True,revision=1,supersedes=None)
 synthetic=Advisor(m["run_id"],profiles,worker_keys,verifier_keys,manifest=m,synthetic=True)
 message=synthetic.report("A",report,evidence)
 deliveries=dict(synthetic.accept(message,evidence))
 warning_recipients=sorted(deliveries)
 assert warning_recipients==["B","C"]
 payload_has_marker=base64.b64decode(json.loads(deliveries["C"])["payload"]["evidence_b64"])==evidence
 assert payload_has_marker
 unclassified_schema_rejected=False
 try:synthetic.report("A",dict(report,classification="AUDIT_ONLY"),evidence)
 except ValueError:unclassified_schema_rejected=True
 # Trusted production-mode advisor must bind exact generated recipient set
 # to a pre-existing signed offer. A restricted B-only offer is insufficient
 # for warning expansion to B+C: it fails closed, not an actual real blob leak.
 advisor=Advisor(m["run_id"],profiles,worker_keys,verifier_keys,manifest=m,synthetic=False)
 real_message=advisor.report("A",report,evidence)
 add("A","offer","real-bound-restricted",fact="synthetic-only-restricted",recipients=["B"],evidence_sha256=sha(canonical(real_message)))
 with tempfile.TemporaryDirectory(prefix="ss53-scope-") as directory:
  path=pathlib.Path(directory)/"j.db"
  with closing(Journal(path,m,keys)) as j:
   for env in events:assert j.append(env)["status"]=="ACCEPTED"
   journal_scoped=limited in j.feed("C",0,100)[1]
   journal_full=limited in j.events()
   real_restricted_warning_rejected=False
   try:advisor.accept(real_message,evidence,journal=j)
   except ValueError:real_restricted_warning_rejected=True
   assert real_restricted_warning_rejected
  server=Server(path,m,keys)
  try:
   addr=server.start();B=Client(addr,m,"B",keys["B"]);C=Client(addr,m,"C",keys["C"]);V=Client(addr,m,"V",keys["V"])
   b_feed=B.feed();c_feed=C.feed();c_full=C.events();v_feed=V.feed()
   target_visible=limited in b_feed["events"];unrelated_scoped_visible=limited in c_feed["events"]
   unrelated_full_visible=limited in c_full["events"];verifier_visible=limited in v_feed["events"]
   wrong_key=Client(addr,m,"C",b"wrong"*8).feed()["status"]
   assert target_visible and not unrelated_scoped_visible and unrelated_full_visible and verifier_visible and wrong_key=="REJECTED"
   # Full transport exposes signed offer metadata and digest, not raw evidence blob.
   raw_evidence_in_transport=evidence in json.dumps(c_full).encode()
   assert not raw_evidence_in_transport
  finally:server.stop()
 assert not pathlib.Path(directory).exists()
 return {"scope":"actual local existing APIs; synthetic marker and dummy keys only; no real private material or external connection",
   "transport":{"target_feed_visible":target_visible,"unrelated_feed_visible":unrelated_scoped_visible,"unrelated_full_events_visible":unrelated_full_visible,
      "verifier_feed_visible":verifier_visible,"wrong_key_status":wrong_key,"raw_evidence_bytes_in_full_events":raw_evidence_in_transport,
      "conclusion":"legacy authenticated full events exposes unrelated offer metadata/digest; scoped feed is not confidentiality ACL"},
   "journal":{"unrelated_scoped_visible":journal_scoped,"trusted_operator_full_visible":journal_full},
   "failure_advisor":{"synthetic_warning_recipients":warning_recipients,"nonmatching_recipient_C_received_synthetic_evidence_bytes":payload_has_marker,
      "extra_classification_field_rejected":unclassified_schema_rejected,"real_mode_restricted_signed_offer_warning_expansion_rejected":real_restricted_warning_rejected,
      "conclusion":"synthetic warning expansion includes raw payload; real recipient binding fails closed on mismatch; protocol has no evidence privacy class"},
   "cleanup_verified":True,"source_sha256":{str(p.relative_to(BASE)):hashlib.sha256(p.read_bytes()).hexdigest() for p in (BASE/"skills/swarm-signal/scripts/journal_gate.py",BASE/"skills/swarm-signal/scripts/transport_gate.py",BASE/"tools/failure-exchange/failure.py")}}
if __name__=="__main__":print(json.dumps(main(),sort_keys=True,indent=2))
