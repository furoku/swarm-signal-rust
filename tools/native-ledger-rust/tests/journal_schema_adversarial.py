import base64,json,pathlib,sys,subprocess,tempfile,sqlite3,os
here=pathlib.Path(__file__).resolve()
roots=[pathlib.Path(os.environ["SWARM_REFERENCE_ROOT"])] if "SWARM_REFERENCE_ROOT" in os.environ else [a/s for a in here.parents for s in ("candidate/skills/swarm-signal/scripts","skills/swarm-signal/scripts")];root=next(p for p in roots if (p/"journal_gate.py").is_file());sys.path.insert(0,str(root))
from test_auth_gate import fixture,KEYS
from journal_gate import Journal
from parity import request
binary=here.parents[1]/"target/release/swarm-native-ledger-research";m,env=fixture();q={"op":"journal_open","manifest":m,"keys":{a:base64.b64encode(k).decode() for a,k in KEYS.items()}}
results=[]
for label,sql in [
 ("suppress_trigger","CREATE TRIGGER suppress BEFORE INSERT ON records BEGIN SELECT RAISE(IGNORE); END"),
 ("delete_trigger","CREATE TRIGGER suppress AFTER INSERT ON records BEGIN DELETE FROM records WHERE eid=NEW.eid; END"),
 ("view","CREATE VIEW shadow AS SELECT * FROM records"),
 ("new_index","CREATE INDEX extra ON records(actor)"),
 ("altered_schema","ALTER TABLE records ADD COLUMN extra TEXT")]:
 with tempfile.TemporaryDirectory() as d:
  db=pathlib.Path(d)/"db";j=Journal(db,m,KEYS);j.close()
  with sqlite3.connect(db) as c:c.execute(sql);c.commit()
  p=subprocess.Popen([str(binary),str(db)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True);r=request(p,q);p.stdin.close();p.wait(timeout=5);results.append({"case":label,"native_rejected":not r["ok"]})
print(json.dumps(results,indent=2));(here.parents[1]/"journal-schema-results.json").write_text(json.dumps(results,indent=2));assert all(x["native_rejected"] for x in results)
