"""Independent mutation probes of types and NUL-suffix key/manifest proofs."""
import base64,json,pathlib,sys,subprocess,tempfile,sqlite3,os
here=pathlib.Path(__file__).resolve()
roots=[pathlib.Path(os.environ["SWARM_REFERENCE_ROOT"])] if "SWARM_REFERENCE_ROOT" in os.environ else [a/s for a in here.parents for s in ("candidate/skills/swarm-signal/scripts","skills/swarm-signal/scripts")]
root=next(p for p in roots if (p/"journal_gate.py").is_file());sys.path.insert(0,str(root))
from test_auth_gate import fixture,KEYS
from journal_gate import Journal
from parity import request
binary=here.parents[1]/"target/release/swarm-native-ledger-research";m,env=fixture()
q={"op":"journal_open","manifest":m,"keys":{a:base64.b64encode(k).decode() for a,k in KEYS.items()}}
results=[]
mutations=[
 ("manifest_nul", "UPDATE config SET manifest_hash=manifest_hash||char(0)||'tampered'"),
 ("manifest_blob", "UPDATE config SET manifest_hash=CAST(manifest_hash AS BLOB)"),
 ("version_nul", "UPDATE config SET version='1'||char(0)||'tampered'"),
 ("version_blob_actual", "UPDATE config SET version=X'310074616D7065726564'"),
 ("version_text_actual", "UPDATE config SET version='bad'||char(0)||'tampered'"),
 ("proof_blob", "UPDATE key_proofs SET proof=CAST(proof AS BLOB)"),
 ("actor_blob", "UPDATE key_proofs SET actor=CAST(actor AS BLOB)"),
 ("proof_nul","UPDATE key_proofs SET proof=proof||char(0)||'tampered'")
]
for label,sql in mutations:
 with tempfile.TemporaryDirectory() as d:
  db=pathlib.Path(d)/"db";j=Journal(db,m,KEYS);j.close()
  with sqlite3.connect(db) as c:
   def stored_state():
    return {"config":c.execute("SELECT typeof(manifest_hash),hex(manifest_hash),typeof(version),hex(version) FROM config").fetchall(),
            "key_proofs":c.execute("SELECT typeof(actor),hex(actor),typeof(proof),hex(proof) FROM key_proofs ORDER BY hex(actor)").fetchall()}
   before=stored_state();c.execute(sql);c.commit();after=stored_state()
  changed=before!=after
  normalized=label=="version_nul" and not changed
  if label=="version_blob_actual":assert changed and after["config"][0][2:]==("blob","310074616D7065726564")
  if label=="version_text_actual":assert changed and after["config"][0][2:]==("text","6261640074616D7065726564")
  try:j=Journal(db,m,KEYS);j.close();py=True
  except ValueError:py=False
  p=subprocess.Popen([str(binary),str(db)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
  rs=request(p,q)["ok"];p.stdin.close();p.wait(timeout=5)
  # Different SQLite versions can coerce "1\0tampered" back to INTEGER 1.
  # That is unchanged storage, not a security failure; two actual corrupted
  # version types above are required to reject on every supported SQLite.
  passed=(py and rs) if normalized else (changed and not(py or rs))
  results.append({"case":label,"sqlite":sqlite3.sqlite_version,"before_version_type_hex":before["config"][0][2:],"after_version_type_hex":after["config"][0][2:],"actual_mutation":changed,"normalized_without_corruption":normalized,"python_open":py,"rust_open":rs,"pass":passed})
print(json.dumps(results,indent=2));(here.parents[1]/"journal-metadata-results.json").write_text(json.dumps(results,indent=2));sys.exit(0 if all(x["pass"] for x in results) else 1)
