"""Actual trusted local authenticated Journal and TCP exposure probe."""
import hashlib,json,tempfile
from pathlib import Path
from contextlib import closing
from auth_gate import sign_envelope,envelope_digest
from journal_gate import Journal
from transport_gate import Server,Client
def fixture():
 m=dict(run_id="barrier-probe",workers=["A","B"],verifiers=["V"],criteria=["q"],candidate_worker="B")
 keys={a:hashlib.sha256(("dummy-"+a).encode()).digest() for a in ["A","B","V"]}
 h=sign_envelope(m,dict(id="hA",run_id=m["run_id"],actor="A",kind="hypothesis",text="sibling conclusion"),1,"0"*64,keys["A"])
 offer=sign_envelope(m,dict(id="oA",run_id=m["run_id"],actor="A",kind="offer",fact="early conclusion",recipients=["B"],evidence_sha256="1"*64),2,envelope_digest(h),keys["A"])
 return m,keys,h,offer
def run():
 m,keys,h,o=fixture()
 with tempfile.TemporaryDirectory() as d:
  path=Path(d)/"journal.db"
  with closing(Journal(path,m,keys)) as j:
   initial=j.append(h);scope_before=j.feed("B",0,100)
  server=Server(path,m,keys)
  try:
   address=server.start();b=Client(address,m,"B",keys["B"]);a=Client(address,m,"A",keys["A"])
   global_before=b.events()
   early=a.append(o)
   feed_before=b.feed()
  finally:server.stop()
  with closing(Journal(path,m,keys)) as j:completion=j.audit(b"dummy")
  return {"initial":initial,"scoped_before_ids":[x["event"]["id"] for x in scope_before[1]],
          "b_global_before_hypothesis_ids":[x["event"]["id"] for x in global_before.get("events",[])],
          "early_offer_append":early,"b_scoped_early_offer_ids":[x["event"]["id"] for x in feed_before.get("events",[])],
          "completion_gate":completion["status"],"synthetic":True}
if __name__=="__main__":print(json.dumps(run(),sort_keys=True))
